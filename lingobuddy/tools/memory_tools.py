"""Semantic learner memory retrieval and non-blocking async consolidation tools."""

from __future__ import annotations

from typing import Any

from lingobuddy.schemas import ToolErrorResult
from lingobuddy.storage.memory_store import get_memory_consolidator, get_memory_store

_VALID_CATEGORIES = {
    "interest",
    "pronunciation",
    "favorite_character",
    "goal",
    "learning_style",
}


def recall_learner_interest_memories(
    query: str,
    category: str | None = None,
    top_k: int = 5,
    learner_id: str = "demo_learner",
) -> dict[str, Any]:
    """Retrieve persistent kid interests, favorite characters, and coaching cues via vector search.

    Args:
        query: Natural-language search query (e.g., 'favorite animals, characters, learning style').
        category: Optional filter ('interest', 'pronunciation', 'favorite_character',
            'goal', or 'learning_style').
        top_k: Maximum number of relevant memory records to return (1 to 10).
        learner_id: Logical synthetic learner namespace (default: 'demo_learner').

    Returns:
        Dictionary with `status="ok"` and ranked `memories`, or a `ToolErrorResult`.
    """
    if not query or not query.strip():
        return ToolErrorResult(
            error_code="EMPTY_MEMORY_QUERY",
            message="A non-empty query is required to recall learner memories.",
            recovery_instructions=(
                "Retry `recall_learner_interest_memories` with a descriptive query like "
                "'favorite themes, characters, and learning style'."
            ),
            suggested_next_tool="recall_learner_interest_memories",
        ).model_dump()

    if category is not None and category not in _VALID_CATEGORIES:
        return ToolErrorResult(
            error_code="INVALID_MEMORY_CATEGORY",
            message=f"Unknown memory category '{category}'.",
            recovery_instructions=(
                f"Pass category=None or one of {sorted(_VALID_CATEGORIES)} and retry."
            ),
            suggested_next_tool="recall_learner_interest_memories",
        ).model_dump()

    bounded_k = max(1, min(top_k, 10))
    matches = get_memory_store().search_memories(
        query=query,
        learner_id=learner_id,
        category=category,
        top_k=bounded_k,
    )
    return {
        "status": "ok",
        "query": query,
        "count": len(matches),
        "memories": matches,
    }


def schedule_learner_memory_consolidation(
    summary: str,
    category: str = "interest",
    confidence: float = 0.85,
    learner_id: str = "demo_learner",
) -> dict[str, Any]:
    """Queue a non-blocking background task to scrub child PII and consolidate a learner memory.

    Returns immediately with a `job_id` while COPPA child-PII redaction, vector embedding,
    and deduplication run asynchronously in the background.

    Args:
        summary: Short learning insight or favorite theme (e.g., 'Loves space rockets and cats').
        category: One of 'interest', 'pronunciation', 'favorite_character', 'goal', or
            'learning_style'.
        confidence: Confidence score between 0.0 and 1.0 (default: 0.85).
        learner_id: Synthetic learner namespace (default: 'demo_learner').

    Returns:
        Dictionary with `status="queued"` and `job_id`, or `ToolErrorResult` on invalid input.
    """
    if not summary or len(summary.strip()) < 3:
        return ToolErrorResult(
            error_code="MEMORY_TOO_SHORT",
            message="Memory summary must be at least 3 characters long.",
            recovery_instructions="Provide a short preference or learning insight and retry.",
            suggested_next_tool="schedule_learner_memory_consolidation",
        ).model_dump()

    if category not in _VALID_CATEGORIES:
        return ToolErrorResult(
            error_code="INVALID_MEMORY_CATEGORY",
            message=f"Invalid memory category '{category}'.",
            recovery_instructions=(
                f"Choose one of {sorted(_VALID_CATEGORIES)} and retry "
                "`schedule_learner_memory_consolidation`."
            ),
            suggested_next_tool="schedule_learner_memory_consolidation",
        ).model_dump()

    if not 0.0 <= confidence <= 1.0:
        return ToolErrorResult(
            error_code="INVALID_CONFIDENCE",
            message=f"confidence={confidence} must be between 0.0 and 1.0.",
            recovery_instructions="Set confidence between 0.0 and 1.0 (e.g., 0.85) and retry.",
            suggested_next_tool="schedule_learner_memory_consolidation",
        ).model_dump()

    job_id = get_memory_consolidator().schedule_consolidation(
        summary=summary.strip(),
        category=category,  # type: ignore[arg-type]
        learner_id=learner_id,
        confidence=confidence,
    )
    return {
        "status": "queued",
        "job_id": job_id,
        "category": category,
        "message": "Background memory consolidation queued with automatic child-PII scrubbing.",
    }
