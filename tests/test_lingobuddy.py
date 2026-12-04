"""Fast offline unit tests for minimal Japanese LingoBuddy."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.adk.apps import App
from google.adk.cli.utils.agent_loader import AgentLoader
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.tools import FunctionTool
from google.genai import types
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from lingobuddy import app, root_agent
from lingobuddy.observability import JsonLogFormatter, ObservabilityPlugin, configure_tracing
from lingobuddy.tools import (
    get_japanese_vocab,
    record_word_practice,
    redeem_star_reward,
    save_kid_interest,
)


def test_adk_discovers_app_and_model_routing() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    loaded = AgentLoader(agents_dir=str(repo_root)).load_agent("lingobuddy")
    assert isinstance(loaded, App)
    assert loaded.name == "lingobuddy"
    assert len(root_agent.sub_agents) == 1
    assert root_agent.sub_agents[0].name == "story_guide"
    assert str(root_agent.model) != str(root_agent.sub_agents[0].model)
    assert any(p.name == "lingobuddy_observability" for p in app.plugins)


def test_all_tools_expose_valid_adk_schemas() -> None:
    for fn in (get_japanese_vocab, record_word_practice, save_kid_interest, redeem_star_reward):
        decl = FunctionTool(fn)._get_declaration()
        assert decl is not None
        assert decl.name == fn.__name__


def test_vocab_practice_and_interest_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LINGOBUDDY_DB_PATH", str(tmp_path / "lingobuddy.db"))

    deck = get_japanese_vocab("sprout")
    assert deck["status"] == "ok"
    assert deck["xp_stars"] == 25
    assert any(c["romaji"] == "arigatou" for c in deck["cards"])

    res = record_word_practice("arigatou", got_it_right=True)
    assert res["status"] == "ok"
    assert res["stars_earned"] == 10
    assert res["total_xp_stars"] == 35

    bad = record_word_practice("not_a_word", got_it_right=True)
    assert bad["status"] == "error"

    saved = save_kid_interest("dinosaurs at Maplewood Elementary School")
    assert saved["status"] == "ok"
    assert saved["pii_redacted"] is True
    assert "Maplewood Elementary School" not in saved["saved"]
    assert "[REDACTED_SCHOOL]" in saved["saved"]

    blocked = save_kid_interest("kid@example.com")
    assert blocked["status"] == "blocked"


def test_parent_approval_reward_flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LINGOBUDDY_DB_PATH", str(tmp_path / "lingobuddy.db"))

    asked: list[str] = []
    pending_ctx = SimpleNamespace(
        tool_confirmation=None,
        request_confirmation=lambda hint, payload=None: asked.append(hint),
    )
    pending = redeem_star_reward("Extra bedtime story", 20, pending_ctx)  # type: ignore[arg-type]
    assert pending["status"] == "pending_parent_approval"
    assert len(asked) == 1

    approved_ctx = SimpleNamespace(tool_confirmation=SimpleNamespace(confirmed=True))
    approved = redeem_star_reward("Extra bedtime story", 20, approved_ctx)  # type: ignore[arg-type]
    assert approved["status"] == "approved"
    assert approved["remaining_xp_stars"] == 5

    too_expensive = redeem_star_reward("Pizza night", 100, pending_ctx)  # type: ignore[arg-type]
    assert too_expensive["status"] == "insufficient_stars"


@pytest.mark.asyncio
async def test_observability_json_intent_outcome_otel_and_pii_redaction() -> None:
    exporter = InMemorySpanExporter()
    configure_tracing(exporter=exporter)

    lines: list[str] = []

    class CaptureHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(self.format(record))

    plugin = ObservabilityPlugin(name="test_obs")
    handler = CaptureHandler()
    handler.setFormatter(JsonLogFormatter())
    plugin._logger.addHandler(handler)

    try:
        agent = SimpleNamespace(name="lingobuddy")
        ctx = SimpleNamespace(agent_name="lingobuddy", invocation_id="inv-42")
        tool = SimpleNamespace(name="save_kid_interest")
        req = LlmRequest(model="gemini-3.5-flash-lite")
        resp = LlmResponse(
            content=types.Content(role="model", parts=[types.Part.from_text(text="Sugoi!")])
        )

        await plugin.before_agent_callback(agent=agent, callback_context=ctx)  # type: ignore[arg-type]
        await plugin.before_model_callback(callback_context=ctx, llm_request=req)  # type: ignore[arg-type]
        await plugin.after_model_callback(callback_context=ctx, llm_response=resp)  # type: ignore[arg-type]
        await plugin.before_tool_callback(
            tool=tool,  # type: ignore[arg-type]
            tool_args={"interest": "cats at Maplewood Elementary School, kid@example.com"},
            tool_context=ctx,  # type: ignore[arg-type]
        )
        await plugin.after_tool_callback(
            tool=tool,  # type: ignore[arg-type]
            tool_args={"interest": "cats"},
            tool_context=ctx,  # type: ignore[arg-type]
            result={"status": "ok", "saved": "cats"},
        )
        await plugin.after_agent_callback(agent=agent, callback_context=ctx)  # type: ignore[arg-type]
    finally:
        plugin._logger.removeHandler(handler)

    # 1. Linked OpenTelemetry spans sharing one trace_id
    spans = exporter.get_finished_spans()
    names = {s.name for s in spans}
    assert {"agent.run.lingobuddy", "llm.generate.lingobuddy", "tool.execute.save_kid_interest"} <= names
    assert len({s.context.trace_id for s in spans}) == 1

    # 2. Structured JSON Intent vs. Outcome logs with trace_id + PII redaction
    records = [json.loads(line) for line in lines]
    intent = next(r for r in records if r.get("event_type") == "tool_intent")
    outcome = next(r for r in records if r.get("event_type") == "tool_outcome")
    assert "trace_id" in intent and "span_id" in intent
    assert "Maplewood Elementary School" not in json.dumps(intent)
    assert "kid@example.com" not in json.dumps(intent)
    assert "[REDACTED_SCHOOL]" in json.dumps(intent)
    assert "[REDACTED_EMAIL]" in json.dumps(intent)
    assert outcome["outcome_status"] == "ok"
    assert outcome["latency_ms"] >= 0.0
