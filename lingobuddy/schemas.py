"""Strict Pydantic v2 JSON schemas for LingoBuddy tools and structured adventure outputs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SupportedLanguage = Literal["japanese", "spanish", "french"]
LearnerLevel = Literal["sprout", "explorer"]


class StrictSchema(BaseModel):
    """Base model that forbids unexpected keys to keep LLM tool arguments strict."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ToolErrorResult(StrictSchema):
    """Structured error response giving the LLM clear recovery steps instead of crashing."""

    status: Literal["error"] = "error"
    error_code: str = Field(..., description="Machine-readable error identifier.")
    message: str = Field(..., description="Human-readable explanation of what failed.")
    recovery_instructions: str = Field(
        ...,
        description="Actionable step-by-step guidance telling the agent how to recover.",
    )
    suggested_next_tool: str | None = Field(
        default=None,
        description="Optional recommended follow-up tool to call next.",
    )


class VocabCard(StrictSchema):
    """A spaced-repetition vocabulary card with phonetic guidance for kids."""

    card_id: str
    language: SupportedLanguage
    level: LearnerLevel
    target_word: str = Field(..., min_length=1, max_length=120)
    phonetic_guide: str = Field(..., min_length=1, max_length=120)
    english_meaning: str = Field(..., min_length=1, max_length=120)
    example_phrase: str = Field(..., min_length=1, max_length=240)
    topic: str = Field(default="everyday")
    ease_factor: float = Field(default=2.5, ge=1.3, le=3.5)
    interval_days: int = Field(default=0, ge=0)
    repetitions: int = Field(default=0, ge=0)
    next_review_date: str


class AddCustomVocabInput(StrictSchema):
    """Validated input schema for adding a custom kid vocabulary word."""

    language: SupportedLanguage
    level: LearnerLevel = "sprout"
    target_word: str = Field(..., min_length=1, max_length=80)
    phonetic_guide: str = Field(..., min_length=1, max_length=100)
    english_meaning: str = Field(..., min_length=1, max_length=100)
    example_phrase: str = Field(..., min_length=3, max_length=200)
    topic: str = Field(default="custom", min_length=1, max_length=40)


class ReviewResultInput(StrictSchema):
    """Validated SM-2 review score input (0=forgot .. 5=effortless mastery)."""

    card_id: str = Field(..., min_length=3, max_length=64)
    quality: int = Field(
        ...,
        ge=0,
        le=5,
        description="SM-2 recall quality: 0-2 needs review soon, 3 hard, 4 good, 5 effortless.",
    )
    learner_attempt: str = Field(
        default="",
        max_length=200,
        description="Optional phrase the learner tried (scrubbed for PII before logging).",
    )


class VocabSpotlight(StrictSchema):
    """A vocabulary word highlighted inside a roleplay story scene."""

    target_word: str = Field(..., description="Word or phrase in the target language.")
    phonetic_guide: str = Field(..., description="Kid-friendly pronunciation guide.")
    english_meaning: str = Field(..., description="Plain English translation.")
    fun_memory_tip: str = Field(..., description="Playful mnemonic or rhyme for kids.")


class AdventureChoice(StrictSchema):
    """A branching reply option the kid can pick to continue the roleplay."""

    choice_label: str = Field(..., description="Short option label, e.g., 'Option A'.")
    target_phrase: str = Field(..., description="Phrase to say in the target language.")
    phonetic_guide: str = Field(..., description="Easy pronunciation breakdown.")
    english_meaning: str = Field(..., description="What the phrase means in English.")


class AdventureSceneDraft(StrictSchema):
    """Structured output schema produced by the Roleplay Guide agent."""

    language: SupportedLanguage
    level: LearnerLevel
    adventure_title: str = Field(..., description="Fun title for the mini-adventure.")
    scene_narration: str = Field(
        ...,
        description="Age-appropriate, upbeat story narration weaving in due vocab words.",
    )
    vocab_spotlight: list[VocabSpotlight] = Field(..., min_length=1, max_length=4)
    kid_choices: list[AdventureChoice] = Field(..., min_length=2, max_length=3)
    gentle_coach_tip: str = Field(
        ...,
        description="Encouraging tip tailored to sprout (6-8) or explorer (9-12) level.",
    )
    bonus_xp_challenge: str = Field(
        ...,
        description="Optional playful challenge to earn +15 bonus XP stars.",
    )


class RedeemRewardInput(StrictSchema):
    """Validated input schema for redeeming a real-life streak reward (Parent HITL gated)."""

    reward_id: Literal[
        "extra_story_time",
        "family_movie_pick",
        "ice_cream_adventure",
        "weekend_park_quest",
    ] = Field(..., description="Catalog reward identifier.")
    learner_id: str = Field(default="demo_learner", min_length=1, max_length=64)


class LearnerMemoryRecord(StrictSchema):
    """A child-safe interest or learning insight stored after COPPA PII scrubbing."""

    memory_id: str
    learner_id: str
    category: Literal["interest", "pronunciation", "favorite_character", "goal", "learning_style"]
    summary: str = Field(..., min_length=3, max_length=400)
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    created_at: str
