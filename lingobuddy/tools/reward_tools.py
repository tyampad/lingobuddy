"""XP/streak tracking and Parent-in-the-Loop gated rewards and profile setting tools."""

from __future__ import annotations

from typing import Any

from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from lingobuddy.schemas import RedeemRewardInput, ToolErrorResult
from lingobuddy.storage.vocab_db import REWARD_CATALOG, get_vocab_db

_SUPPORTED_LANGUAGES = {"japanese", "spanish", "french"}
_SUPPORTED_LEVELS = {"sprout", "explorer"}


def check_learner_xp_and_streak(learner_id: str = "demo_learner") -> dict[str, Any]:
    """Retrieve current XP stars, daily streak, active language/level, and reward catalog.

    Args:
        learner_id: Synthetic learner identifier (default: 'demo_learner').

    Returns:
        Dictionary with `status="ok"`, `profile`, `available_rewards` (annotated with
        `affordable` boolean and `xp_needed`), and past `redemptions`.
    """
    store = get_vocab_db()
    profile = store.get_learner_profile(learner_id)
    xp = int(profile["xp_stars"])

    rewards = []
    for reward_id, info in REWARD_CATALOG.items():
        cost = int(info["cost_xp"])
        rewards.append(
            {
                "reward_id": reward_id,
                "title": info["title"],
                "cost_xp": cost,
                "description": info["description"],
                "affordable": xp >= cost,
                "xp_needed": max(0, cost - xp),
            }
        )

    return {
        "status": "ok",
        "profile": profile,
        "available_rewards": rewards,
        "past_redemptions": store.list_redemptions(learner_id),
    }


def redeem_streak_reward(
    reward_id: str,
    learner_id: str = "demo_learner",
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Redeem XP stars for a real-life family reward (Parent-in-the-Loop gated).

    Validates the reward ID and checks that the child has enough XP stars. Before deducting
    XP or granting the reward, pauses execution via ADK `tool_context.request_confirmation(...)`
    so a parent can explicitly approve or decline.

    Args:
        reward_id: Reward ID—one of 'extra_story_time', 'family_movie_pick',
            'ice_cream_adventure', or 'weekend_park_quest'.
        learner_id: Synthetic learner identifier (default: 'demo_learner').
        tool_context: ADK ToolContext automatically injected for Parent HITL confirmation.

    Returns:
        - `status="pending_confirmation"` while waiting for parent approval.
        - `status="cancelled"` if the parent declines.
        - `status="ok"` with persisted `redemption` once approved.
        - `ToolErrorResult` with encouraging recovery coaching if XP is insufficient.
    """
    try:
        validated = RedeemRewardInput(reward_id=reward_id, learner_id=learner_id)  # type: ignore[arg-type]
    except ValidationError as exc:
        return ToolErrorResult(
            error_code="INVALID_REWARD_ID",
            message=f"Invalid reward request: {exc.errors()[0]['msg']}",
            recovery_instructions=(
                "Call `check_learner_xp_and_streak` to view valid `reward_id` values "
                f"({sorted(REWARD_CATALOG)}) and retry `redeem_streak_reward`."
            ),
            suggested_next_tool="check_learner_xp_and_streak",
        ).model_dump()

    store = get_vocab_db()
    profile = store.get_learner_profile(validated.learner_id)
    reward = REWARD_CATALOG[validated.reward_id]
    cost_xp = int(reward["cost_xp"])
    current_xp = int(profile["xp_stars"])

    if current_xp < cost_xp:
        shortfall = cost_xp - current_xp
        return ToolErrorResult(
            error_code="INSUFFICIENT_XP_STARS",
            message=(
                f"Need {cost_xp} XP stars for '{reward['title']}', "
                f"but learner currently has {current_xp} XP stars."
            ),
            recovery_instructions=(
                f"Cheer the learner on! Let them know they are only {shortfall} XP stars away "
                "and suggest practicing 1–2 quick vocabulary words or checking an affordable "
                "reward via `check_learner_xp_and_streak`."
            ),
            suggested_next_tool="check_learner_xp_and_streak",
        ).model_dump()

    # Parent-in-the-Loop confirmation gate before granting a real-life reward.
    if tool_context is not None:
        confirmation = tool_context.tool_confirmation
        if confirmation is None:
            tool_context.request_confirmation(
                hint=(
                    f"Parent Approval Required: Spend {cost_xp} XP stars to unlock "
                    f"'{reward['title']}'? (Remaining balance after approval: "
                    f"{current_xp - cost_xp} XP stars)"
                ),
                payload={
                    "action": "redeem_streak_reward",
                    "reward_id": validated.reward_id,
                    "reward_title": reward["title"],
                    "cost_xp": cost_xp,
                    "current_xp": current_xp,
                },
            )
            return {
                "status": "pending_confirmation",
                "message": "Awaiting parent approval before redeeming reward.",
                "reward_title": reward["title"],
                "cost_xp": cost_xp,
            }
        if not confirmation.confirmed:
            return {
                "status": "cancelled",
                "message": "Parent saved this reward for later; no XP stars were spent.",
                "reward_title": reward["title"],
            }

    redemption = store.redeem_reward(
        learner_id=validated.learner_id,
        reward_id=validated.reward_id,
    )
    return {
        "status": "ok",
        "redemption": redemption,
    }


def switch_learner_level_or_language(
    new_language: str = "",
    new_level: str = "",
    learner_id: str = "demo_learner",
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Update the learner's active language or age difficulty tier (Parent-in-the-Loop gated).

    Ensures a parent approves switching between `sprout` (ages 6-8) and `explorer` (ages 9-12)
    or changing the active study language persisted in SQLite.

    Args:
        new_language: Optional new language ('japanese', 'spanish', or 'french').
        new_level: Optional new difficulty level ('sprout' or 'explorer').
        learner_id: Synthetic learner identifier (default: 'demo_learner').
        tool_context: ADK ToolContext automatically injected for Parent HITL confirmation.

    Returns:
        `status="pending_confirmation"` prior to parent approval, `status="cancelled"` on
        rejection, `status="ok"` with updated `profile` once approved, or `ToolErrorResult`.
    """
    lang = new_language.strip().lower() or None
    lvl = new_level.strip().lower() or None

    if not lang and not lvl:
        return ToolErrorResult(
            error_code="NO_SETTINGS_SPECIFIED",
            message="Provide at least one of `new_language` or `new_level`.",
            recovery_instructions=(
                "Pass `new_language` ('japanese', 'spanish', or 'french') and/or "
                "`new_level` ('sprout' or 'explorer') and retry."
            ),
            suggested_next_tool="switch_learner_level_or_language",
        ).model_dump()

    if lang and lang not in _SUPPORTED_LANGUAGES:
        return ToolErrorResult(
            error_code="UNSUPPORTED_LANGUAGE",
            message=f"Unsupported language '{lang}'.",
            recovery_instructions=f"Choose from {sorted(_SUPPORTED_LANGUAGES)} and retry.",
            suggested_next_tool="switch_learner_level_or_language",
        ).model_dump()

    if lvl and lvl not in _SUPPORTED_LEVELS:
        return ToolErrorResult(
            error_code="INVALID_LEARNER_LEVEL",
            message=f"Unsupported level '{lvl}'.",
            recovery_instructions="Choose 'sprout' (ages 6-8) or 'explorer' (ages 9-12) and retry.",
            suggested_next_tool="switch_learner_level_or_language",
        ).model_dump()

    if tool_context is not None:
        confirmation = tool_context.tool_confirmation
        if confirmation is None:
            tool_context.request_confirmation(
                hint=(
                    f"Parent Approval Required: Update learner profile to "
                    f"language={lang or 'unchanged'}, level={lvl or 'unchanged'}?"
                ),
                payload={
                    "action": "switch_learner_level_or_language",
                    "new_language": lang,
                    "new_level": lvl,
                },
            )
            return {
                "status": "pending_confirmation",
                "message": "Awaiting parent approval before updating language/level settings.",
                "requested_language": lang,
                "requested_level": lvl,
            }
        if not confirmation.confirmed:
            return {
                "status": "cancelled",
                "message": "Parent kept current language and level settings unchanged.",
            }

    updated = get_vocab_db().update_learner_settings(
        learner_id=learner_id,
        active_language=lang,  # type: ignore[arg-type]
        level=lvl,  # type: ignore[arg-type]
    )
    return {
        "status": "ok",
        "profile": updated,
    }
