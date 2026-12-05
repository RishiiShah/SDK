"""Unit tests for the LangGraph adapter without requiring LangGraph to be installed."""

import json
from typing import Any

from pydantic import BaseModel

from gatework import Workflow
from gatework.adapters.langgraph import GateNode, agent_from_runnable
from gatework.engines.memory import InMemoryEngine, Requirement


class Answer(BaseModel):
    order_id: str
    limit: float


class _FakeRunnable:
    def __init__(self, fn: Any) -> None:
        self._fn = fn
        self.seen: list[dict[str, Any]] = []

    def invoke(self, state: dict[str, Any]) -> dict[str, Any]:
        self.seen.append(state)
        return {"output": self._fn(state)}


def _engine() -> InMemoryEngine:
    eng = InMemoryEngine()
    eng.add_source("postgres.orders", [{"id": "8812", "limit": 100}])
    eng.add_rubric("r@v1", requires=[Requirement("postgres.orders", {"id": "{order_id}"})])
    return eng


def test_agent_from_runnable_passes_step_and_verdict_with_evidence() -> None:
    fake = _FakeRunnable(
        lambda state: {
            "order_id": state["verdict"].evidence[0].value["id"],
            "limit": state["verdict"].evidence[0].value["limit"],
        }
    )
    wf = Workflow("refunds", engine=_engine())
    wf.step("answer", sufficiency="r@v1", output=Answer)

    result = wf.run(
        agent=agent_from_runnable(fake),
        task="check 8812",
        context={"order_id": "8812"},
    )

    assert result.status == "completed"
    assert result.outputs["answer"] == Answer(order_id="8812", limit=100)
    assert fake.seen[0]["step"] == "answer"
    assert fake.seen[0]["verdict"].evidence[0].source == "postgres.orders"
    assert fake.seen[0]["verdict"].evidence[0].value == {"id": "8812", "limit": 100}


def test_gate_node_includes_json_serializable_trace() -> None:
    fake = _FakeRunnable(lambda state: {"order_id": "8812", "limit": 100})
    wf = Workflow("refunds", engine=_engine())
    wf.step("answer", sufficiency="r@v1", output=Answer)

    node = GateNode(wf, agent_from_runnable(fake))
    update = node({"task": "check 8812", "context": {"order_id": "8812"}})

    serialized = json.dumps(update)
    decoded = json.loads(serialized)
    trace = decoded["gate"]["trace"]
    assert len(trace) == 1
    assert trace[0]["step"] == "answer"
    assert trace[0]["sufficiency"] == "sufficient"
    assert trace[0]["evidence"][0]["source"] == "postgres.orders"
    assert trace[0]["attempts"][0]["action"] == "allow"


def test_gate_node_trace_records_missing_reasons_on_escalation() -> None:
    fake = _FakeRunnable(lambda state: {"order_id": "0000", "limit": 0})
    wf = Workflow("refunds", engine=_engine())
    wf.step("answer", sufficiency="r@v1", output=Answer)

    node = GateNode(wf, agent_from_runnable(fake))
    update = node({"task": "check 0000", "context": {"order_id": "0000"}})

    assert update["gate"]["status"] == "escalated"
    trace = update["gate"]["trace"]
    assert len(trace) == 1
    assert trace[0]["sufficiency"] == "insufficient"
    assert any("postgres.orders" in reason for reason in trace[0]["missing"])
