"""Strategic model router selecting fast vs. higher-capability Gemini tiers by complexity."""

from __future__ import annotations

from typing import Literal

from lingobuddy.config import LingoBuddySettings, get_settings

TaskTier = Literal["fast_tool_triage", "creative_bilingual_story", "safety_critique"]


def select_model_for_task(
    task_tier: TaskTier,
    settings: LingoBuddySettings | None = None,
) -> str:
    """Route each LingoBuddy sub-agent to the optimal Gemini model tier.

    - `fast_tool_triage` / `safety_critique` -> Fast low-latency tier (`LINGOBUDDY_FAST_MODEL`,
      default `gemini-3.5-flash-lite`)
    - `creative_bilingual_story` -> Story/reasoning tier (`LINGOBUDDY_STORY_MODEL`,
      default `gemini-3.8-flash`)
    """
    cfg = settings or get_settings()
    if task_tier == "creative_bilingual_story":
        return cfg.story_model
    return cfg.fast_model
