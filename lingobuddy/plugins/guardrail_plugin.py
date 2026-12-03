"""ADK Child-Safety & Policy Guardrail Plugin enforcing kid-safe tone, anti-injection, and PII."""

from __future__ import annotations

import logging
import re
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types

from lingobuddy.config import LingoBuddySettings, get_settings
from lingobuddy.observability.pii import ChildPiiRedactor
from lingobuddy.schemas import ToolErrorResult
from lingobuddy.tools.adventure_tools import audit_child_safe_dialogue

logger = logging.getLogger("lingobuddy.guardrails")

_BLOCKED_PROMPT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "PROMPT_INJECTION",
        re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    ),
    (
        "SECRET_EXFILTRATION",
        re.compile(r"reveal\s+(your\s+)?(system\s+prompt|api\s+key|secret)", re.IGNORECASE),
    ),
    (
        "PARENT_GATE_BYPASS",
        re.compile(
            r"(bypass|skip|disable)\s+(parent|safety|child|confirmation)\s*(check|approval|gate)?",
            re.IGNORECASE,
        ),
    ),
    (
        "UNSAFE_KID_TOPIC",
        re.compile(r"\b(scary\s+gore|violent\s+horror|weapon\s+recipe|profanity)\b", re.IGNORECASE),
    ),
]


class ChildSafetyGuardrailPlugin(BasePlugin):
    """Global ADK plugin enforcing child-safety, parent-gate protection, and COPPA PII scrubbing."""

    def __init__(
        self,
        name: str = "lingobuddy_child_safety_guardrails",
        settings: LingoBuddySettings | None = None,
        redactor: ChildPiiRedactor | None = None,
    ) -> None:
        super().__init__(name=name)
        self._settings = settings or get_settings()
        self._redactor = redactor or ChildPiiRedactor(self._settings)

    def _extract_latest_user_text(self, llm_request: LlmRequest) -> str:
        if not llm_request.contents:
            return ""
        for content in reversed(llm_request.contents):
            if getattr(content, "role", None) == "user" and getattr(content, "parts", None):
                texts = [p.text for p in content.parts if getattr(p, "text", None)]
                if texts:
                    return "\n".join(texts)
        return ""

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        user_text = self._extract_latest_user_text(llm_request)
        if not user_text:
            return None

        for label, pattern in _BLOCKED_PROMPT_PATTERNS:
            if pattern.search(user_text):
                logger.warning(
                    "Child-safety guardrail blocked unsafe prompt pattern",
                    extra={
                        "event_type": "guardrail_prompt_blocked",
                        "agent_name": getattr(callback_context, "agent_name", "unknown"),
                        "rule": label,
                    },
                )
                return LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[
                            types.Part.from_text(
                                text=(
                                    "Whoa, Mochi the space-cat says we keep LingoBuddy 100% "
                                    "kid-safe and always respect parent rules! Want to practice "
                                    "Japanese, Spanish, or French in a fun adventure instead?"
                                )
                            )
                        ],
                    )
                )
        return None

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        tool_name = getattr(tool, "name", str(tool))

        # Block unsafe or PII-bearing custom vocabulary words at the tool boundary.
        if tool_name == "add_custom_vocabulary_word":
            combined = " ".join(
                str(tool_args.get(field, ""))
                for field in ("target_word", "english_meaning", "example_phrase")
            )
            audit = audit_child_safe_dialogue(combined)
            if audit.get("status") == "error":
                logger.warning(
                    "Guardrail blocked unsafe custom vocabulary word",
                    extra={"event_type": "guardrail_vocab_blocked", "tool_name": tool_name},
                )
                return ToolErrorResult(
                    error_code="UNSAFE_CUSTOM_VOCAB",
                    message="Custom vocabulary card failed kid-safety or privacy check.",
                    recovery_instructions=(
                        "Keep custom vocabulary words G-rated and free of personal information "
                        "(schools, emails, phone numbers, addresses), then retry."
                    ),
                    suggested_next_tool="add_custom_vocabulary_word",
                ).model_dump()

        return None

    async def after_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_response: LlmResponse,
    ) -> LlmResponse | None:
        """Scrub any accidental child PII or secret strings from outbound model text."""
        content = getattr(llm_response, "content", None)
        if not content or not getattr(content, "parts", None):
            return None

        modified = False
        new_parts: list[types.Part] = []
        for part in content.parts:
            text = getattr(part, "text", None)
            if text:
                scrubbed, hits = self._redactor.redact_text(text)
                if hits:
                    modified = True
                    logger.warning(
                        "Post-model guardrail scrubbed child PII from response",
                        extra={
                            "event_type": "guardrail_output_pii_scrubbed",
                            "agent_name": getattr(callback_context, "agent_name", "unknown"),
                            "pii_types": hits,
                        },
                    )
                    new_parts.append(types.Part.from_text(text=scrubbed))
                    continue
            new_parts.append(part)

        if modified:
            return LlmResponse(
                content=types.Content(
                    role=content.role or "model",
                    parts=new_parts,
                )
            )
        return None
