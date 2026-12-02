"""Requirement 8.2 (R5): escalations land in a local human queue with run id, step and reason."""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from gatework import AgentRequest, Block, Escalate, Workflow, rule
from gatework.engines.memory import InMemoryEngine, Requirement
from gatework.queue import EscalationItem, EscalationQueue


class Answer(BaseModel):
    order_id: str
    amount: float


def make_engine() -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "8812", "limit": 100}])
    engine.add_rubric("r@v1", requires=[Requirement("postgres.orders", {"id": "{order_id}"})])
    return engine


@rule
def too_big(out: Answer, ev: Any = None) -> Escalate | None:
    order = ev.get("postgres.orders", id=out.order_id)
    if out.amount > order["limit"]:
        return Escalate("amount over limit", evidence=[order])
    return None


@rule
def never(out: Answer) -> Block:
    return Block("always wrong")


def agent_returning(*answers: dict[str, Any]) -> Any:
    it = iter(answers)

    def agent(request: AgentRequest) -> Any:
        return next(it)

    return agent


def workflow(queue: EscalationQueue, **kwargs: Any) -> Workflow:
    wf = Workflow("w", engine=make_engine(), escalation_queue=queue, **kwargs)
    wf.step("lookup", sufficiency="r@v1")
    wf.step("answer", output=Answer, rules=[too_big], max_retries=0)
    return wf


GOOD = {"order_id": "8812", "amount": 10.0}


def test_queue_appends_json_lines_and_reads_them_back(tmp_path: Path) -> None:
    queue = EscalationQueue(tmp_path / "q" / "escalations.jsonl", clock=lambda: 1_700_000_000.0)
    queue.append(
        EscalationItem(run="r1", workflow="w", step="answer", reason="why", evidence=[{"a": 1}])
    )
    queue.append(EscalationItem(run="r2", workflow="w", step="lookup", reason="other"))

    lines = (tmp_path / "q" / "escalations.jsonl").read_text().splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert first["run"] == "r1" and first["step"] == "answer" and first["reason"] == "why"
    assert first["evidence"] == [{"a": 1}]
    assert first["at"] == "2023-11-14T22:13:20Z"
    assert [i.run for i in queue.items()] == ["r1", "r2"]


def test_existing_content_is_preserved_and_a_missing_file_reads_as_empty(tmp_path: Path) -> None:
    path = tmp_path / "q.jsonl"
    queue = EscalationQueue(path)
    assert queue.items() == []
    path.write_text(
        '{"run": "old", "workflow": "w", "step": "s", "reason": "r", "evidence": [], "at": "x"}\n'
    )
    queue.append(EscalationItem(run="new", workflow="w", step="s", reason="r"))
    assert [i.run for i in queue.items()] == ["old", "new"]


def test_an_escalating_rule_queues_the_run_with_its_evidence(tmp_path: Path) -> None:
    queue = EscalationQueue(tmp_path / "q.jsonl")
    big = {"order_id": "8812", "amount": 500.0}
    result = workflow(queue).run(
        agent=agent_returning(big), task="t", context={"order_id": "8812"}, run_id="r_abc"
    )

    assert result.status == "escalated"
    [item] = queue.items()
    assert (item.run, item.workflow, item.step) == ("r_abc", "w", "answer")
    assert item.reason == "amount over limit"
    assert item.evidence == [{"id": "8812", "limit": 100}]


def test_insufficient_context_queues_the_missing_items(tmp_path: Path) -> None:
    queue = EscalationQueue(tmp_path / "q.jsonl")
    result = workflow(queue).run(
        agent=agent_returning(GOOD), task="t", context={"order_id": "0000"}
    )

    assert result.status == "escalated"
    [item] = queue.items()
    assert item.step == "lookup"
    assert item.evidence == ["postgres.orders: no record for id=0000"]


def test_retries_exhausted_queues_the_run(tmp_path: Path) -> None:
    queue = EscalationQueue(tmp_path / "q.jsonl")
    wf = Workflow("w", engine=make_engine(), escalation_queue=queue)
    wf.step("answer", output=Answer, rules=[never], max_retries=1)
    result = wf.run(agent=agent_returning(GOOD, GOOD), task="t")

    assert result.status == "escalated"
    [item] = queue.items()
    assert "retries exhausted" in item.reason and "always wrong" in item.reason


def test_a_tool_call_escalation_is_queued(tmp_path: Path) -> None:
    @rule
    def no_deletes(call: Any) -> Escalate | None:
        return Escalate("deletes need a human") if call.name == "delete" else None

    queue = EscalationQueue(tmp_path / "q.jsonl")
    wf = Workflow("w", engine=make_engine(), escalation_queue=queue)
    wf.step("act", output=Answer, pre_rules=[no_deletes])

    def agent(request: AgentRequest) -> Any:
        request.check_tool_call("delete", {"id": 1})
        return GOOD

    wf.run(agent=agent, task="t")
    assert [i.reason for i in queue.items()] == ["deletes need a human"]


def test_completed_and_abstained_runs_queue_nothing(tmp_path: Path) -> None:
    queue = EscalationQueue(tmp_path / "q.jsonl")
    ok = workflow(queue).run(agent=agent_returning(GOOD), task="t", context={"order_id": "8812"})
    assert ok.status == "completed"

    wf = Workflow("w", engine=make_engine(), escalation_queue=queue)
    wf.step("lookup", sufficiency="r@v1", on_insufficient="abstain")
    assert (
        wf.run(agent=agent_returning(), task="t", context={"order_id": "0000"}).status
        == "abstained"
    )

    assert queue.items() == []


def test_warn_mode_runs_that_would_escalate_are_not_queued(tmp_path: Path) -> None:
    queue = EscalationQueue(tmp_path / "q.jsonl")
    big = {"order_id": "8812", "amount": 500.0}
    result = workflow(queue, warn_mode=True).run(
        agent=agent_returning(big), task="t", context={"order_id": "8812"}
    )
    assert result.status == "completed"
    assert queue.items() == []


def test_the_trace_records_rule_evidence_for_escalations(tmp_path: Path) -> None:
    queue = EscalationQueue(tmp_path / "q.jsonl")
    big = {"order_id": "8812", "amount": 500.0}
    result = workflow(queue).run(agent=agent_returning(big), task="t", context={"order_id": "8812"})
    rule_result = result.trace.records[1]["attempts"][0]["rule_results"][0]
    assert rule_result["evidence"] == [{"id": "8812", "limit": 100}]


def test_runs_without_a_queue_still_work() -> None:
    wf = Workflow("w", engine=make_engine())
    wf.step("answer", output=Answer, rules=[never])
    assert wf.run(agent=agent_returning(GOOD), task="t").status == "escalated"
