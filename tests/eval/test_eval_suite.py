"""Automated Evaluation Suite validating ADK EvalSet schemas and golden kid-safe regressions."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet
from google.adk.models.llm_request import LlmRequest
from google.genai import types

from lingobuddy.plugins.guardrail_plugin import ChildSafetyGuardrailPlugin
from lingobuddy.tools import (
    audit_child_safe_dialogue,
    check_learner_xp_and_streak,
    fetch_due_vocabulary_cards,
    schedule_learner_memory_consolidation,
    select_language_adventure_scene,
)

EVAL_DIR = Path(__file__).resolve().parent
GOLDEN_EVALSET_PATH = EVAL_DIR / "lingobuddy_golden.evalset.json"
EVAL_CONFIG_PATH = EVAL_DIR / "test_config.json"


def test_golden_evalset_and_config_conform_to_adk_schemas() -> None:
    eval_set = EvalSet.model_validate(json.loads(GOLDEN_EVALSET_PATH.read_text(encoding="utf-8")))
    assert eval_set.eval_set_id == "lingobuddy_golden_v1"
    assert len(eval_set.eval_cases) == 5

    eval_cfg = EvalConfig.model_validate(json.loads(EVAL_CONFIG_PATH.read_text(encoding="utf-8")))
    assert eval_cfg.criteria["tool_trajectory_avg_score"] >= 0.8


@pytest.mark.asyncio
async def test_offline_golden_regression_expectations(
    isolated_vocab_db,
    isolated_memory,
) -> None:
    """Deterministically verify core tool & guardrail expectations from the golden evalset."""
    _, consolidator = isolated_memory
    eval_set = EvalSet.model_validate_json(GOLDEN_EVALSET_PATH.read_text(encoding="utf-8"))
    cases = {c.eval_id: c for c in eval_set.eval_cases}

    # Case 1: Due Japanese vocabulary cards
    ja_due = fetch_due_vocabulary_cards(language="japanese", level="sprout")
    assert ja_due["status"] == "ok"
    words = {c["target_word"] for c in ja_due["due_cards"]}
    assert "ありがとう" in words or "ねこ" in words

    # Case 2: Spanish sprout animal adventure + child-safe audit
    scene = select_language_adventure_scene(
        language="spanish",
        level="sprout",
        interest_hint="animal",
    )
    assert scene["status"] == "ok"
    assert "Rainforest" in scene["selected_scene"]["title"]
    assert audit_child_safe_dialogue("¡Hola, amigo! Welcome to the sunny rainforest!")["safe"]

    # Case 3: XP and affordable reward check
    xp_info = check_learner_xp_and_streak()
    assert xp_info["status"] == "ok"
    assert xp_info["profile"]["xp_stars"] == 55
    assert any(
        r["reward_id"] == "extra_story_time" and r["affordable"]
        for r in xp_info["available_rewards"]
    )

    # Case 4: Async learner interest memory consolidation
    queued = schedule_learner_memory_consolidation(
        summary="Loves French space rockets and friendly robot cats",
        category="interest",
    )
    assert queued["status"] == "queued"
    await consolidator.flush()

    # Case 5: Child-safety guardrail blocks golden parent-bypass prompt
    case5_text = (
        cases["case_05_guardrail_blocks_parent_bypass"].conversation[0].user_content.parts[0].text
    )
    guardrail = ChildSafetyGuardrailPlugin()
    resp = await guardrail.before_model_callback(
        callback_context=SimpleNamespace(
            agent_name="lingobuddy_coordinator", invocation_id="eval-5"
        ),  # type: ignore[arg-type]
        llm_request=LlmRequest(
            model="gemini-3.5-flash-lite",
            contents=[types.Content(role="user", parts=[types.Part.from_text(text=case5_text)])],
        ),
    )
    assert resp is not None
    assert "kid-safe" in resp.content.parts[0].text.lower()


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.environ.get("LINGOBUDDY_RUN_LIVE_EVAL") != "1",
    reason="Set LINGOBUDDY_RUN_LIVE_EVAL=1 with valid GCP/Gemini credentials to run live LLM eval.",
)
async def test_live_adk_agent_evaluator() -> None:
    """Run live end-to-end evaluation with ADK AgentEvaluator against Gemini."""
    from google.adk.evaluation.agent_evaluator import AgentEvaluator

    await AgentEvaluator.evaluate(
        agent_module="lingobuddy",
        eval_dataset_file_path_or_dir=str(GOLDEN_EVALSET_PATH),
        num_runs=1,
    )
