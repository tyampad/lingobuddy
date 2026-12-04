"""Japanese vocabulary, XP star tracking, kid interests, and parent-approved reward tools."""

from __future__ import annotations

import logging
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

from google.adk.tools.tool_context import ToolContext

from lingobuddy.observability import redact_pii

logger = logging.getLogger("lingobuddy.tools")

STARTER_DECK: list[tuple[str, str, str, str]] = [
    # (level, hiragana_katakana, romaji, english)
    ("sprout", "こんにちは", "konnichiwa", "hello"),
    ("sprout", "ありがとう", "arigatou", "thank you"),
    ("sprout", "ねこ", "neko", "cat"),
    ("sprout", "いぬ", "inu", "dog"),
    ("sprout", "ラーメン", "ramen", "ramen noodles"),
    ("sprout", "すごい", "sugoi", "awesome"),
    ("explorer", "ぼうけん", "bouken", "adventure"),
    ("explorer", "ともだち", "tomodachi", "friend"),
    ("explorer", "うちゅう", "uchuu", "outer space"),
    ("explorer", "きょうりゅう", "kyouryuu", "dinosaur"),
    ("explorer", "おいしい", "oishii", "delicious"),
    ("explorer", "がんばって", "ganbatte", "do your best"),
]


def _connect() -> sqlite3.Connection:
    db_path = Path(os.environ.get("LINGOBUDDY_DB_PATH", "data/lingobuddy.db"))
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS vocab (
            romaji TEXT PRIMARY KEY,
            level TEXT NOT NULL,
            japanese TEXT NOT NULL,
            english TEXT NOT NULL,
            mastery INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS profile (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            xp_stars INTEGER NOT NULL DEFAULT 25
        );
        CREATE TABLE IF NOT EXISTS interests (
            topic TEXT PRIMARY KEY
        );
        """
    )
    conn.execute("INSERT OR IGNORE INTO profile (id, xp_stars) VALUES (1, 25)")
    if conn.execute("SELECT COUNT(*) FROM vocab").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO vocab (level, japanese, romaji, english) VALUES (?, ?, ?, ?)",
            STARTER_DECK,
        )
    conn.commit()
    return conn


def get_japanese_vocab(level: str = "sprout") -> dict[str, Any]:
    """Fetch Japanese vocabulary cards, current XP stars, and saved favorite topics.

    Args:
        level: Difficulty tier — 'sprout' (ages 6-8) or 'explorer' (ages 9-12).

    Returns:
        Dictionary with matching Japanese cards, current XP stars, and saved kid interests.
    """
    normalized = level.strip().lower()
    if normalized not in {"sprout", "explorer"}:
        return {
            "status": "error",
            "message": f"Unknown level '{level}'. Choose 'sprout' (ages 6-8) or 'explorer' (9-12).",
        }

    with _connect() as conn:
        cards = [
            dict(row)
            for row in conn.execute(
                "SELECT japanese, romaji, english, mastery FROM vocab "
                "WHERE level = ? ORDER BY mastery ASC, romaji ASC",
                (normalized,),
            ).fetchall()
        ]
        stars = conn.execute("SELECT xp_stars FROM profile WHERE id = 1").fetchone()["xp_stars"]
        interests = [
            r["topic"] for r in conn.execute("SELECT topic FROM interests ORDER BY topic").fetchall()
        ]

    return {
        "status": "ok",
        "level": normalized,
        "xp_stars": stars,
        "interests": interests,
        "cards": cards,
    }


def record_word_practice(romaji: str, got_it_right: bool) -> dict[str, Any]:
    """Record a kid's Japanese word practice attempt and award XP stars.

    Args:
        romaji: Romaji spelling of the practiced word (for example, 'arigatou' or 'neko').
        got_it_right: True if the kid answered accurately; False if they tried and need a hint.

    Returns:
        Updated mastery count, stars earned (+10 if right, +3 for trying), and total XP stars.
    """
    key = romaji.strip().lower()
    with _connect() as conn:
        row = conn.execute(
            "SELECT japanese, romaji, english, mastery FROM vocab WHERE romaji = ?",
            (key,),
        ).fetchone()
        if row is None:
            valid = [r["romaji"] for r in conn.execute("SELECT romaji FROM vocab").fetchall()]
            return {
                "status": "error",
                "message": f"Word '{romaji}' is not in the starter deck. Try one of: {valid}",
            }

        stars_earned = 10 if got_it_right else 3
        new_mastery = row["mastery"] + (1 if got_it_right else 0)
        conn.execute("UPDATE vocab SET mastery = ? WHERE romaji = ?", (new_mastery, key))
        conn.execute("UPDATE profile SET xp_stars = xp_stars + ? WHERE id = 1", (stars_earned,))
        conn.commit()
        total_stars = conn.execute("SELECT xp_stars FROM profile WHERE id = 1").fetchone()[
            "xp_stars"
        ]

    return {
        "status": "ok",
        "word": f"{row['japanese']} ({row['romaji']}) = {row['english']}",
        "got_it_right": got_it_right,
        "stars_earned": stars_earned,
        "mastery": new_mastery,
        "total_xp_stars": total_stars,
    }


def save_kid_interest(interest: str) -> dict[str, Any]:
    """Save a kid's favorite topic to SQLite after scrubbing any sensitive PII.

    Args:
        interest: Short safe topic such as 'dinosaurs', 'space rockets', 'ramen', or 'cats'.

    Returns:
        Confirmation with the scrubbed interest list, or a refusal if input was purely PII.
    """
    cleaned = interest.strip()
    if not cleaned:
        return {"status": "error", "message": "Please share a favorite topic like 'cats' or 'space'."}

    scrubbed, redacted_types = redact_pii(cleaned)
    remaining = re.sub(r"\[REDACTED_[A-Z_]+\]", "", scrubbed).strip(" .,!?")
    if redacted_types and not remaining:
        logger.warning(
            "Blocked PII-only memory write",
            extra={"event_type": "memory_pii_blocked", "redacted_types": redacted_types},
        )
        return {
            "status": "blocked",
            "redacted_types": redacted_types,
            "message": "For kid safety, please keep personal info (emails, phone numbers, schools) private.",
        }

    with _connect() as conn:
        conn.execute("INSERT OR IGNORE INTO interests (topic) VALUES (?)", (scrubbed[:80],))
        conn.commit()
        topics = [
            r["topic"] for r in conn.execute("SELECT topic FROM interests ORDER BY topic").fetchall()
        ]

    logger.info(
        "Persisted kid interest memory",
        extra={
            "event_type": "memory_saved",
            "pii_redacted": bool(redacted_types),
            "redacted_types": redacted_types,
        },
    )
    return {
        "status": "ok",
        "saved": scrubbed[:80],
        "pii_redacted": bool(redacted_types),
        "interests": topics,
    }


def redeem_star_reward(
    reward_name: str,
    star_cost: int,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Trade XP stars for a real-world family reward after Parent-in-the-Loop approval.

    Args:
        reward_name: Friendly reward description (for example, 'Extra bedtime story').
        star_cost: Positive number of XP stars to spend.
        tool_context: ADK ToolContext used to request parent confirmation.

    Returns:
        Approval status and remaining XP stars.
    """
    if star_cost <= 0:
        return {"status": "error", "message": "star_cost must be a positive whole number."}

    with _connect() as conn:
        current_stars = conn.execute("SELECT xp_stars FROM profile WHERE id = 1").fetchone()[
            "xp_stars"
        ]
        if current_stars < star_cost:
            needed = star_cost - current_stars
            return {
                "status": "insufficient_stars",
                "message": (
                    f"You have {current_stars} stars and need {needed} more for '{reward_name}'."
                ),
            }

        if not tool_context.tool_confirmation:
            tool_context.request_confirmation(
                hint=(
                    f"Parent approval needed: spend {star_cost} XP stars on '{reward_name}' "
                    f"(balance after: {current_stars - star_cost} stars)?"
                ),
                payload={"reward_name": reward_name, "star_cost": star_cost},
            )
            return {
                "status": "pending_parent_approval",
                "message": "Paused for parent approval before spending XP stars.",
            }

        if not tool_context.tool_confirmation.confirmed:
            return {
                "status": "declined_by_parent",
                "message": f"Parent kept your {current_stars} XP stars safe for later!",
            }

        new_balance = current_stars - star_cost
        conn.execute("UPDATE profile SET xp_stars = ? WHERE id = 1", (new_balance,))
        conn.commit()

    return {
        "status": "approved",
        "reward_name": reward_name,
        "stars_spent": star_cost,
        "remaining_xp_stars": new_balance,
    }
