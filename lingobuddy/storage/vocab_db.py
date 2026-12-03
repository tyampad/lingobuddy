"""Persistent SQLite database for SM-2 spaced-repetition vocab decks, XP, streaks, and rewards.

All seeded starter decks (Japanese, Spanish, French) and learner profiles are strictly
synthetic demo data safe for public repositories.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from lingobuddy.config import LingoBuddySettings, get_settings
from lingobuddy.schemas import LearnerLevel, SupportedLanguage, VocabCard

_SEED_VOCAB_CARDS: list[dict[str, Any]] = [
    # Japanese (sprout: ages 6-8, explorer: ages 9-12)
    {
        "card_id": "ja-sprout-01",
        "language": "japanese",
        "level": "sprout",
        "target_word": "ありがとう",
        "phonetic_guide": "arigatou (ah-ree-gah-toh)",
        "english_meaning": "thank you",
        "example_phrase": "ラーメン、ありがとう！(Raamen, arigatou! — Thank you for the ramen!)",
        "topic": "polite",
    },
    {
        "card_id": "ja-sprout-02",
        "language": "japanese",
        "level": "sprout",
        "target_word": "ねこ",
        "phonetic_guide": "neko (neh-koh)",
        "english_meaning": "cat",
        "example_phrase": "かわいい ねこ！(Kawaii neko! — Cute cat!)",
        "topic": "animals",
    },
    {
        "card_id": "ja-sprout-03",
        "language": "japanese",
        "level": "sprout",
        "target_word": "おいしい",
        "phonetic_guide": "oishii (oh-ee-shee)",
        "english_meaning": "delicious",
        "example_phrase": "この ラーメン は おいしい！(This ramen is delicious!)",
        "topic": "food",
    },
    {
        "card_id": "ja-sprout-04",
        "language": "japanese",
        "level": "sprout",
        "target_word": "おはよう",
        "phonetic_guide": "ohayou (oh-hah-yoh)",
        "english_meaning": "good morning",
        "example_phrase": "おはよう、ロボット！(Ohayou, robotto! — Good morning, robot!)",
        "topic": "greetings",
    },
    {
        "card_id": "ja-explorer-01",
        "language": "japanese",
        "level": "explorer",
        "target_word": "ラーメンをください",
        "phonetic_guide": "raamen o kudasai (rah-men oh koo-dah-sigh)",
        "english_meaning": "ramen, please",
        "example_phrase": "すみません、ラーメンをください！(Excuse me, ramen please!)",
        "topic": "food",
    },
    {
        "card_id": "ja-explorer-02",
        "language": "japanese",
        "level": "explorer",
        "target_word": "ぼうけん",
        "phonetic_guide": "bouken (boh-ken)",
        "english_meaning": "adventure",
        "example_phrase": "たのしい ぼうけん に いこう！(Let's go on a fun adventure!)",
        "topic": "adventure",
    },
    # Spanish (sprout + explorer)
    {
        "card_id": "es-sprout-01",
        "language": "spanish",
        "level": "sprout",
        "target_word": "hola",
        "phonetic_guide": "oh-lah",
        "english_meaning": "hello",
        "example_phrase": "¡Hola, amigo! (Hello, friend!)",
        "topic": "greetings",
    },
    {
        "card_id": "es-sprout-02",
        "language": "spanish",
        "level": "sprout",
        "target_word": "gracias",
        "phonetic_guide": "grah-see-ahs",
        "english_meaning": "thank you",
        "example_phrase": "¡Muchas gracias por los tacos! (Thank you very much for the tacos!)",
        "topic": "polite",
    },
    {
        "card_id": "es-sprout-03",
        "language": "spanish",
        "level": "sprout",
        "target_word": "amigo",
        "phonetic_guide": "ah-mee-goh",
        "english_meaning": "friend",
        "example_phrase": "El mono es mi amigo. (The monkey is my friend.)",
        "topic": "friends",
    },
    {
        "card_id": "es-explorer-01",
        "language": "spanish",
        "level": "explorer",
        "target_word": "mariposa",
        "phonetic_guide": "mah-ree-poh-sah",
        "english_meaning": "butterfly",
        "example_phrase": "¡Mira la mariposa azul en la selva! (Look at the blue butterfly!)",
        "topic": "animals",
    },
    {
        "card_id": "es-explorer-02",
        "language": "spanish",
        "level": "explorer",
        "target_word": "¿Dónde está el tesoro?",
        "phonetic_guide": "dohn-deh ehs-tah ehl teh-soh-roh",
        "english_meaning": "Where is the treasure?",
        "example_phrase": "Capitán, ¿dónde está el tesoro? (Captain, where is the treasure?)",
        "topic": "adventure",
    },
    # French (sprout + explorer)
    {
        "card_id": "fr-sprout-01",
        "language": "french",
        "level": "sprout",
        "target_word": "bonjour",
        "phonetic_guide": "bohn-zhoor",
        "english_meaning": "hello / good day",
        "example_phrase": "Bonjour, Monsieur le Boulanger! (Hello, Mr. Baker!)",
        "topic": "greetings",
    },
    {
        "card_id": "fr-sprout-02",
        "language": "french",
        "level": "sprout",
        "target_word": "merci",
        "phonetic_guide": "mehr-see",
        "english_meaning": "thank you",
        "example_phrase": "Merci beaucoup pour le croissant! (Thank you very much!)",
        "topic": "polite",
    },
    {
        "card_id": "fr-sprout-03",
        "language": "french",
        "level": "sprout",
        "target_word": "chat",
        "phonetic_guide": "shah",
        "english_meaning": "cat",
        "example_phrase": "Le petit chat aime le lait. (The little cat likes milk.)",
        "topic": "animals",
    },
    {
        "card_id": "fr-explorer-01",
        "language": "french",
        "level": "explorer",
        "target_word": "Je voudrais un croissant",
        "phonetic_guide": "zhuh voo-dreh uhn kwah-sahn",
        "english_meaning": "I would like a croissant",
        "example_phrase": "Bonjour! Je voudrais un croissant, s'il vous plaît.",
        "topic": "food",
    },
    {
        "card_id": "fr-explorer-02",
        "language": "french",
        "level": "explorer",
        "target_word": "étoile",
        "phonetic_guide": "ay-twahl",
        "english_meaning": "star",
        "example_phrase": "Regarde cette étoile brillante! (Look at that bright star!)",
        "topic": "space",
    },
]

REWARD_CATALOG: dict[str, dict[str, Any]] = {
    "extra_story_time": {
        "title": "15 Minutes Extra Bedtime Story Time",
        "cost_xp": 40,
        "description": "Unlock an extra bonus chapter before lights out.",
    },
    "family_movie_pick": {
        "title": "Pick Friday Family Movie Night",
        "cost_xp": 80,
        "description": "You choose the family movie and popcorn topping!",
    },
    "ice_cream_adventure": {
        "title": "Weekend Ice Cream Scoop Outing",
        "cost_xp": 120,
        "description": "Celebrate your language streak with a special ice cream stop.",
    },
    "weekend_park_quest": {
        "title": "Special Park / Museum Mini-Trip",
        "cost_xp": 150,
        "description": "Choose the destination for a family weekend outing.",
    },
}


class VocabDatabase:
    """SQLite store for SM-2 spaced-repetition decks, learner XP/streaks, and reward redemptions."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._seed_if_empty()

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS vocab_cards (
                    card_id TEXT PRIMARY KEY,
                    language TEXT NOT NULL,
                    level TEXT NOT NULL,
                    target_word TEXT NOT NULL,
                    phonetic_guide TEXT NOT NULL,
                    english_meaning TEXT NOT NULL,
                    example_phrase TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    ease_factor REAL NOT NULL,
                    interval_days INTEGER NOT NULL,
                    repetitions INTEGER NOT NULL,
                    next_review_date TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS learner_profiles (
                    learner_id TEXT PRIMARY KEY,
                    active_language TEXT NOT NULL,
                    level TEXT NOT NULL,
                    xp_stars INTEGER NOT NULL,
                    streak_days INTEGER NOT NULL,
                    words_mastered INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reward_redemptions (
                    redemption_id TEXT PRIMARY KEY,
                    learner_id TEXT NOT NULL,
                    reward_id TEXT NOT NULL,
                    reward_title TEXT NOT NULL,
                    xp_spent INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def _seed_if_empty(self) -> None:
        today_iso = date.today().isoformat()
        now_iso = datetime.now(tz=UTC).isoformat()
        with self._connect() as conn:
            card_count = conn.execute("SELECT COUNT(*) FROM vocab_cards").fetchone()[0]
            if card_count == 0:
                for card in _SEED_VOCAB_CARDS:
                    conn.execute(
                        """
                        INSERT INTO vocab_cards (
                            card_id, language, level, target_word, phonetic_guide,
                            english_meaning, example_phrase, topic, ease_factor,
                            interval_days, repetitions, next_review_date, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            card["card_id"],
                            card["language"],
                            card["level"],
                            card["target_word"],
                            card["phonetic_guide"],
                            card["english_meaning"],
                            card["example_phrase"],
                            card["topic"],
                            2.5,
                            0,
                            0,
                            today_iso,
                            now_iso,
                        ),
                    )

            prof_count = conn.execute("SELECT COUNT(*) FROM learner_profiles").fetchone()[0]
            if prof_count == 0:
                cfg = get_settings()
                conn.execute(
                    """
                    INSERT INTO learner_profiles (
                        learner_id, active_language, level, xp_stars,
                        streak_days, words_mastered, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "demo_learner",
                        cfg.default_language,
                        cfg.default_level,
                        55,  # Enough to demo redeeming extra_story_time (40 XP)
                        3,
                        4,
                        now_iso,
                    ),
                )

    def _row_to_card(self, row: sqlite3.Row) -> VocabCard:
        return VocabCard(
            card_id=row["card_id"],
            language=row["language"],
            level=row["level"],
            target_word=row["target_word"],
            phonetic_guide=row["phonetic_guide"],
            english_meaning=row["english_meaning"],
            example_phrase=row["example_phrase"],
            topic=row["topic"],
            ease_factor=float(row["ease_factor"]),
            interval_days=int(row["interval_days"]),
            repetitions=int(row["repetitions"]),
            next_review_date=row["next_review_date"],
        )

    def get_learner_profile(self, learner_id: str = "demo_learner") -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM learner_profiles WHERE learner_id = ?",
                (learner_id,),
            ).fetchone()
        if not row:
            cfg = get_settings()
            return {
                "learner_id": learner_id,
                "active_language": cfg.default_language,
                "level": cfg.default_level,
                "xp_stars": 0,
                "streak_days": 0,
                "words_mastered": 0,
            }
        return dict(row)

    def update_learner_settings(
        self,
        *,
        learner_id: str = "demo_learner",
        active_language: SupportedLanguage | None = None,
        level: LearnerLevel | None = None,
    ) -> dict[str, Any]:
        profile = self.get_learner_profile(learner_id)
        new_lang = active_language or profile["active_language"]
        new_level = level or profile["level"]
        now_iso = datetime.now(tz=UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE learner_profiles
                SET active_language = ?, level = ?, updated_at = ?
                WHERE learner_id = ?
                """,
                (new_lang, new_level, now_iso, learner_id),
            )
        return self.get_learner_profile(learner_id)

    def fetch_due_cards(
        self,
        *,
        language: SupportedLanguage,
        level: LearnerLevel | None = None,
        limit: int = 4,
    ) -> list[VocabCard]:
        """Return due cards (next_review_date <= today), falling back to lowest-mastery cards."""
        today_iso = date.today().isoformat()
        sql = "SELECT * FROM vocab_cards WHERE language = ? AND next_review_date <= ?"
        params: list[Any] = [language, today_iso]
        if level == "sprout":
            sql += " AND level = 'sprout'"
        sql += " ORDER BY repetitions ASC, next_review_date ASC LIMIT ?"
        params.append(limit)

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            if not rows:
                fallback_sql = "SELECT * FROM vocab_cards WHERE language = ?"
                fallback_params: list[Any] = [language]
                if level == "sprout":
                    fallback_sql += " AND level = 'sprout'"
                fallback_sql += " ORDER BY next_review_date ASC, repetitions ASC LIMIT ?"
                fallback_params.append(limit)
                rows = conn.execute(fallback_sql, fallback_params).fetchall()
        return [self._row_to_card(r) for r in rows]

    def get_card(self, card_id: str) -> VocabCard | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM vocab_cards WHERE card_id = ?",
                (card_id,),
            ).fetchone()
        return self._row_to_card(row) if row else None

    def find_card_by_word(
        self,
        *,
        language: SupportedLanguage,
        target_word: str,
    ) -> VocabCard | None:
        norm = target_word.strip().lower()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM vocab_cards WHERE language = ?",
                (language,),
            ).fetchall()
        for row in rows:
            if (
                row["target_word"].strip().lower() == norm
                or norm in row["phonetic_guide"].lower()
                or row["english_meaning"].strip().lower() == norm
            ):
                return self._row_to_card(row)
        return None

    def record_sm2_review(
        self,
        *,
        card_id: str,
        quality: int,
        learner_id: str = "demo_learner",
    ) -> tuple[VocabCard, int] | None:
        """Apply SM-2 spaced-repetition scheduling and award XP stars."""
        card = self.get_card(card_id)
        if card is None:
            return None

        ef = card.ease_factor
        reps = card.repetitions
        interval = card.interval_days

        if quality < 3:
            reps = 0
            interval = 1
            xp_earned = 5  # Always reward effort for kids!
        else:
            if reps == 0:
                interval = 1
            elif reps == 1:
                interval = 4
            else:
                interval = max(1, round(interval * ef))
            reps += 1
            ef = max(1.3, min(3.5, ef + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))))
            xp_earned = 10 + (quality - 2) * 5

        next_date = (date.today() + timedelta(days=interval)).isoformat()
        now_iso = datetime.now(tz=UTC).isoformat()

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE vocab_cards
                SET ease_factor = ?, interval_days = ?, repetitions = ?,
                    next_review_date = ?, updated_at = ?
                WHERE card_id = ?
                """,
                (round(ef, 2), interval, reps, next_date, now_iso, card_id),
            )
            mastered_inc = 1 if (quality >= 4 and card.repetitions == 0) else 0
            conn.execute(
                """
                UPDATE learner_profiles
                SET xp_stars = xp_stars + ?,
                    words_mastered = words_mastered + ?,
                    updated_at = ?
                WHERE learner_id = ?
                """,
                (xp_earned, mastered_inc, now_iso, learner_id),
            )
            updated_row = conn.execute(
                "SELECT * FROM vocab_cards WHERE card_id = ?",
                (card_id,),
            ).fetchone()

        return self._row_to_card(updated_row), xp_earned

    def add_custom_card(
        self,
        *,
        language: SupportedLanguage,
        level: LearnerLevel,
        target_word: str,
        phonetic_guide: str,
        english_meaning: str,
        example_phrase: str,
        topic: str = "custom",
    ) -> VocabCard:
        card_id = f"{language[:2]}-custom-{uuid.uuid4().hex[:6]}"
        today_iso = date.today().isoformat()
        now_iso = datetime.now(tz=UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO vocab_cards (
                    card_id, language, level, target_word, phonetic_guide,
                    english_meaning, example_phrase, topic, ease_factor,
                    interval_days, repetitions, next_review_date, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    card_id,
                    language,
                    level,
                    target_word,
                    phonetic_guide,
                    english_meaning,
                    example_phrase,
                    topic,
                    2.5,
                    0,
                    0,
                    today_iso,
                    now_iso,
                ),
            )
            row = conn.execute(
                "SELECT * FROM vocab_cards WHERE card_id = ?",
                (card_id,),
            ).fetchone()
        return self._row_to_card(row)

    def reset_language_deck(self, language: SupportedLanguage) -> int:
        """Reset repetition progress for all cards in a language back to due today."""
        today_iso = date.today().isoformat()
        now_iso = datetime.now(tz=UTC).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE vocab_cards
                SET ease_factor = 2.5, interval_days = 0, repetitions = 0,
                    next_review_date = ?, updated_at = ?
                WHERE language = ?
                """,
                (today_iso, now_iso, language),
            )
            return int(cur.rowcount)

    def redeem_reward(
        self,
        *,
        learner_id: str,
        reward_id: str,
    ) -> dict[str, Any]:
        reward = REWARD_CATALOG[reward_id]
        cost_xp = int(reward["cost_xp"])
        redemption_id = f"rew-{uuid.uuid4().hex[:8]}"
        now_iso = datetime.now(tz=UTC).isoformat()

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE learner_profiles
                SET xp_stars = xp_stars - ?, updated_at = ?
                WHERE learner_id = ?
                """,
                (cost_xp, now_iso, learner_id),
            )
            conn.execute(
                """
                INSERT INTO reward_redemptions (
                    redemption_id, learner_id, reward_id, reward_title,
                    xp_spent, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    redemption_id,
                    learner_id,
                    reward_id,
                    reward["title"],
                    cost_xp,
                    "parent_approved",
                    now_iso,
                ),
            )
        updated_profile = self.get_learner_profile(learner_id)
        return {
            "redemption_id": redemption_id,
            "reward_id": reward_id,
            "reward_title": reward["title"],
            "xp_spent": cost_xp,
            "remaining_xp_stars": updated_profile["xp_stars"],
            "status": "parent_approved",
            "created_at": now_iso,
        }

    def list_redemptions(self, learner_id: str = "demo_learner") -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM reward_redemptions
                WHERE learner_id = ?
                ORDER BY created_at DESC
                """,
                (learner_id,),
            ).fetchall()
        return [dict(r) for r in rows]


_DB_OVERRIDE: VocabDatabase | None = None


def set_vocab_db_override(db: VocabDatabase | None) -> None:
    """Override the active VocabDatabase instance (used in automated tests)."""
    global _DB_OVERRIDE
    _DB_OVERRIDE = db


@lru_cache(maxsize=1)
def _default_vocab_db() -> VocabDatabase:
    return VocabDatabase(get_settings().db_path)


def get_vocab_db(settings: LingoBuddySettings | None = None) -> VocabDatabase:
    """Return the active VocabDatabase instance."""
    if _DB_OVERRIDE is not None:
        return _DB_OVERRIDE
    if settings is not None:
        return VocabDatabase(settings.db_path)
    return _default_vocab_db()
