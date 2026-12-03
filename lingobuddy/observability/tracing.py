"""OpenTelemetry distributed tracing setup for LingoBuddy.

Links parent/child spans end-to-end across user turns, multi-agent delegation,
LLM generations, and tool invocations. Exports to Google Cloud Trace when enabled.
"""

from __future__ import annotations

import logging
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter

from lingobuddy.config import LingoBuddySettings, get_settings

logger = logging.getLogger("lingobuddy.tracing")

_TRACER_INITIALIZED = False


def configure_tracing(
    settings: LingoBuddySettings | None = None,
    exporter: SpanExporter | None = None,
    force_reconfigure: bool = False,
) -> TracerProvider:
    """Initialize or attach exporters to LingoBuddy's OpenTelemetry TracerProvider."""
    global _TRACER_INITIALIZED
    resolved_settings = settings or get_settings()

    current_provider = trace.get_tracer_provider()
    if isinstance(current_provider, TracerProvider):
        if exporter is not None:
            current_provider.add_span_processor(SimpleSpanProcessor(exporter))
        _TRACER_INITIALIZED = True
        return current_provider

    if _TRACER_INITIALIZED and not force_reconfigure:
        return current_provider  # type: ignore[return-value]

    resource = Resource.create(
        {
            "service.name": "lingobuddy-agent",
            "service.version": "0.1.0",
            "deployment.environment": "gcp" if resolved_settings.enable_cloud_trace else "local",
        }
    )
    provider = TracerProvider(resource=resource)

    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    elif resolved_settings.enable_cloud_trace and resolved_settings.google_cloud_project:
        try:
            from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter

            cloud_exporter: Any = CloudTraceSpanExporter(
                project_id=resolved_settings.google_cloud_project
            )
            provider.add_span_processor(BatchSpanProcessor(cloud_exporter))
            logger.info(
                "Enabled Google Cloud Trace exporter",
                extra={"event_type": "tracing_init", "exporter": "cloud_trace"},
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Cloud Trace exporter unavailable; falling back to local tracing",
                extra={"event_type": "tracing_init_fallback", "error_type": type(exc).__name__},
            )

    trace.set_tracer_provider(provider)
    _TRACER_INITIALIZED = True
    return provider


def get_tracer(name: str = "lingobuddy") -> trace.Tracer:
    """Return an OpenTelemetry tracer scoped to LingoBuddy."""
    if not _TRACER_INITIALIZED:
        configure_tracing()
    return trace.get_tracer(name)
