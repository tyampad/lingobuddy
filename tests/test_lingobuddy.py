"""Fast offline unit tests for minimal Japanese LingoBuddy."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from google.adk.apps import App
from google.adk.cli.utils.agent_loader import AgentLoader
from google.adk.tools import FunctionTool

from lingobuddy import root_agent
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

    saved = save_kid_interest("dinosaurs")
    assert saved["status"] == "ok"
    assert "dinosaurs" in saved["interests"]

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
