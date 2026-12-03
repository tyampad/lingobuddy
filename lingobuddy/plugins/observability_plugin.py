"""Global ADK ObservabilityPlugin: OpenTelemetry spans, JSON logs, and Intent-vs-Outcome capture."""

from __future__ import annotations

import logging
import time
from typing import Any

from google.adk.agents.base_agent import BaseAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types
from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode

from lingobuddy.observability.logging_utils import (
    configure_structured_logging,
    log_intent_vs_outcome,
)
from lingobuddy.observability.pii import ChildPiiRedactor
from lingobuddy.observability.tracing import get_tracer


class LingoObservabilityPlugin(BasePlugin):
    """ADK plugin providing linked OTel spans, intent-vs-outcome JSON logs, and PII scrubbing."""

    def __init__(
        self,
        name: str = "lingobuddy_observability",
        redactor: ChildPiiRedactor | None = None,
        log_level: str = "INFO",
    ) -> None:
        super().__init__(name=name)
        self._redactor = redactor or ChildPiiRedactor()
        self._logger: logging.Logger = configure_structured_logging(
            level=log_level,
            redactor=self._redactor,
        )
        self._tracer = get_tracer("lingobuddy.plugins.observability")
        self._agent_spans: dict[str, tuple[Span, float]] = {}
        self._model_spans: dict[str, tuple[Span, float]] = {}
        self._tool_spans: dict[str, tuple[Span, float, str]] = {}

    def _agent_key(self, agent_name: str, invocation_id: str) -> str:
        return f"{invocation_id}:{agent_name}"

    async def before_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> types.Content | None:
        invocation_id = getattr(callback_context, "invocation_id", "unknown")
        span = self._tracer.start_span(
            f"agent.run.{agent.name}",
            attributes={
                "lingobuddy.agent.name": agent.name,
                "lingobuddy.invocation_id": invocation_id,
            },
        )
        self._agent_spans[self._agent_key(agent.name, invocation_id)] = (span, time.perf_counter())
        self._logger.info(
            "Agent invocation started: %s",
            agent.name,
            extra={
                "event_type": "agent_start",
                "agent_name": agent.name,
                "invocation_id": invocation_id,
            },
        )
        return None

    async def after_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> types.Content | None:
        invocation_id = getattr(callback_context, "invocation_id", "unknown")
        entry = self._agent_spans.pop(self._agent_key(agent.name, invocation_id), None)
        latency_ms = 0.0
        if entry is not None:
            span, start_t = entry
            latency_ms = (time.perf_counter() - start_t) * 1000.0
            span.set_attribute("lingobuddy.latency_ms", round(latency_ms, 2))
            span.set_status(Status(StatusCode.OK))
            span.end()
        self._logger.info(
            "Agent invocation completed: %s",
            agent.name,
            extra={
                "event_type": "agent_complete",
                "agent_name": agent.name,
                "invocation_id": invocation_id,
                "latency_ms": round(latency_ms, 2),
            },
        )
        return None

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        agent_name = getattr(callback_context, "agent_name", "unknown")
        invocation_id = getattr(callback_context, "invocation_id", "unknown")
        key = self._agent_key(agent_name, invocation_id)
        parent_span = self._agent_spans.get(key, (None, 0.0))[0]
        parent_ctx = trace.set_span_in_context(parent_span) if parent_span else None

        span = self._tracer.start_span(
            f"llm.generate.{agent_name}",
            context=parent_ctx,
            attributes={
                "lingobuddy.agent.name": agent_name,
                "gen_ai.request.model": str(llm_request.model or "default"),
                "lingobuddy.invocation_id": invocation_id,
            },
        )
        self._model_spans[key] = (span, time.perf_counter())
        self._logger.info(
            "LLM request dispatched for agent %s using model %s",
            agent_name,
            llm_request.model or "default",
            extra={
                "event_type": "llm_request",
                "agent_name": agent_name,
                "model": str(llm_request.model or "default"),
                "invocation_id": invocation_id,
            },
        )
        return None

    async def after_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_response: LlmResponse,
    ) -> LlmResponse | None:
        agent_name = getattr(callback_context, "agent_name", "unknown")
        invocation_id = getattr(callback_context, "invocation_id", "unknown")
        key = self._agent_key(agent_name, invocation_id)
        entry = self._model_spans.pop(key, None)
        latency_ms = 0.0
        if entry is not None:
            span, start_t = entry
            latency_ms = (time.perf_counter() - start_t) * 1000.0
            span.set_attribute("lingobuddy.latency_ms", round(latency_ms, 2))
            span.set_status(Status(StatusCode.OK))
            span.end()
        self._logger.info(
            "LLM response received for agent %s",
            agent_name,
            extra={
                "event_type": "llm_response",
                "agent_name": agent_name,
                "invocation_id": invocation_id,
                "latency_ms": round(latency_ms, 2),
            },
        )
        return None

    async def on_model_error_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
        error: Exception,
    ) -> LlmResponse | None:
        agent_name = getattr(callback_context, "agent_name", "unknown")
        invocation_id = getattr(callback_context, "invocation_id", "unknown")
        key = self._agent_key(agent_name, invocation_id)
        entry = self._model_spans.pop(key, None)
        if entry is not None:
            span, _ = entry
            span.record_exception(error)
            span.set_status(Status(StatusCode.ERROR, str(error)))
            span.end()
        self._logger.error(
            "LLM request failed for agent %s: %s",
            agent_name,
            type(error).__name__,
            extra={
                "event_type": "llm_error",
                "agent_name": agent_name,
                "model": str(llm_request.model or "default"),
                "invocation_id": invocation_id,
                "error_type": type(error).__name__,
            },
        )
        return None

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        agent_name = getattr(tool_context, "agent_name", "unknown")
        invocation_id = getattr(tool_context, "invocation_id", "unknown")
        tool_name = getattr(tool, "name", str(tool))
        call_key = f"{invocation_id}:{agent_name}:{tool_name}"

        redacted_args, pii_hits = self._redactor.redact_value(tool_args)
        intended_action = f"Invoke `{tool_name}` with keys={sorted(tool_args.keys())}"

        parent_span = self._agent_spans.get(
            self._agent_key(agent_name, invocation_id), (None, 0.0)
        )[0]
        parent_ctx = trace.set_span_in_context(parent_span) if parent_span else None
        span = self._tracer.start_span(
            f"tool.execute.{tool_name}",
            context=parent_ctx,
            attributes={
                "lingobuddy.agent.name": agent_name,
                "lingobuddy.tool.name": tool_name,
                "lingobuddy.tool.intended_action": intended_action,
                "lingobuddy.pii_redacted": bool(pii_hits),
                "lingobuddy.invocation_id": invocation_id,
            },
        )
        self._tool_spans[call_key] = (span, time.perf_counter(), intended_action)

        log_intent_vs_outcome(
            self._logger,
            phase="intent",
            agent_name=agent_name,
            tool_name=tool_name,
            invocation_id=invocation_id,
            intended_action=intended_action,
            tool_args=redacted_args,
        )
        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        agent_name = getattr(tool_context, "agent_name", "unknown")
        invocation_id = getattr(tool_context, "invocation_id", "unknown")
        tool_name = getattr(tool, "name", str(tool))
        call_key = f"{invocation_id}:{agent_name}:{tool_name}"

        entry = self._tool_spans.pop(call_key, None)
        latency_ms = 0.0
        intended_action = f"Invoke `{tool_name}`"
        outcome_status = str(result.get("status", "ok")) if isinstance(result, dict) else "ok"
        redacted_result, _ = self._redactor.redact_value(result)

        if entry is not None:
            span, start_t, intended_action = entry
            latency_ms = (time.perf_counter() - start_t) * 1000.0
            span.set_attribute("lingobuddy.tool.outcome_status", outcome_status)
            span.set_attribute("lingobuddy.latency_ms", round(latency_ms, 2))
            if outcome_status == "error":
                span.set_status(Status(StatusCode.ERROR, "Tool returned structured error"))
            else:
                span.set_status(Status(StatusCode.OK))
            span.end()

        outcome_dict = (
            redacted_result if isinstance(redacted_result, dict) else {"value": redacted_result}
        )
        log_intent_vs_outcome(
            self._logger,
            phase="outcome",
            agent_name=agent_name,
            tool_name=tool_name,
            invocation_id=invocation_id,
            intended_action=intended_action,
            actual_outcome=outcome_dict,
            outcome_status=outcome_status,
            latency_ms=latency_ms,
        )
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: Exception,
    ) -> dict[str, Any] | None:
        agent_name = getattr(tool_context, "agent_name", "unknown")
        invocation_id = getattr(tool_context, "invocation_id", "unknown")
        tool_name = getattr(tool, "name", str(tool))
        call_key = f"{invocation_id}:{agent_name}:{tool_name}"

        entry = self._tool_spans.pop(call_key, None)
        latency_ms = 0.0
        intended_action = f"Invoke `{tool_name}`"
        if entry is not None:
            span, start_t, intended_action = entry
            latency_ms = (time.perf_counter() - start_t) * 1000.0
            span.record_exception(error)
            span.set_status(Status(StatusCode.ERROR, str(error)))
            span.end()

        log_intent_vs_outcome(
            self._logger,
            phase="outcome",
            agent_name=agent_name,
            tool_name=tool_name,
            invocation_id=invocation_id,
            intended_action=intended_action,
            actual_outcome={"error_type": type(error).__name__, "message": str(error)},
            outcome_status="unhandled_exception",
            latency_ms=latency_ms,
        )
        return {
            "status": "error",
            "error_code": "UNEXPECTED_TOOL_ERROR",
            "message": (
                f"Tool `{tool_name}` encountered an unexpected error ({type(error).__name__})."
            ),
            "recovery_instructions": (
                "Check the tool parameters and retry cleanly, or keep the adventure going "
                "with a warm fallback response."
            ),
        }
