"""Spaced-repetition (SM-2) vocabulary deck tools with Parent HITL reset protection."""

from __future__ import annotations

from typing import Any

from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from lingobuddy.schemas import AddCustomVocabInput, ReviewResultInput, ToolErrorResult
from lingobuddy.storage.vocab_db import get_vocab_db

_SUPPORTED_LANGUAGES = {"japanese", "spanish", "french"}
_SUPPORTED_LEVELS = {"sprout", "explorer"}


def fetch_due_vocabulary_cards(
    language: str = "",
    level: str = "",
    limit: int = 3,
    learner_id: str = "demo_learner",
) -> dict[str, Any]:
    """Fetch spaced-repetition vocabulary cards due for practice today.

    Reads the persistent SQLite SM-2 deck for the learner's active (or requested)
    language and age tier (`sprout` for ages 6-8, `explorer` for ages 9-12).

    Args:
        language: Optional language override ('japanese', 'spanish', or 'french').
            Leave empty to use the learner's active language from their profile.
        level: Optional difficulty override ('sprout' or 'explorer'). Leave empty
            to use the learner's saved level.
        limit: Number of due cards to retrieve (1 to 6, default: 3).
        learner_id: Logical synthetic learner identifier (default: 'demo_learner').

    Returns:
        Dictionary with `status="ok"`, `learner_profile`, and `due_cards`, or a
        `ToolErrorResult` with recovery instructions on invalid arguments.
    """
    store = get_vocab_db()
    profile = store.get_learner_profile(learner_id)

    resolved_lang = language.strip().lower() or profile["active_language"]
    if resolved_lang not in _SUPPORTED_LANGUAGES:
        return ToolErrorResult(
            error_code="UNSUPPORTED_LANGUAGE",
            message=f"Language '{resolved_lang}' is not supported.",
            recovery_instructions=(
                f"Retry `fetch_due_vocabulary_cards` with language set to one of "
                f"{sorted(_SUPPORTED_LANGUAGES)}."
            ),
            suggested_next_tool="fetch_due_vocabulary_cards",
        ).model_dump()

    resolved_level = level.strip().lower() or profile["level"]
    if resolved_level not in _SUPPORTED_LEVELS:
        return ToolErrorResult(
            error_code="INVALID_LEARNER_LEVEL",
            message=f"Level '{resolved_level}' is invalid.",
            recovery_instructions=(
                "Use `level='sprout'` (ages 6-8) or `level='explorer'` (ages 9-12) and retry."
            ),
            suggested_next_tool="fetch_due_vocabulary_cards",
        ).model_dump()

    bounded_limit = max(1, min(limit, 6))
    cards = store.fetch_due_cards(
        language=resolved_lang,  # type: ignore[arg-type]
        level=resolved_level,  # type: ignore[arg-type]
        limit=bounded_limit,
    )
    return {
        "status": "ok",
        "language": resolved_lang,
        "level": resolved_level,
        "learner_profile": profile,
        "due_cards": [c.model_dump() for c in cards],
    }


def record_vocabulary_review_result(
    card_id: str,
    quality: int,
    learner_attempt: str = "",
    learner_id: str = "demo_learner",
) -> dict[str, Any]:
    """Record a child's vocabulary practice attempt using SM-2 spaced repetition and award XP.

    Updates the card's ease factor, interval, and next review date in persistent SQLite
    storage and always awards encouraging XP stars—even on missed tries.

    Args:
        card_id: Exact vocabulary card ID returned by `fetch_due_vocabulary_cards`
            (e.g., 'ja-sprout-01').
        quality: SM-2 recall score from 0 to 5 (0-2 = needs review tomorrow,
            3 = got it with a hint, 4 = good recall, 5 = effortless mastery).
        learner_attempt: Optional text of what the learner tried saying.
        learner_id: Logical learner identifier (default: 'demo_learner').

    Returns:
        Dictionary with `status="ok"`, `xp_earned`, `updated_card`, and `encouragement`,
        or a `ToolErrorResult` guiding the agent to look up valid card IDs.
    """
    try:
        validated = ReviewResultInput(
            card_id=card_id,
            quality=quality,
            learner_attempt=learner_attempt,
        )
    except ValidationError as exc:
        return ToolErrorResult(
            error_code="INVALID_REVIEW_PAYLOAD",
            message=f"Review score validation failed: {exc.errors()[0]['msg']}",
            recovery_instructions=(
                "Ensure `card_id` is a valid ID from `fetch_due_vocabulary_cards` and "
                "`quality` is an integer from 0 to 5, then retry."
            ),
            suggested_next_tool="fetch_due_vocabulary_cards",
        ).model_dump()

    store = get_vocab_db()
    result = store.record_sm2_review(
        card_id=validated.card_id,
        quality=validated.quality,
        learner_id=learner_id,
    )
    if result is None:
        return ToolErrorResult(
            error_code="CARD_NOT_FOUND",
            message=f"No vocabulary card found with card_id='{validated.card_id}'.",
            recovery_instructions=(
                "Call `fetch_due_vocabulary_cards` to get valid `card_id` values before "
                "calling `record_vocabulary_review_result`."
            ),
            suggested_next_tool="fetch_due_vocabulary_cards",
        ).model_dump()

    updated_card, xp_earned = result
    encouragement = (
        "Superstar mastery! Next review scheduled further out."
        if validated.quality >= 4
        else "Awesome effort! You earned stars for trying—we'll practice this word again soon."
    )
    return {
        "status": "ok",
        "xp_earned": xp_earned,
        "encouragement": encouragement,
        "updated_card": updated_card.model_dump(),
        "learner_profile": store.get_learner_profile(learner_id),
    }


def add_custom_vocabulary_word(
    language: str,
    target_word: str,
    phonetic_guide: str,
    english_meaning: str,
    example_phrase: str,
    level: str = "sprout",
    topic: str = "custom",
) -> dict[str, Any]:
    """Add a brand-new custom vocabulary card to the persistent spaced-repetition deck.

    Validates all parameters with the strict `AddCustomVocabInput` Pydantic schema.

    Args:
        language: Target language ('japanese', 'spanish', or 'french').
        target_word: Word or short phrase in the target language (e.g., '恐竜' or 'dinosaurio').
        phonetic_guide: Kid-friendly pronunciation guide (e.g., 'kyouryuu (kyoh-ryoo)').
        english_meaning: Clear English translation (e.g., 'dinosaur').
        example_phrase: Fun G-rated example sentence using the word.
        level: Target age tier—'sprout' (6-8) or 'explorer' (9-12).
        topic: Category tag (e.g., 'dinosaurs', 'food', 'space').

    Returns:
        Dictionary with `status="ok"` and the saved `card`, or a `ToolErrorResult`.
    """
    try:
        validated = AddCustomVocabInput(
            language=language.strip().lower(),  # type: ignore[arg-type]
            level=level.strip().lower(),  # type: ignore[arg-type]
            target_word=target_word,
            phonetic_guide=phonetic_guide,
            english_meaning=english_meaning,
            example_phrase=example_phrase,
            topic=topic,
        )
    except ValidationError as exc:
        return ToolErrorResult(
            error_code="CUSTOM_VOCAB_SCHEMA_ERROR",
            message=f"Invalid custom vocabulary card: {exc.errors()[0]['msg']}",
            recovery_instructions=(
                "Provide `language` ('japanese', 'spanish', or 'french'), `level` ('sprout' or "
                "'explorer'), and non-empty `target_word`, `phonetic_guide`, `english_meaning`, "
                "and `example_phrase`, then retry `add_custom_vocabulary_word`."
            ),
            suggested_next_tool="add_custom_vocabulary_word",
        ).model_dump()

    card = get_vocab_db().add_custom_card(
        language=validated.language,
        level=validated.level,
        target_word=validated.target_word,
        phonetic_guide=validated.phonetic_guide,
        english_meaning=validated.english_meaning,
        example_phrase=validated.example_phrase,
        topic=validated.topic,
    )
    return {
        "status": "ok",
        "action": "created",
        "card": card.model_dump(),
    }


def reset_vocabulary_deck(
    language: str,
    reason: str = "Start fresh review cycle",
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Reset spaced-repetition progress for a language deck (Parent-in-the-Loop gated).

    Because resetting mastery progress is destructive, this tool pauses execution via ADK
    `tool_context.request_confirmation(...)` until a parent explicitly approves.

    Args:
        language: Language deck to reset ('japanese', 'spanish', or 'french').
        reason: Short explanation for resetting progress.
        tool_context: ADK ToolContext automatically injected for Parent HITL confirmation.

    Returns:
        `status="pending_confirmation"` before approval, `status="cancelled"` on rejection,
        `status="ok"` with `cards_reset` once approved, or `ToolErrorResult`.
    """
    norm_lang = language.strip().lower()
    if norm_lang not in _SUPPORTED_LANGUAGES:
        return ToolErrorResult(
            error_code="UNSUPPORTED_LANGUAGE",
            message=f"Cannot reset unknown language deck '{language}'.",
            recovery_instructions=(
                f"Specify one of {sorted(_SUPPORTED_LANGUAGES)} and retry `reset_vocabulary_deck`."
            ),
            suggested_next_tool="reset_vocabulary_deck",
        ).model_dump()

    if tool_context is not None:
        confirmation = tool_context.tool_confirmation
        if confirmation is None:
            tool_context.request_confirmation(
                hint=(
                    f"Parent Approval Required: Reset all spaced-repetition progress for the "
                    f"{norm_lang.title()} deck? (Reason: {reason})"
                ),
                payload={
                    "action": "reset_vocabulary_deck",
                    "language": norm_lang,
                    "reason": reason,
                },
            )
            return {
                "status": "pending_confirmation",
                "message": "Awaiting parent approval before resetting vocabulary deck.",
                "language": norm_lang,
            }
        if not confirmation.confirmed:
            return {
                "status": "cancelled",
                "message": "Parent declined deck reset; all vocabulary progress was preserved.",
                "language": norm_lang,
            }

    count = get_vocab_db().reset_language_deck(norm_lang)  # type: ignore[arg-type]
    return {
        "status": "ok",
        "language": norm_lang,
        "cards_reset": count,
        "reason": reason,
    }
