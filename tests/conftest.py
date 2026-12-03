"""Shared pytest fixtures providing isolated SQLite vocab decks and semantic memory per test."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from lingobuddy.storage.memory_store import (
    AsyncMemoryConsolidator,
    SemanticMemoryStore,
    set_memory_overrides,
)
from lingobuddy.storage.vocab_db import VocabDatabase, set_vocab_db_override


@pytest.fixture
def isolated_vocab_db(tmp_path: Path) -> Iterator[VocabDatabase]:
    """Provide a freshly seeded, isolated SQLite VocabDatabase per test."""
    db = VocabDatabase(tmp_path / "test_lingobuddy.db")
    set_vocab_db_override(db)
    try:
        yield db
    finally:
        set_vocab_db_override(None)


@pytest.fixture
def isolated_memory(
    tmp_path: Path,
) -> Iterator[tuple[SemanticMemoryStore, AsyncMemoryConsolidator]]:
    """Provide an isolated SemanticMemoryStore and AsyncMemoryConsolidator."""
    store = SemanticMemoryStore(tmp_path / "test_memory.db")
    consolidator = AsyncMemoryConsolidator(store)
    set_memory_overrides(store=store, consolidator=consolidator)
    try:
        yield store, consolidator
    finally:
        set_memory_overrides(store=None, consolidator=None)
