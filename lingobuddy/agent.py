"""LingoBuddy root Coordinator agent and ADK App assembly.

Topology:
    lingobuddy_coordinator (LlmAgent, Gemini 3.5 Flash-Lite)
      ├── bilingual_adventure_pipeline (SequentialAgent)
      │     ├── adventure_context_gatherer (ParallelAgent)
      │     │     ├── srs_scheduler_agent (Gemini 3.5 Flash-Lite)
      │     │     └── interest_memory_agent (Gemini 3.5 Flash-Lite)
      │     ├── roleplay_guide_agent (Gemini 3.8 Flash, output_schema=AdventureSceneDraft)
      │     └── accuracy_and_safety_critic (Gemini 3.5 Flash-Lite, self-eval safety & translation)
      └── progress_coach_agent (Gemini 3.5 Flash-Lite, XP streaks & Parent-in-the-Loop gates)
"""

from __future__ import annotations

from google.adk.agents import LlmAgent, ParallelAgent, SequentialAgent
from google.adk.apps import App
from google.adk.apps.app import EventsCompactionConfig, ResumabilityConfig

from lingobuddy.config import LingoBuddySettings, get_settings
from lingobuddy.observability.logging_utils import configure_structured_logging
from lingobuddy.observability.pii import ChildPiiRedactor
from lingobuddy.observability.tracing import configure_tracing
from lingobuddy.plugins.guardrail_plugin import ChildSafetyGuardrailPlugin
from lingobuddy.plugins.observability_plugin import LingoObservabilityPlugin
from lingobuddy.prompts import COORDINATOR_CONSTITUTION
from lingobuddy.secrets import bootstrap_runtime_credentials
from lingobuddy.sub_agents import (
    build_accuracy_safety_critic,
    build_interest_memory_agent,
    build_progress_coach_agent,
    build_roleplay_guide_agent,
    build_srs_scheduler_agent,
    select_model_for_task,
)
from lingobuddy.tools.memory_tools import (
    recall_learner_interest_memories,
    schedule_learner_memory_consolidation,
)
from lingobuddy.tools.vocab_tools import (
    fetch_due_vocabulary_cards,
    record_vocabulary_review_result,
)


def build_lingobuddy_root_agent(settings: LingoBuddySettings | None = None) -> LlmAgent:
    """Construct LingoBuddy's multi-agent bilingual tutoring hierarchy."""
    cfg = settings or get_settings()

    # Parallel context-gathering fan-out (both on fast Flash model)
    adventure_context_gatherer = ParallelAgent(
        name="adventure_context_gatherer",
        description=(
            "Concurrently fetches due SM-2 vocabulary cards + adventure setting and recalls "
            "kid interests so storytelling begins with minimal latency."
        ),
        sub_agents=[
            build_srs_scheduler_agent(cfg),
            build_interest_memory_agent(cfg),
        ],
    )

    # Sequential bilingual roleplay pipeline: Parallel Gather -> Story Tier -> Fast Critic
    bilingual_adventure_pipeline = SequentialAgent(
        name="bilingual_adventure_pipeline",
        description=(
            "End-to-end kid-safe bilingual adventure workflow: gathers due vocab & interests "
            "in parallel, writes an age-adapted AdventureSceneDraft with the story-tier Gemini "
            "model, and runs a programmatic child-safety & translation accuracy audit."
        ),
        sub_agents=[
            adventure_context_gatherer,
            build_roleplay_guide_agent(cfg),
            build_accuracy_safety_critic(cfg),
        ],
    )

    progress_coach = build_progress_coach_agent(cfg)

    return LlmAgent(
        name="lingobuddy_coordinator",
        model=select_model_for_task("fast_tool_triage", cfg),
        description=(
            "LingoBuddy root coordinator orchestrating kid-safe Japanese, Spanish, and French "
            "roleplay adventures, SM-2 spaced repetition, async memory, and Parent HITL gates."
        ),
        instruction=COORDINATOR_CONSTITUTION,
        tools=[
            fetch_due_vocabulary_cards,
            record_vocabulary_review_result,
            recall_learner_interest_memories,
            schedule_learner_memory_consolidation,
        ],
        sub_agents=[
            bilingual_adventure_pipeline,
            progress_coach,
        ],
    )


def build_lingobuddy_app(settings: LingoBuddySettings | None = None) -> App:
    """Assemble the ADK App with compaction, resumability, child-safety, and observability."""
    cfg = settings or get_settings()
    bootstrap_runtime_credentials()
    redactor = ChildPiiRedactor(cfg)
    configure_structured_logging(level=cfg.log_level, redactor=redactor)
    configure_tracing(settings=cfg)

    coordinator = build_lingobuddy_root_agent(cfg)
    return App(
        name="lingobuddy",
        root_agent=coordinator,
        plugins=[
            ChildSafetyGuardrailPlugin(settings=cfg, redactor=redactor),
            LingoObservabilityPlugin(redactor=redactor, log_level=cfg.log_level),
        ],
        events_compaction_config=EventsCompactionConfig(
            compaction_interval=cfg.compaction_interval,
            overlap_size=cfg.compaction_overlap,
        ),
        resumability_config=ResumabilityConfig(is_resumable=True),
    )


# Canonical ADK entry points discovered by `adk web`, `adk run`, and `adk eval`.
app: App = build_lingobuddy_app()
root_agent: LlmAgent = app.root_agent  # type: ignore[assignment]
