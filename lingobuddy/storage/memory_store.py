"""Persistent semantic vector memory for kid interests with async background consolidation.

Features:
- SQLite-backed semantic memory using normalized TF vectors and cosine similarity.
- Mandatory COPPA-inspired child-PII scrubbing before any memory is persisted.
- Non-blocking background consolidation (`AsyncMemoryConsolidator`) via
  `asyncio.create_task` + `asyncio.to_thread` so interactive roleplay turns never block.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import sqlite3
import uuid
from collections import Counter
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal

from lingobuddy.config import LingoBuddySettings, get_settings
from lingobuddy.observability.pii import ChildPiiRedactor
from lingobuddy.schemas import LearnerMemoryRecord

logger = logging.getLogger("lingobuddy.memory")

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {"a", "an", "and", "are", "for", "in", "is", "of", "on", "or", "the", "to", "with"}
)

_SEED_MEMORIES: list[tuple[str, str]] = [
    ("interest", "Learner loves dinosaurs, friendly robot cats, and cozy ramen shops."),
    ("favorite_character", "Recurring sidekick is Mochi the adventurous space-cat."),
    ("learning_style", "Responds best to silly sound-alike rhymes and short interactive choices."),
    ("goal", "Build confidence saying greetings and ordering favorite snacks politely."),
]


def _embed_text(text: str) -> dict[str, float]:
    tokens = [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS and len(t) > 1]
    if not tokens:
        return {}
    counts = Counter(tokens)
    norm = math.sqrt(sum(v * v for v in counts.values()))
    if norm == 0:
        return {}
    return {k: v / norm for k, v in counts.items()}


def _cosine_similarity(vec_a: dict[str, float], vec_b: dict[str, float]) -> float:
    if not vec_a or not vec_b:
        return 0.0
    shared = set(vec_a).intersection(vec_b)
    return sum(vec_a[k] * vec_b[k] for k in shared)


class SemanticMemoryStore:
    """Persistent vector-indexed learner memory store with automatic child-PII scrubbing."""

    def __init__(
        self,
        db_path: Path | str,
        redactor: ChildPiiRedactor | None = None,
    ) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._redactor = redactor or ChildPiiRedactor()
        self._init_schema()
        self._seed_if_empty()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS learner_memories (
                    memory_id TEXT PRIMARY KEY,
                    learner_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    embedding_json TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def _seed_if_empty(self) -> None:
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM learner_memories").fetchone()[0]
        if count == 0:
            for category, summary in _SEED_MEMORIES:
                self.add_memory(
                    summary=summary,
                    category=category,  # type: ignore[arg-type]
                    learner_id="demo_learner",
                    confidence=0.95,
                )

    def add_memory(
        self,
        *,
        summary: str,
        category: Literal[
            "interest", "pronunciation", "favorite_character", "goal", "learning_style"
        ] = "interest",
        learner_id: str = "demo_learner",
        confidence: float = 0.85,
    ) -> LearnerMemoryRecord:
        """Scrub child PII, deduplicate near-identical entries, and persist vector memory."""
        clean_summary, pii_hits = self._redactor.redact_text(summary.strip())
        if pii_hits:
            logger.info(
                "Redacted child PII before memory storage",
                extra={"event_type": "memory_pii_redacted", "pii_types": pii_hits},
            )

        new_vec = _embed_text(clean_summary)
        now_iso = datetime.now(tz=UTC).isoformat()

        with self._connect() as conn:
            existing_rows = conn.execute(
                "SELECT * FROM learner_memories WHERE learner_id = ? AND category = ?",
                (learner_id, category),
            ).fetchall()

            for row in existing_rows:
                existing_vec = json.loads(row["embedding_json"])
                if _cosine_similarity(new_vec, existing_vec) >= 0.88:
                    updated_conf = min(1.0, max(float(row["confidence"]), confidence))
                    conn.execute(
                        """
                        UPDATE learner_memories
                        SET summary = ?, embedding_json = ?, confidence = ?, created_at = ?
                        WHERE memory_id = ?
                        """,
                        (
                            clean_summary,
                            json.dumps(new_vec),
                            updated_conf,
                            now_iso,
                            row["memory_id"],
                        ),
                    )
                    return LearnerMemoryRecord(
                        memory_id=row["memory_id"],
                        learner_id=learner_id,
                        category=category,
                        summary=clean_summary,
                        confidence=updated_conf,
                        created_at=now_iso,
                    )

            memory_id = f"mem-{uuid.uuid4().hex[:8]}"
            conn.execute(
                """
                INSERT INTO learner_memories (
                    memory_id, learner_id, category, summary,
                    embedding_json, confidence, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    memory_id,
                    learner_id,
                    category,
                    clean_summary,
                    json.dumps(new_vec),
                    confidence,
                    now_iso,
                ),
            )

        return LearnerMemoryRecord(
            memory_id=memory_id,
            learner_id=learner_id,
            category=category,
            summary=clean_summary,
            confidence=confidence,
            created_at=now_iso,
        )

    def search_memories(
        self,
        query: str,
        *,
        learner_id: str = "demo_learner",
        category: str | None = None,
        top_k: int = 5,
    ) -> list[dict[str, object]]:
        """Retrieve top-k semantically relevant learner memories via cosine similarity."""
        query_vec = _embed_text(query)
        sql = "SELECT * FROM learner_memories WHERE learner_id = ?"
        params: list[object] = [learner_id]
        if category:
            sql += " AND category = ?"
            params.append(category)

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        scored: list[tuple[float, sqlite3.Row]] = []
        for row in rows:
            emb = json.loads(row["embedding_json"])
            sim = _cosine_similarity(query_vec, emb) if query_vec else 0.0
            boost = 0.15 if row["category"] == "learning_style" else 0.0
            scored.append((sim + boost, row))

        scored.sort(key=lambda pair: (pair[0], float(pair[1]["confidence"])), reverse=True)
        return [
            {
                "memory_id": row["memory_id"],
                "category": row["category"],
                "summary": row["summary"],
                "confidence": float(row["confidence"]),
                "relevance_score": round(score, 3),
            }
            for score, row in scored[:top_k]
        ]


class AsyncMemoryConsolidator:
    """Schedules memory PII scrubbing and vector consolidation as background asyncio tasks."""

    def __init__(self, store: SemanticMemoryStore) -> None:
        self._store = store
        self._pending_tasks: set[asyncio.Task[LearnerMemoryRecord]] = set()

    def schedule_consolidation(
        self,
        *,
        summary: str,
        category: Literal[
            "interest", "pronunciation", "favorite_character", "goal", "learning_style"
        ] = "interest",
        learner_id: str = "demo_learner",
        confidence: float = 0.85,
    ) -> str:
        """Queue a non-blocking async memory write/consolidation task and return a job ID."""
        job_id = f"memjob-{uuid.uuid4().hex[:8]}"

        async def _persist() -> LearnerMemoryRecord:
            record = await asyncio.to_thread(
                self._store.add_memory,
                summary=summary,
                category=category,
                learner_id=learner_id,
                confidence=confidence,
            )
            logger.info(
                "Async learner memory consolidation completed",
                extra={
                    "event_type": "async_memory_consolidated",
                    "job_id": job_id,
                    "memory_id": record.memory_id,
                    "category": record.category,
                },
            )
            return record

        try:
            loop = asyncio.get_running_loop()
            task = loop.create_task(_persist(), name=f"lingobuddy-memory-{job_id}")
            self._pending_tasks.add(task)
            task.add_done_callback(self._pending_tasks.discard)
        except RuntimeError:
            self._store.add_memory(
                summary=summary,
                category=category,
                learner_id=learner_id,
                confidence=confidence,
            )

        return job_id

    @property
    def pending_count(self) -> int:
        return len(self._pending_tasks)

    async def flush(self) -> list[LearnerMemoryRecord]:
        if not self._pending_tasks:
            return []
        return list(await asyncio.gather(*list(self._pending_tasks)))


_MEMORY_STORE_OVERRIDE: SemanticMemoryStore | None = None
_CONSOLIDATOR_OVERRIDE: AsyncMemoryConsolidator | None = None


def set_memory_overrides(
    store: SemanticMemoryStore | None = None,
    consolidator: AsyncMemoryConsolidator | None = None,
) -> None:
    """Override active memory store/consolidator instances (used in automated tests)."""
    global _MEMORY_STORE_OVERRIDE, _CONSOLIDATOR_OVERRIDE
    _MEMORY_STORE_OVERRIDE = store
    _CONSOLIDATOR_OVERRIDE = consolidator


@lru_cache(maxsize=1)
def _default_memory_store() -> SemanticMemoryStore:
    return SemanticMemoryStore(get_settings().db_path)


def get_memory_store(settings: LingoBuddySettings | None = None) -> SemanticMemoryStore:
    if _MEMORY_STORE_OVERRIDE is not None:
        return _MEMORY_STORE_OVERRIDE
    if settings is not None:
        return SemanticMemoryStore(settings.db_path)
    return _default_memory_store()


@lru_cache(maxsize=1)
def _default_memory_consolidator() -> AsyncMemoryConsolidator:
    return AsyncMemoryConsolidator(_default_memory_store())


def get_memory_consolidator(
    settings: LingoBuddySettings | None = None,
) -> AsyncMemoryConsolidator:
    if _CONSOLIDATOR_OVERRIDE is not None:
        return _CONSOLIDATOR_OVERRIDE
    if _MEMORY_STORE_OVERRIDE is not None:
        return AsyncMemoryConsolidator(_MEMORY_STORE_OVERRIDE)
    if settings is not None:
        return AsyncMemoryConsolidator(get_memory_store(settings))
    return _default_memory_consolidator()
