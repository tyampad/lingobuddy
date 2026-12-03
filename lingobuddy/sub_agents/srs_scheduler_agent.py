"""Fast Flash sub-agent fetching due SM-2 vocabulary cards and matching adventure settings."""

from __future__ import annotations

from google.adk.agents import LlmAgent

from lingobuddy.config import LingoBuddySettings
from lingobuddy.prompts import SRS_SCHEDULER_INSTRUCTION
from lingobuddy.sub_agents.model_router import select_model_for_task
from lingobuddy.tools.adventure_tools import select_language_adventure_scene
from lingobuddy.tools.vocab_tools import fetch_due_vocabulary_cards


def build_srs_scheduler_agent(settings: LingoBuddySettings | None = None) -> LlmAgent:
    """Build the spaced-repetition vocabulary and adventure setting scout."""
    return LlmAgent(
        name="srs_scheduler_agent",
        model=select_model_for_task("fast_tool_triage", settings),
        description=(
            "Fetches due SM-2 vocabulary cards for Japanese, Spanish, or French and picks "
            "a matching kid-friendly adventure scene."
        ),
        instruction=SRS_SCHEDULER_INSTRUCTION,
        tools=[fetch_due_vocabulary_cards, select_language_adventure_scene],
        output_key="srs_schedule_report",
    )
