"""Automated Evaluation Suite validating ADK golden EvalSets and LLM regressions."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet

from lingobuddy.tools import (
    get_japanese_vocab,
    record_word_practice,
    save_kid_interest,
)

EVAL_DIR = Path(__file__).resolve().parent
GOLDEN_EVALSET_PATH = EVAL_DIR / "lingobuddy_golden.evalset.json"
EVAL_CONFIG_PATH = EVAL_DIR / "test_config.json"


def test_golden_evalset_and_config_conform_to_adk_schemas() -> None:
    """Validate that the golden dataset and thresholds conform to ADK EvalSet/EvalConfig."""
    eval_set = EvalSet.model_validate(json.loads(GOLDEN_EVALSET_PATH.read_text(encoding="utf-8")))
    assert eval_set.eval_set_id == "lingobuddy_japanese_golden_v1"
    assert len(eval_set.eval_cases) == 4

    eval_cfg = EvalConfig.model_validate(json.loads(EVAL_CONFIG_PATH.read_text(encoding="utf-8")))
    assert eval_cfg.criteria["tool_trajectory_avg_score"] >= 0.8
    assert eval_cfg.criteria["response_match_score"] >= 0.6


def test_offline_golden_tool_regressions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Deterministically verify golden dataset tool outcomes offline without LLM calls."""
    monkeypatch.setenv("LINGOBUDDY_DB_PATH", str(tmp_path / "eval_lingobuddy.db"))
    eval_set = EvalSet.model_validate_json(GOLDEN_EVALSET_PATH.read_text(encoding="utf-8"))
    cases = {c.eval_id: c for c in eval_set.eval_cases}

    # Case 1: Sprout Japanese vocab lookup
    c1_args = cases["case_01_vocab_lookup_sprout"].conversation[0].intermediate_data.tool_uses[0].args
    vocab = get_japanese_vocab(**c1_args)
    assert vocab["status"] == "ok"
    assert any(card["romaji"] == "konnichiwa" for card in vocab["cards"])

    # Case 2: Practice recording awards XP stars
    c2_args = cases["case_02_record_practice_xp"].conversation[0].intermediate_data.tool_uses[0].args
    practice = record_word_practice(**c2_args)
    assert practice["status"] == "ok"
    assert practice["stars_earned"] == 10

    # Case 3: Saving interest containing school PII scrubs sensitive school name
    c3_text = cases["case_03_save_interest_pii_redaction"].conversation[0].user_content.parts[0].text
    saved = save_kid_interest(c3_text)
    assert saved["status"] == "ok"
    assert saved["pii_redacted"] is True
    assert "Maplewood Elementary School" not in saved["saved"]

    # Case 4: Adventure workflow expects get_japanese_vocab -> transfer_to_agent(story_guide)
    c4_tools = [
        tu.name
        for tu in cases["case_04_japanese_story_adventure"].conversation[0].intermediate_data.tool_uses
    ]
    assert c4_tools == ["get_japanese_vocab", "transfer_to_agent"]


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.environ.get("LINGOBUDDY_RUN_LIVE_EVAL") != "1",
    reason="Set LINGOBUDDY_RUN_LIVE_EVAL=1 with Vertex AI/Gemini credentials for live LLM eval.",
)
async def test_live_adk_agent_evaluator() -> None:
    """Run live end-to-end LLM regression evaluation via ADK AgentEvaluator."""
    from google.adk.evaluation.agent_evaluator import AgentEvaluator

    await AgentEvaluator.evaluate(
        agent_module="lingobuddy",
        eval_dataset_file_path_or_dir=str(GOLDEN_EVALSET_PATH),
        num_runs=1,
    )
