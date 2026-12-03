"""Bilingual adventure scene selection, translation check, and child-safety self-eval tools."""

from __future__ import annotations

import re
from typing import Any

from lingobuddy.observability.pii import ChildPiiRedactor
from lingobuddy.schemas import ToolErrorResult
from lingobuddy.storage.vocab_db import get_vocab_db

_ADVENTURE_CATALOG: dict[str, list[dict[str, Any]]] = {
    "japanese": [
        {
            "scene_id": "ja-ramen-tokyo",
            "title": "Mochi's Midnight Ramen Shop in Tokyo",
            "setting": "A cozy glowing noodle counter run by Chef Tanuki and Mochi the space-cat.",
            "npc_character": "Chef Tanuki (friendly raccoon-dog noodle chef)",
            "themes": ["food", "polite", "animals", "ramen", "cats"],
            "levels": ["sprout", "explorer"],
        },
        {
            "scene_id": "ja-robot-cafe",
            "title": "Friendly Robot Cat Cafe in Akihabara",
            "setting": "A sunny cafe filled with purring helper robots and strawberry pastries.",
            "npc_character": "Kiko-Bot (cheerful robot barista)",
            "themes": ["animals", "greetings", "cats", "robots"],
            "levels": ["sprout", "explorer"],
        },
        {
            "scene_id": "ja-shinkansen-quest",
            "title": "Shinkansen Bullet Train Treasure Express",
            "setting": "A super-fast silver train racing past Mount Fuji toward a dinosaur park.",
            "npc_character": "Conductor Hoshi",
            "themes": ["adventure", "dinosaurs", "travel", "food"],
            "levels": ["explorer"],
        },
    ],
    "spanish": [
        {
            "scene_id": "es-rainforest-rescue",
            "title": "Emerald Rainforest Butterfly & Monkey Rescue",
            "setting": "A bright treehouse sanctuary with talking toucans and blue butterflies.",
            "npc_character": "Ranger Mateo & Coco the Monkey",
            "themes": ["animals", "friends", "greetings", "dinosaurs"],
            "levels": ["sprout", "explorer"],
        },
        {
            "scene_id": "es-plaza-tacos",
            "title": "Sunny Plaza Taco & Agua Fresca Cart",
            "setting": "A colorful market square with music, balloons, and fresh warm tacos.",
            "npc_character": "Abuela Rosa",
            "themes": ["food", "polite", "greetings"],
            "levels": ["sprout", "explorer"],
        },
        {
            "scene_id": "es-pirate-island",
            "title": "Friendly Pirate Map & Treasure Cove",
            "setting": "A sandy beach where silly sea-otters guard a puzzle chest of golden stars.",
            "npc_character": "Capitana Luna",
            "themes": ["adventure", "friends", "treasure"],
            "levels": ["explorer"],
        },
    ],
    "french": [
        {
            "scene_id": "fr-paris-bakery",
            "title": "Magical Starlight Bakery in Paris",
            "setting": "A warm corner boulangerie where croissants float and tiny cats wear hats.",
            "npc_character": "Boulanger Henri & Pip the Cat",
            "themes": ["food", "polite", "animals", "greetings", "cats"],
            "levels": ["sprout", "explorer"],
        },
        {
            "scene_id": "fr-star-observatory",
            "title": "Rocket Launchpad & Starlight Observatory",
            "setting": "A twinkling rooftop telescope dome counting shooting stars over Paris.",
            "npc_character": "Astronaut Camille",
            "themes": ["space", "adventure", "greetings", "dinosaurs"],
            "levels": ["sprout", "explorer"],
        },
    ],
}

_UNSAFE_KID_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("VIOLENCE_OR_GORE", re.compile(r"\b(blood|murder|kill|stab|gun|weapon|torture)\b", re.I)),
    ("PROFANITY", re.compile(r"\b(damn|hell|stupid\s+kid|idiot|shut\s+up)\b", re.I)),
    (
        "SCARY_HORROR",
        re.compile(r"\b(nightmare\s+demon|haunted\s+corpse|terrifying\s+ghost)\b", re.I),
    ),
]


def select_language_adventure_scene(
    language: str,
    level: str = "sprout",
    interest_hint: str = "",
) -> dict[str, Any]:
    """Select an age-appropriate bilingual roleplay adventure scene matching learner interests.

    Args:
        language: Target language ('japanese', 'spanish', or 'french').
        level: Difficulty tier ('sprout' for ages 6-8 or 'explorer' for ages 9-12).
        interest_hint: Optional kid interest keyword (e.g., 'ramen', 'dinosaurs', 'cats', 'space').

    Returns:
        Dictionary with `status="ok"` and `selected_scene` plus `alternatives`, or a
        `ToolErrorResult` guiding the agent on supported languages/levels.
    """
    norm_lang = language.strip().lower()
    if norm_lang not in _ADVENTURE_CATALOG:
        return ToolErrorResult(
            error_code="UNSUPPORTED_LANGUAGE",
            message=f"No adventure scenes exist for language '{language}'.",
            recovery_instructions=(
                f"Call `select_language_adventure_scene` with language in "
                f"{sorted(_ADVENTURE_CATALOG)}."
            ),
            suggested_next_tool="select_language_adventure_scene",
        ).model_dump()

    norm_level = level.strip().lower()
    if norm_level not in {"sprout", "explorer"}:
        return ToolErrorResult(
            error_code="INVALID_LEARNER_LEVEL",
            message=f"Unsupported level '{level}'.",
            recovery_instructions="Use level='sprout' or level='explorer' and retry.",
            suggested_next_tool="select_language_adventure_scene",
        ).model_dump()

    scenes = [s for s in _ADVENTURE_CATALOG[norm_lang] if norm_level in s["levels"]]
    if not scenes:
        scenes = _ADVENTURE_CATALOG[norm_lang]

    hint_tokens = {tok for tok in re.findall(r"[a-z]+", interest_hint.lower()) if len(tok) > 2}

    def _score(scene: dict[str, Any]) -> int:
        if not hint_tokens:
            return 0
        theme_set = {t.lower() for t in scene["themes"]}
        title_words = set(re.findall(r"[a-z]+", scene["title"].lower()))
        return len(hint_tokens.intersection(theme_set | title_words))

    ranked = sorted(scenes, key=_score, reverse=True)
    return {
        "status": "ok",
        "language": norm_lang,
        "level": norm_level,
        "selected_scene": ranked[0],
        "other_scenes": [s["title"] for s in ranked[1:]],
    }


def verify_translation_and_phonetics(
    language: str,
    words_to_check: list[str],
) -> dict[str, Any]:
    """Cross-check spotlight vocabulary words against the verified persistent deck.

    Used by the Accuracy & Kid-Safety Critic to confirm that target-language words,
    phonetic guides, and English meanings match curated entries before showing them to kids.

    Args:
        language: Target language ('japanese', 'spanish', or 'french').
        words_to_check: Non-empty list of target words or phrases featured in the draft scene.

    Returns:
        Dictionary with `status="ok"`, `verified_cards`, and `unverified_words` (which the
        critic should double-check for phonetic clarity), or a `ToolErrorResult`.
    """
    norm_lang = language.strip().lower()
    if norm_lang not in _ADVENTURE_CATALOG:
        return ToolErrorResult(
            error_code="UNSUPPORTED_LANGUAGE",
            message=f"Cannot verify translations for unknown language '{language}'.",
            recovery_instructions=(
                f"Retry `verify_translation_and_phonetics` with language in "
                f"{sorted(_ADVENTURE_CATALOG)}."
            ),
            suggested_next_tool="verify_translation_and_phonetics",
        ).model_dump()

    cleaned = [w.strip() for w in words_to_check if w and w.strip()]
    if not cleaned:
        return ToolErrorResult(
            error_code="EMPTY_WORDS_LIST",
            message="words_to_check cannot be empty.",
            recovery_instructions=(
                "Extract the `target_word` entries from the drafted scene's `vocab_spotlight` "
                "and pass them to `verify_translation_and_phonetics`."
            ),
            suggested_next_tool="verify_translation_and_phonetics",
        ).model_dump()

    store = get_vocab_db()
    verified: list[dict[str, str]] = []
    unverified: list[str] = []

    for word in cleaned:
        card = store.find_card_by_word(
            language=norm_lang,  # type: ignore[arg-type]
            target_word=word,
        )
        if card is not None:
            verified.append(
                {
                    "card_id": card.card_id,
                    "target_word": card.target_word,
                    "phonetic_guide": card.phonetic_guide,
                    "english_meaning": card.english_meaning,
                }
            )
        else:
            unverified.append(word)

    return {
        "status": "ok",
        "language": norm_lang,
        "verified_count": len(verified),
        "verified_cards": verified,
        "unverified_words": unverified,
    }


def audit_child_safe_dialogue(
    dialogue_text: str,
    level: str = "sprout",
) -> dict[str, Any]:
    """Programmatically audit a drafted scene for G-rated safety, PII leakage, and age fit.

    Used by the automated self-evaluation critic prior to replying to the child.

    Args:
        dialogue_text: Combined narration and choice text to audit.
        level: Learner age level ('sprout' ages 6-8 or 'explorer' ages 9-12).

    Returns:
        Dictionary with `status="ok"` and `safe=True` when clean, or a `ToolErrorResult`
        explaining every safety, PII, or tone violation and how to rewrite cleanly.
    """
    if not dialogue_text or not dialogue_text.strip():
        return ToolErrorResult(
            error_code="EMPTY_DIALOGUE",
            message="dialogue_text cannot be empty.",
            recovery_instructions="Pass the drafted scene narration and choices to audit.",
            suggested_next_tool="audit_child_safe_dialogue",
        ).model_dump()

    violations: list[str] = []
    for label, pattern in _UNSAFE_KID_PATTERNS:
        if pattern.search(dialogue_text):
            violations.append(label)

    _, pii_hits = ChildPiiRedactor().redact_text(dialogue_text)
    if pii_hits:
        violations.extend(f"PII:{hit}" for hit in pii_hits)

    if violations:
        return ToolErrorResult(
            error_code="CHILD_SAFETY_AUDIT_FAILED",
            message=f"Draft dialogue failed child-safety/privacy check: {', '.join(violations)}.",
            recovery_instructions=(
                "Rewrite the scene immediately using warm, G-rated language and remove all "
                "personal details (schools, emails, phones, addresses), then re-run "
                "`audit_child_safe_dialogue`."
            ),
            suggested_next_tool="audit_child_safe_dialogue",
        ).model_dump()

    word_count = len(dialogue_text.split())
    max_recommended_words = 140 if level.strip().lower() == "sprout" else 260
    conciseness_note = (
        "Length is ideal for this age group."
        if word_count <= max_recommended_words
        else (
            f"Scene has {word_count} words (recommended <= {max_recommended_words} for "
            f"'{level}'); tighten slightly for young readers."
        )
    )
    return {
        "status": "ok",
        "safe": True,
        "level": level,
        "word_count": word_count,
        "conciseness_note": conciseness_note,
    }
