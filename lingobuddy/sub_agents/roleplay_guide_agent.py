"""Higher-capability Gemini sub-agent crafting structured bilingual adventure scenes."""

from __future__ import annotations

from google.adk.agents import LlmAgent

from lingobuddy.config import LingoBuddySettings
from lingobuddy.prompts import ROLEPLAY_GUIDE_INSTRUCTION
from lingobuddy.schemas import AdventureSceneDraft
from lingobuddy.sub_agents.model_router import select_model_for_task


def build_roleplay_guide_agent(settings: LingoBuddySettings | None = None) -> LlmAgent:
    """Build the story-tier Gemini storyteller constrained by `AdventureSceneDraft`."""
    return LlmAgent(
        name="roleplay_guide_agent",
        model=select_model_for_task("creative_bilingual_story", settings),
        description=(
            "Crafts playful, age-adapted bilingual roleplay scenes weaving due vocabulary "
            "and kid interests into a strictly validated AdventureSceneDraft JSON output."
        ),
        instruction=ROLEPLAY_GUIDE_INSTRUCTION,
        output_schema=AdventureSceneDraft,
        output_key="adventure_scene_draft",
    )
