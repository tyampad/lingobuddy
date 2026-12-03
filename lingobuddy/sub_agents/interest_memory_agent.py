"""Fast Flash sub-agent recalling kid interests and scheduling async memory updates."""

from __future__ import annotations

from google.adk.agents import LlmAgent

from lingobuddy.config import LingoBuddySettings
from lingobuddy.prompts import INTEREST_MEMORY_INSTRUCTION
from lingobuddy.sub_agents.model_router import select_model_for_task
from lingobuddy.tools.memory_tools import (
    recall_learner_interest_memories,
    schedule_learner_memory_consolidation,
)


def build_interest_memory_agent(settings: LingoBuddySettings | None = None) -> LlmAgent:
    """Build the learner interest and coaching-style memory scout."""
    return LlmAgent(
        name="interest_memory_agent",
        model=select_model_for_task("fast_tool_triage", settings),
        description=(
            "Retrieves kid interests, favorite sidekicks, and learning styles from persistent "
            "vector memory and queues non-blocking async updates."
        ),
        instruction=INTEREST_MEMORY_INSTRUCTION,
        tools=[recall_learner_interest_memories, schedule_learner_memory_consolidation],
        output_key="interest_memory_report",
    )
