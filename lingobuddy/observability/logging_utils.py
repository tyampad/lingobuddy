"""Structured JSON logging with child-PII scrubbing and OpenTelemetry trace correlation."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from opentelemetry import trace

from lingobuddy.observability.pii import ChildPiiRedactor

_STANDARD_RECORD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)


class StructuredJsonFormatter(logging.Formatter):
    """Formats LogRecords as Cloud-Logging-compatible JSON with PII redaction and OTel IDs."""

    def __init__(self, redactor: ChildPiiRedactor | None = None) -> None:
        super().__init__()
        self._redactor = redactor or ChildPiiRedactor()

    def format(self, record: logging.LogRecord) -> str:
        raw_message = record.getMessage()
        clean_message, msg_pii_hits = self._redactor.redact_text(raw_message)

        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": clean_message,
        }

        span = trace.get_current_span()
        span_ctx = span.get_span_context() if span else None
        if span_ctx and span_ctx.is_valid:
            payload["trace_id"] = format(span_ctx.trace_id, "032x")
            payload["span_id"] = format(span_ctx.span_id, "016x")

        extra_fields: dict[str, Any] = {}
        all_pii_hits = list(msg_pii_hits)
        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_ATTRS or key.startswith("_"):
                continue
            redacted_val, val_hits = self._redactor.redact_value(value)
            extra_fields[key] = redacted_val
            all_pii_hits.extend(val_hits)

        if extra_fields:
            payload.update(extra_fields)

        if all_pii_hits:
            payload["pii_redacted_types"] = sorted(set(all_pii_hits))

        if record.exc_info:
            exc_text = self.formatException(record.exc_info)
            clean_exc, _ = self._redactor.redact_text(exc_text)
            payload["exception"] = clean_exc

        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_structured_logging(
    level: str = "INFO",
    redactor: ChildPiiRedactor | None = None,
) -> logging.Logger:
    """Configure the root 'lingobuddy' logger with StructuredJsonFormatter."""
    buddy_logger = logging.getLogger("lingobuddy")
    buddy_logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    buddy_logger.propagate = False

    if not any(isinstance(h.formatter, StructuredJsonFormatter) for h in buddy_logger.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(StructuredJsonFormatter(redactor=redactor))
        buddy_logger.addHandler(handler)

    return buddy_logger


def log_intent_vs_outcome(
    logger: logging.Logger,
    *,
    phase: str,
    agent_name: str,
    tool_name: str,
    invocation_id: str,
    intended_action: str,
    tool_args: dict[str, Any] | None = None,
    actual_outcome: dict[str, Any] | None = None,
    outcome_status: str | None = None,
    latency_ms: float | None = None,
) -> None:
    """Emit a structured intent-vs-outcome audit record for every tool invocation."""
    extra: dict[str, Any] = {
        "event_type": f"tool_{phase}",
        "agent_name": agent_name,
        "tool_name": tool_name,
        "invocation_id": invocation_id,
        "intended_action": intended_action,
    }
    if tool_args is not None:
        extra["tool_args"] = tool_args
    if actual_outcome is not None:
        extra["actual_outcome"] = actual_outcome
    if outcome_status is not None:
        extra["outcome_status"] = outcome_status
    if latency_ms is not None:
        extra["latency_ms"] = round(latency_ms, 2)

    logger.info(
        "Tool %s: %s (%s)",
        phase,
        tool_name,
        outcome_status or "dispatched",
        extra=extra,
    )
