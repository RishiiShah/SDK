"""The refund-bot example, end to end, with the scripted in-memory engine."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "examples"))

import refund_bot  # noqa: E402
import strict_answer  # noqa: E402
from gatework.case import Outcome  # noqa: E402


def test_eu_case_goes_to_a_person_before_the_agent_runs(tmp_path: Path) -> None:
    result = refund_bot.run_case("EU", tmp_path / "refund-bot.jsonl")

    assert result.outcome is Outcome.PERSON and result.released == ()
    [line] = [json.loads(x) for x in (tmp_path / "refund-bot.jsonl").read_text().splitlines()]
    assert line["sheet"]["missing"][0]["source"] == "policy.window_days"
    assert line["attempts"] == []  # the agent never ran


def test_wrong_amount_is_retried_then_sent_and_the_refund_runs_once(tmp_path: Path) -> None:
    result = refund_bot.run_case("US", tmp_path / "t.jsonl", wrong_first=True)

    assert result.outcome is Outcome.SEND
    assert result.reply is not None and "$52.99" in result.reply
    attempts = result.record["attempts"]
    assert ["$50.00" in a["reply"] for a in attempts] == [True, False]
    assert [r.action.tool for r in result.released] == ["issue_refund"]


def test_strict_example_sends_its_claims() -> None:
    result = strict_answer.main()
    assert result.outcome is Outcome.SEND
    assert result.record["attempts"][0]["claims"][0]["fact_id"] == "F1"
