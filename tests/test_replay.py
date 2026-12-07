"""Replay: a recorded case sent again gives the same results, and differences are reported."""

import json
from pathlib import Path

from gatework import Workflow, action, replay, replay_file
from gatework.case import CaseResult, Fact, FactSheet, ItemKind, ItemResult, ItemStatus, Outcome
from gatework.engines.memory import InMemoryEngine
from gatework.trace import Trace

SHEET = FactSheet(
    "case-1",
    (Fact("F1", "order.total", value_json='{"minor": 5299}'),),
    sufficient=True,
    rule_book_id="refund",
    seal="cd" * 32,
)
RETRY = CaseResult(
    "case-1",
    Outcome.RETRY,
    Outcome.RETRY,
    items=(ItemResult(ItemKind.FACT, ItemStatus.WRONG_VALUE, fact_id="F1", reason="wrong"),),
    unchecked_share=0.5,
)
SEND = CaseResult("case-1", Outcome.SEND, Outcome.SEND)


def engine_with(*results: CaseResult) -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.queue_fact_sheet("refund", SHEET)
    for r in results:
        engine.queue_case_result("refund", r)
    return engine


def record_case(tmp_path: Path) -> Path:
    path = tmp_path / "cases.jsonl"

    def refund(amount: int) -> None:
        return None

    def agent(request: object) -> str:
        request.tools.call("refund", amount=5299)  # type: ignore[attr-defined]
        return "Refunded $52.99."

    wf = Workflow(
        "w",
        engine=engine_with(RETRY, SEND),
        rule_book="refund",
        tools=[action(refund)],
        tenant="acme",
        trace=Trace(path),
    )
    wf.run(agent, "refund", case_id="c1")
    return path


def test_a_recorded_case_replays_identically(tmp_path: Path) -> None:
    path = record_case(tmp_path)
    again = engine_with(RETRY, SEND)
    [report] = replay_file(path, again)
    assert report.same and report.checks == 2 and report.case_id == "c1"
    calls = [args for name, args in again.case_calls]
    # The sheet went back exactly as recorded, seal included, with the recorded inputs.
    assert calls[0]["fact_sheet"] == SHEET and calls[0]["tenant"] == "acme"
    assert [a.args for a in calls[1]["actions"]] == [{"amount": 5299}]
    assert [c["attempt"] for c in calls] == [1, 2]


def test_a_changed_result_is_reported(tmp_path: Path) -> None:
    record = json.loads(record_case(tmp_path).read_text().splitlines()[0])
    report = replay(record, engine_with(RETRY, CaseResult("case-1", Outcome.BLOCK)))
    assert not report.same
    [diff] = report.differences
    assert diff.check == "attempt 2"
    assert diff.replayed["result"]["outcome"] == "OUTCOME_BLOCK"


def test_an_engine_error_on_replay_is_a_difference(tmp_path: Path) -> None:
    record = json.loads(record_case(tmp_path).read_text().splitlines()[0])
    report = replay(record, engine_with())
    assert len(report.differences) == 2
    assert "EngineError" in report.differences[0].replayed["error"]
