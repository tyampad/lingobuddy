"""Compact Observability, OpenTelemetry Distributed Tracing, and PII Redaction for LingoBuddy.

Covers all four AgentOps observability pillars in one readable module:
1. Structured JSON logging (Cloud Logging compatible, trace/span correlated)
2. Explicit Intent vs. Outcome capture for agents, LLM calls, and tools
3. OpenTelemetry distributed tracing linking parent agent spans to child LLM/tool spans
4. Active PII redaction (regex + optional Google Cloud DLP API) for both logs and memory storage
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import UTC, datetime
from typing import Any

from google.adk.agents.base_agent import BaseAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
)

# Regex patterns scrubbing sensitive child/family PII before logging or SQLite storage.
_PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", re.IGNORECASE)),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?\d{1,2}[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?!\d)")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("CREDIT_CARD", re.compile(r"\b(?:\d[ -]*?){13,16}\b")),
    ("API_KEY", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
    (
        "SCHOOL",
        re.compile(
            r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\s+"
            r"(?:Elementary|Middle|High|Primary|Prep)\s+School\b"
        ),
    ),
    (
        "ADDRESS",
        re.compile(
            r"\b\d{1,5}\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+"
            r"(?:Street|St|Avenue|Ave|Road|Rd|Lane|Ln|Drive|Dr|Boulevard|Blvd)\b\.?"
        ),
    ),
]


def _redact_with_cloud_dlp(text: str) -> str:
    """Optionally call Google Cloud DLP API when LINGOBUDDY_ENABLE_CLOUD_DLP=true."""
    if os.environ.get("LINGOBUDDY_ENABLE_CLOUD_DLP", "false").lower() != "true":
        return text
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if not project_id:
        return text
    try:
        from google.cloud import dlp_v2

        client = dlp_v2.DlpServiceClient()
        response = client.deidentify_content(
            request={
                "parent": f"projects/{project_id}/locations/global",
                "deidentify_config": {
                    "info_type_transformations": {
                        "transformations": [
                            {"primitive_transformation": {"replace_with_info_type_config": {}}}
                        ]
                    }
                },
                "inspect_config": {
                    "info_types": [
                        {"name": "EMAIL_ADDRESS"},
                        {"name": "PHONE_NUMBER"},
                        {"name": "STREET_ADDRESS"},
                        {"name": "CREDIT_CARD_NUMBER"},
                        {"name": "US_SOCIAL_SECURITY_NUMBER"},
                    ]
                },
                "item": {"value": text},
            }
        )
        return response.item.value
    except Exception:  # noqa: BLE001 — fail open to local regex scrubber
        return text


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Scrub sensitive PII from text and return (scrubbed_text, redacted_types)."""
    redacted_types: list[str] = []
    scrubbed = _redact_with_cloud_dlp(text)
    for label, pattern in _PII_PATTERNS:
        if pattern.search(scrubbed):
            redacted_types.append(label)
            scrubbed = pattern.sub(f"[REDACTED_{label}]", scrubbed)
    return scrubbed, redacted_types


def redact_object(value: Any) -> Any:
    """Recursively scrub PII from strings, dictionaries, and lists before logging or storage."""
    if isinstance(value, str):
        scrubbed, _ = redact_pii(value)
        return scrubbed
    if isinstance(value, dict):
        return {str(k): redact_object(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_object(item) for item in value]
    return value


class JsonLogFormatter(logging.Formatter):
    """Formats Python log records as Cloud-Logging-compatible JSON with OTel trace context."""

    _RESERVED = frozenset(logging.makeLogRecord({}).__dict__.keys()) | {"message", "asctime"}

    def format(self, record: logging.LogRecord) -> str:
        span_ctx = trace.get_current_span().get_span_context()
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": redact_object(record.getMessage()),
        }
        if span_ctx and span_ctx.is_valid:
            payload["trace_id"] = format(span_ctx.trace_id, "032x")
            payload["span_id"] = format(span_ctx.span_id, "016x")

        for key, val in record.__dict__.items():
            if key not in self._RESERVED and not key.startswith("_"):
                payload[key] = redact_object(val)

        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_json_logging(level: str | None = None) -> logging.Logger:
    """Configure structured JSON logging on the `lingobuddy` logger namespace."""
    log_level = (level or os.environ.get("LINGOBUDDY_LOG_LEVEL", "INFO")).upper()
    logger = logging.getLogger("lingobuddy")
    logger.setLevel(log_level)
    if not any(isinstance(h.formatter, JsonLogFormatter) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        logger.addHandler(handler)
    logger.propagate = False
    return logger


def configure_tracing(exporter: SpanExporter | None = None) -> trace.Tracer:
    """Configure OpenTelemetry tracing (Cloud Trace optional, or custom exporter for tests)."""
    provider = trace.get_tracer_provider()
    if not isinstance(provider, TracerProvider):
        provider = TracerProvider(resource=Resource.create({"service.name": "lingobuddy"}))
        trace.set_tracer_provider(provider)

    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    elif os.environ.get("LINGOBUDDY_ENABLE_CLOUD_TRACE", "false").lower() == "true":
        try:
            from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter

            provider.add_span_processor(
                BatchSpanProcessor(
                    CloudTraceSpanExporter(project_id=os.environ.get("GOOGLE_CLOUD_PROJECT"))
                )
            )
        except Exception as exc:  # noqa: BLE001 — optional cloud exporter
            logging.getLogger("lingobuddy").warning(
                "Cloud Trace exporter unavailable; continuing with local OpenTelemetry tracing",
                extra={"event_type": "tracing_fallback", "error_type": type(exc).__name__},
            )

    return trace.get_tracer("lingobuddy")


class ObservabilityPlugin(BasePlugin):
    """ADK plugin emitting linked OpenTelemetry spans and structured Intent-vs-Outcome JSON logs."""

    def __init__(self, name: str = "lingobuddy_observability") -> None:
        super().__init__(name=name)
        self._logger = configure_json_logging()
        self._tracer = trace.get_tracer("lingobuddy")
        self._agent_spans: dict[str, tuple[trace.Span, float]] = {}
        self._llm_spans: dict[str, tuple[trace.Span, float]] = {}
        self._tool_spans: dict[str, tuple[trace.Span, float]] = {}

    def _parent_ctx(self, invocation_id: str) -> Any | None:
        entry = self._agent_spans.get(invocation_id)
        return trace.set_span_in_context(entry[0]) if entry else None

    async def before_agent_callback(
        self, *, agent: BaseAgent, callback_context: CallbackContext
    ) -> None:
        inv_id = getattr(callback_context, "invocation_id", "unknown")
        span = self._tracer.start_span(
            f"agent.run.{agent.name}",
            context=self._parent_ctx(inv_id),
            attributes={"agent.name": agent.name, "invocation.id": inv_id},
        )
        self._agent_spans[f"{inv_id}:{agent.name}"] = (span, time.perf_counter())
        self._agent_spans[inv_id] = (span, time.perf_counter())
        with trace.use_span(span, end_on_exit=False):
            self._logger.info(
                "Agent invocation intent",
                extra={"event_type": "agent_intent", "agent_name": agent.name, "invocation_id": inv_id},
            )

    async def after_agent_callback(
        self, *, agent: BaseAgent, callback_context: CallbackContext
    ) -> None:
        inv_id = getattr(callback_context, "invocation_id", "unknown")
        entry = self._agent_spans.pop(f"{inv_id}:{agent.name}", None) or self._agent_spans.pop(
            inv_id, None
        )
        if entry:
            span, started = entry
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            with trace.use_span(span, end_on_exit=True):
                self._logger.info(
                    "Agent invocation outcome",
                    extra={
                        "event_type": "agent_outcome",
                        "agent_name": agent.name,
                        "invocation_id": inv_id,
                        "outcome_status": "ok",
                        "latency_ms": latency_ms,
                    },
                )

    async def before_model_callback(
        self, *, callback_context: CallbackContext, llm_request: LlmRequest
    ) -> None:
        inv_id = getattr(callback_context, "invocation_id", "unknown")
        agent_name = getattr(callback_context, "agent_name", "lingobuddy")
        model = str(getattr(llm_request, "model", "unknown"))
        span = self._tracer.start_span(
            f"llm.generate.{agent_name}",
            context=self._parent_ctx(inv_id),
            attributes={"agent.name": agent_name, "llm.model": model},
        )
        self._llm_spans[f"{inv_id}:{agent_name}"] = (span, time.perf_counter())
        with trace.use_span(span, end_on_exit=False):
            self._logger.info(
                "LLM generation intent",
                extra={
                    "event_type": "llm_intent",
                    "agent_name": agent_name,
                    "model": model,
                    "invocation_id": inv_id,
                },
            )

    async def after_model_callback(
        self, *, callback_context: CallbackContext, llm_response: LlmResponse
    ) -> None:
        inv_id = getattr(callback_context, "invocation_id", "unknown")
        agent_name = getattr(callback_context, "agent_name", "lingobuddy")
        entry = self._llm_spans.pop(f"{inv_id}:{agent_name}", None)
        if entry:
            span, started = entry
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            with trace.use_span(span, end_on_exit=True):
                self._logger.info(
                    "LLM generation outcome",
                    extra={
                        "event_type": "llm_outcome",
                        "agent_name": agent_name,
                        "invocation_id": inv_id,
                        "outcome_status": "ok",
                        "latency_ms": latency_ms,
                    },
                )

    async def before_tool_callback(
        self, *, tool: BaseTool, tool_args: dict[str, Any], tool_context: ToolContext
    ) -> None:
        inv_id = getattr(tool_context, "invocation_id", "unknown")
        span = self._tracer.start_span(
            f"tool.execute.{tool.name}",
            context=self._parent_ctx(inv_id),
            attributes={"tool.name": tool.name},
        )
        self._tool_spans[f"{inv_id}:{tool.name}"] = (span, time.perf_counter())
        with trace.use_span(span, end_on_exit=False):
            self._logger.info(
                "Tool execution intent",
                extra={
                    "event_type": "tool_intent",
                    "tool_name": tool.name,
                    "tool_args": redact_object(tool_args),
                    "invocation_id": inv_id,
                },
            )

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> None:
        inv_id = getattr(tool_context, "invocation_id", "unknown")
        entry = self._tool_spans.pop(f"{inv_id}:{tool.name}", None)
        outcome_status = result.get("status", "ok") if isinstance(result, dict) else "ok"
        if entry:
            span, started = entry
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            span.set_attribute("tool.outcome_status", str(outcome_status))
            with trace.use_span(span, end_on_exit=True):
                self._logger.info(
                    "Tool execution outcome",
                    extra={
                        "event_type": "tool_outcome",
                        "tool_name": tool.name,
                        "outcome_status": outcome_status,
                        "latency_ms": latency_ms,
                        "result_preview": redact_object(result),
                        "invocation_id": inv_id,
                    },
                )
