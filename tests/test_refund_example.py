"""Task 2.7: the PRD refund-bot example, end to end, with the in-memory engine."""

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent.parent / "examples"))

import refund_bot  # noqa: E402


def test_insufficient_eu_policy_escalates_with_the_prd_trace_line(tmp_path: Path) -> None:
    result = refund_bot.run_case("EU", tmp_path / "refund-bot.jsonl")

    assert result.status == "escalated"
    lines = [json.loads(x) for x in (tmp_path / "refund-bot.jsonl").read_text().splitlines()]
    lookup = lines[0]
    assert lookup["step"] == "lookup"
    assert lookup["rubric"] == "refund-rubric@v3"
    assert lookup["sufficiency"] == "insufficient"
    assert lookup["missing"] == ["mongo.policies: no record for region=EU"]
    assert lookup["next"] == "escalate"
    assert len(lines) == 1  # the model never ran


def test_wrong_order_id_is_retried_with_reason_then_passes(tmp_path: Path) -> None:
    result = refund_bot.run_case("US", tmp_path / "t.jsonl", first_answer_order_id="0000")

    assert result.status == "completed"
    answer: dict[str, Any] = result.trace.records[1]
    assert [a["action"] for a in answer["attempts"]] == ["retry", "allow"]
    assert answer["attempts"][0]["rule_results"][0]["reason"] == "Order not found: 0000"


def test_refund_above_policy_escalates_with_evidence(tmp_path: Path) -> None:
    result = refund_bot.run_case("US", tmp_path / "t.jsonl", amount=900.0)
    assert result.status == "escalated"
    assert result.reason == "Refund outside policy"
