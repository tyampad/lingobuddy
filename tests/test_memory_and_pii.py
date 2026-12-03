"""Unit tests for persistent SQLite SRS state, COPPA child-PII redaction, and async memory."""

from __future__ import annotations

from pathlib import Path

import pytest

from lingobuddy.observability.pii import ChildPiiRedactor
from lingobuddy.storage.vocab_db import VocabDatabase
from lingobuddy.tools.memory_tools import (
    recall_learner_interest_memories,
    schedule_learner_memory_consolidation,
)


def test_vocab_database_persists_across_restarts(tmp_path: Path) -> None:
    db_file = tmp_path / "persistent_vocab.db"
    db1 = VocabDatabase(db_file)
    db1.add_custom_card(
        language="french",
        level="sprout",
        target_word="fusée",
        phonetic_guide="foo-zay",
        english_meaning="rocket",
        example_phrase="La fusée va vers la lune!",
        topic="space",
    )

    db2 = VocabDatabase(db_file)
    found = db2.find_card_by_word(language="french", target_word="fusée")
    assert found is not None
    assert found.english_meaning == "rocket"


def test_child_pii_redactor_scrubs_schools_and_contact_info() -> None:
    redactor = ChildPiiRedactor()
    sample = (
        "I go to Maplewood Elementary School on 42 Pine Street! "
        "My parent email is parent@example.com and phone is 415-555-0192."
    )
    clean, hits = redactor.redact_text(sample)
    assert "Maplewood Elementary School" not in clean
    assert "42 Pine Street" not in clean
    assert "parent@example.com" not in clean
    assert "415-555-0192" not in clean
    assert {"SCHOOL_NAME", "STREET_ADDRESS", "EMAIL", "PHONE"}.issubset(set(hits))


@pytest.mark.asyncio
async def test_async_memory_consolidation_scrubs_child_pii(isolated_memory) -> None:
    _, consolidator = isolated_memory

    queued = schedule_learner_memory_consolidation(
        summary=(
            "Loves dinosaur museum stories! Mentioned Sunnyvale Elementary School "
            "and parent@example.com."
        ),
        category="interest",
        confidence=0.9,
    )
    assert queued["status"] == "queued"
    assert queued["job_id"].startswith("memjob-")

    records = await consolidator.flush()
    assert len(records) == 1
    assert "Sunnyvale Elementary School" not in records[0].summary
    assert "parent@example.com" not in records[0].summary
    assert "[REDACTED_SCHOOL_NAME]" in records[0].summary
    assert "[REDACTED_EMAIL]" in records[0].summary

    recalled = recall_learner_interest_memories(query="dinosaur museum stories", top_k=5)
    assert recalled["status"] == "ok"
    joined = " ".join(str(m["summary"]) for m in recalled["memories"]).lower()
    assert "dinosaur museum" in joined
