"""Unit tests for all 12 LingoBuddy tools: schemas, SM-2 SRS, guided errors, and Parent HITL."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from google.adk.tools import FunctionTool

from lingobuddy.tools import (
    add_custom_vocabulary_word,
    audit_child_safe_dialogue,
    check_learner_xp_and_streak,
    fetch_due_vocabulary_cards,
    recall_learner_interest_memories,
    record_vocabulary_review_result,
    redeem_streak_reward,
    reset_vocabulary_deck,
    schedule_learner_memory_consolidation,
    select_language_adventure_scene,
    switch_learner_level_or_language,
    verify_translation_and_phonetics,
)


@dataclass
class FakeConfirmation:
    confirmed: bool


class FakeToolContext:
    """Minimal stand-in for ADK ToolContext to verify Parent-in-the-Loop checkpoints."""

    def __init__(self, confirmation: FakeConfirmation | None = None) -> None:
        self.tool_confirmation = confirmation
        self.confirmation_requests: list[dict[str, Any]] = []
        self.agent_name = "progress_coach_agent"
        self.invocation_id = "inv-test-parent"

    def request_confirmation(self, *, hint: str | None = None, payload: Any | None = None) -> None:
        self.confirmation_requests.append({"hint": hint, "payload": payload})


def test_all_12_tools_have_docstrings_and_valid_adk_schemas() -> None:
    all_tools = [
        fetch_due_vocabulary_cards,
        record_vocabulary_review_result,
        add_custom_vocabulary_word,
        reset_vocabulary_deck,
        select_language_adventure_scene,
        verify_translation_and_phonetics,
        audit_child_safe_dialogue,
        check_learner_xp_and_streak,
        redeem_streak_reward,
        switch_learner_level_or_language,
        recall_learner_interest_memories,
        schedule_learner_memory_consolidation,
    ]
    for fn in all_tools:
        assert fn.__doc__ and "Args:" in fn.__doc__ and "Returns:" in fn.__doc__
        decl = FunctionTool(fn)._get_declaration()
        assert decl is not None
        assert decl.name == fn.__name__
        assert decl.description


def test_multilanguage_due_cards_and_sm2_review_updates_xp(isolated_vocab_db) -> None:
    for lang in ("japanese", "spanish", "french"):
        res = fetch_due_vocabulary_cards(language=lang, level="sprout", limit=3)
        assert res["status"] == "ok"
        assert len(res["due_cards"]) >= 2

    # Guided error on unsupported language
    err = fetch_due_vocabulary_cards(language="klingon")
    assert err["status"] == "error"
    assert err["error_code"] == "UNSUPPORTED_LANGUAGE"
    assert "recovery_instructions" in err

    # Record SM-2 review and confirm XP & repetition interval increase
    review = record_vocabulary_review_result(
        card_id="ja-sprout-01",
        quality=5,
        learner_attempt="arigatou!",
    )
    assert review["status"] == "ok"
    assert review["xp_earned"] == 25
    assert review["updated_card"]["repetitions"] == 1
    assert review["updated_card"]["interval_days"] == 1


def test_add_custom_word_and_verify_translations(isolated_vocab_db) -> None:
    created = add_custom_vocabulary_word(
        language="spanish",
        level="sprout",
        target_word="dinosaurio",
        phonetic_guide="dee-noh-sow-ree-oh",
        english_meaning="dinosaur",
        example_phrase="¡El dinosaurio verde es mi amigo!",
        topic="dinosaurs",
    )
    assert created["status"] == "ok"
    assert created["card"]["target_word"] == "dinosaurio"

    verified = verify_translation_and_phonetics(
        language="spanish",
        words_to_check=["hola", "dinosaurio", "unknown_word"],
    )
    assert verified["status"] == "ok"
    assert verified["verified_count"] == 2
    assert verified["unverified_words"] == ["unknown_word"]


def test_adventure_scene_matching_and_child_safety_audit(isolated_vocab_db) -> None:
    scene = select_language_adventure_scene(
        language="japanese",
        level="sprout",
        interest_hint="ramen and cats",
    )
    assert scene["status"] == "ok"
    assert "Ramen" in scene["selected_scene"]["title"]

    safe = audit_child_safe_dialogue(
        "Mochi the space-cat waves and says Ohayou! Ready for ramen?",
        level="sprout",
    )
    assert safe["status"] == "ok"
    assert safe["safe"] is True

    unsafe = audit_child_safe_dialogue(
        "Come visit Maplewood Elementary School or email kid@example.com for a scary horror fight.",
        level="sprout",
    )
    assert unsafe["status"] == "error"
    assert unsafe["error_code"] == "CHILD_SAFETY_AUDIT_FAILED"


def test_parent_hitl_reward_redemption_and_insufficient_xp_recovery(isolated_vocab_db) -> None:
    # Seeded learner starts with 55 XP stars: 120 XP ice cream triggers encouraging guided error
    too_soon = redeem_streak_reward(
        reward_id="ice_cream_adventure",
        tool_context=FakeToolContext(),  # type: ignore[arg-type]
    )
    assert too_soon["status"] == "error"
    assert too_soon["error_code"] == "INSUFFICIENT_XP_STARS"
    assert "65 XP stars away" in too_soon["recovery_instructions"]

    # Affordable 40 XP extra_story_time pauses for Parent HITL approval first
    ctx_pending = FakeToolContext(confirmation=None)
    pending = redeem_streak_reward(
        reward_id="extra_story_time",
        tool_context=ctx_pending,  # type: ignore[arg-type]
    )
    assert pending["status"] == "pending_confirmation"
    assert len(ctx_pending.confirmation_requests) == 1
    assert check_learner_xp_and_streak()["profile"]["xp_stars"] == 55

    # Parent declines -> no XP deducted
    ctx_reject = FakeToolContext(confirmation=FakeConfirmation(confirmed=False))
    cancelled = redeem_streak_reward(
        reward_id="extra_story_time",
        tool_context=ctx_reject,  # type: ignore[arg-type]
    )
    assert cancelled["status"] == "cancelled"
    assert check_learner_xp_and_streak()["profile"]["xp_stars"] == 55

    # Parent approves -> XP deducted and redemption persisted
    ctx_approve = FakeToolContext(confirmation=FakeConfirmation(confirmed=True))
    approved = redeem_streak_reward(
        reward_id="extra_story_time",
        tool_context=ctx_approve,  # type: ignore[arg-type]
    )
    assert approved["status"] == "ok"
    assert approved["redemption"]["remaining_xp_stars"] == 15


def test_parent_hitl_level_switch_and_deck_reset(isolated_vocab_db) -> None:
    ctx_pending = FakeToolContext(confirmation=None)
    pending = switch_learner_level_or_language(
        new_language="french",
        new_level="explorer",
        tool_context=ctx_pending,  # type: ignore[arg-type]
    )
    assert pending["status"] == "pending_confirmation"

    ctx_approve = FakeToolContext(confirmation=FakeConfirmation(confirmed=True))
    updated = switch_learner_level_or_language(
        new_language="french",
        new_level="explorer",
        tool_context=ctx_approve,  # type: ignore[arg-type]
    )
    assert updated["status"] == "ok"
    assert updated["profile"]["active_language"] == "french"
    assert updated["profile"]["level"] == "explorer"

    # Reset deck also pauses for Parent confirmation
    ctx_reset_pending = FakeToolContext(confirmation=None)
    reset_wait = reset_vocabulary_deck(
        language="japanese",
        tool_context=ctx_reset_pending,  # type: ignore[arg-type]
    )
    assert reset_wait["status"] == "pending_confirmation"

    reset_done = reset_vocabulary_deck(
        language="japanese",
        tool_context=FakeToolContext(confirmation=FakeConfirmation(confirmed=True)),  # type: ignore[arg-type]
    )
    assert reset_done["status"] == "ok"
    assert reset_done["cards_reset"] >= 4
