"""Self-evaluation critic sub-agent auditing translation accuracy and child-safe dialogue."""

from __future__ import annotations

from google.adk.agents import LlmAgent

from lingobuddy.config import LingoBuddySettings
from lingobuddy.prompts import ACCURACY_SAFETY_CRITIC_INSTRUCTION
from lingobuddy.sub_agents.model_router import select_model_for_task
from lingobuddy.tools.adventure_tools import (
    audit_child_safe_dialogue,
    verify_translation_and_phonetics,
)


def build_accuracy_safety_critic(settings: LingoBuddySettings | None = None) -> LlmAgent:
    """Build the automated self-evaluation critic verifying translations and child safety."""
    return LlmAgent(
        name="accuracy_and_safety_critic",
        model=select_model_for_task("safety_critique", settings),
        description=(
            "Audits drafted bilingual adventures programmatically for G-rated child safety, "
            "zero PII leakage, and verified translation/phonetic accuracy."
        ),
        instruction=ACCURACY_SAFETY_CRITIC_INSTRUCTION,
        tools=[audit_child_safe_dialogue, verify_translation_and_phonetics],
        output_key="final_kid_adventure",
    )
