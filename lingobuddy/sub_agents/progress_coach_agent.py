"""Fast Flash sub-agent managing XP streaks, custom vocab, and Parent HITL controls."""

from __future__ import annotations

from google.adk.agents import LlmAgent

from lingobuddy.config import LingoBuddySettings
from lingobuddy.prompts import PROGRESS_COACH_INSTRUCTION
from lingobuddy.sub_agents.model_router import select_model_for_task
from lingobuddy.tools.reward_tools import (
    check_learner_xp_and_streak,
    redeem_streak_reward,
    switch_learner_level_or_language,
)
from lingobuddy.tools.vocab_tools import add_custom_vocabulary_word, reset_vocabulary_deck


def build_progress_coach_agent(settings: LingoBuddySettings | None = None) -> LlmAgent:
    """Build the XP streak, custom vocab, and Parent-in-the-Loop settings coach."""
    return LlmAgent(
        name="progress_coach_agent",
        model=select_model_for_task("fast_tool_triage", settings),
        description=(
            "Tracks XP stars and streaks, adds custom kid words, and runs Parent-in-the-Loop "
            "confirmations for reward redemptions, language/level switches, and deck resets."
        ),
        instruction=PROGRESS_COACH_INSTRUCTION,
        tools=[
            check_learner_xp_and_streak,
            add_custom_vocabulary_word,
            redeem_streak_reward,
            switch_learner_level_or_language,
            reset_vocabulary_deck,
        ],
    )
