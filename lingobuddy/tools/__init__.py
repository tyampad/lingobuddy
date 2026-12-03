"""LingoBuddy ADK tools with strict Pydantic validation, rich docstrings, and guided errors."""

from lingobuddy.tools.adventure_tools import (
    audit_child_safe_dialogue,
    select_language_adventure_scene,
    verify_translation_and_phonetics,
)
from lingobuddy.tools.memory_tools import (
    recall_learner_interest_memories,
    schedule_learner_memory_consolidation,
)
from lingobuddy.tools.reward_tools import (
    check_learner_xp_and_streak,
    redeem_streak_reward,
    switch_learner_level_or_language,
)
from lingobuddy.tools.vocab_tools import (
    add_custom_vocabulary_word,
    fetch_due_vocabulary_cards,
    record_vocabulary_review_result,
    reset_vocabulary_deck,
)

__all__ = [
    "add_custom_vocabulary_word",
    "audit_child_safe_dialogue",
    "check_learner_xp_and_streak",
    "fetch_due_vocabulary_cards",
    "recall_learner_interest_memories",
    "record_vocabulary_review_result",
    "redeem_streak_reward",
    "reset_vocabulary_deck",
    "schedule_learner_memory_consolidation",
    "select_language_adventure_scene",
    "switch_learner_level_or_language",
    "verify_translation_and_phonetics",
]
