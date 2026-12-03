"""Unit tests verifying LingoBuddy topology, strategic model routing, compaction, and sessions."""

from __future__ import annotations

from pathlib import Path

import pytest
from google.adk.agents import LlmAgent, ParallelAgent, SequentialAgent
from google.adk.apps import App
from google.adk.cli.utils.agent_loader import AgentLoader
from google.adk.sessions import DatabaseSessionService

from lingobuddy import app, root_agent
from lingobuddy.config import LingoBuddySettings, get_settings
from lingobuddy.schemas import AdventureSceneDraft


def test_agent_loader_discovers_lingobuddy_app() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    loaded = AgentLoader(agents_dir=str(repo_root)).load_agent("lingobuddy")
    assert isinstance(loaded, App)
    assert loaded.name == "lingobuddy"


def test_default_settings_use_active_ga_gemini_models_and_global_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for var in ("GOOGLE_CLOUD_LOCATION", "LINGOBUDDY_FAST_MODEL", "LINGOBUDDY_STORY_MODEL"):
        monkeypatch.delenv(var, raising=False)
    defaults = LingoBuddySettings(_env_file=None)
    assert defaults.google_cloud_location == "global"
    assert defaults.fast_model == "gemini-3.5-flash-lite"
    assert defaults.story_model == "gemini-3.8-flash"
    assert defaults.fast_model != defaults.story_model


def test_multi_agent_topology_and_strategic_model_routing() -> None:
    cfg = get_settings()
    assert isinstance(root_agent, LlmAgent)
    assert root_agent.name == "lingobuddy_coordinator"
    assert str(root_agent.model) == cfg.fast_model

    sub_by_name = {agent.name: agent for agent in root_agent.sub_agents}
    assert {"bilingual_adventure_pipeline", "progress_coach_agent"} <= set(sub_by_name)

    pipeline = sub_by_name["bilingual_adventure_pipeline"]
    assert isinstance(pipeline, SequentialAgent)
    assert [s.name for s in pipeline.sub_agents] == [
        "adventure_context_gatherer",
        "roleplay_guide_agent",
        "accuracy_and_safety_critic",
    ]

    gatherer = pipeline.sub_agents[0]
    assert isinstance(gatherer, ParallelAgent)
    assert {s.name for s in gatherer.sub_agents} == {
        "srs_scheduler_agent",
        "interest_memory_agent",
    }
    for scout in gatherer.sub_agents:
        assert str(scout.model) == cfg.fast_model

    storyteller = pipeline.sub_agents[1]
    assert isinstance(storyteller, LlmAgent)
    assert str(storyteller.model) == cfg.story_model
    assert str(storyteller.model) != str(root_agent.model)
    assert storyteller.output_schema is AdventureSceneDraft

    critic = pipeline.sub_agents[2]
    assert str(critic.model) == cfg.fast_model


def test_app_has_compaction_resumability_and_plugins() -> None:
    assert app.events_compaction_config is not None
    assert app.events_compaction_config.compaction_interval >= 1
    assert app.resumability_config is not None
    assert app.resumability_config.is_resumable is True
    plugin_names = {p.name for p in app.plugins}
    assert {"lingobuddy_child_safety_guardrails", "lingobuddy_observability"} <= plugin_names


@pytest.mark.asyncio
async def test_database_session_service_persists_state(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'adk_sessions.db'}"
    svc1 = DatabaseSessionService(db_url=db_url)
    await svc1.create_session(
        app_name="lingobuddy",
        user_id="demo_family",
        session_id="kid-sess-01",
        state={"favorite_sidekick": "Mochi"},
    )

    svc2 = DatabaseSessionService(db_url=db_url)
    reloaded = await svc2.get_session(
        app_name="lingobuddy",
        user_id="demo_family",
        session_id="kid-sess-01",
    )
    assert reloaded is not None
    assert reloaded.state["favorite_sidekick"] == "Mochi"
