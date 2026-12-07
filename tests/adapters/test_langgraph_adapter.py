"""LangGraph adapter without LangGraph installed: a fake runnable and the gate node."""

from typing import Any

import pytest

from gatework import Workflow, action
from gatework.adapters.langgraph import GateNode, agent_from_runnable
from gatework.case import CaseResult, FactSheet, Outcome
from gatework.engines.memory import InMemoryEngine


class _FakeRunnable:
    def __init__(self) -> None:
        self.states: list[dict[str, Any]] = []

    def invoke(self, state: dict[str, Any], /) -> dict[str, Any]:
        self.states.append(state)
        state["tools"].call("refund", amount=5)
        return {**state, "reply": "refunded"}


def workflow(done: list[int]) -> Workflow:
    def refund(amount: int) -> None:
        done.append(amount)

    engine = InMemoryEngine()
    engine.queue_fact_sheet("r", FactSheet("c", sufficient=True, rule_book_id="r"))
    engine.queue_case_result("r", CaseResult("c", Outcome.SEND, Outcome.SEND))
    return Workflow("w", engine=engine, rule_book="r", tools=[action(refund)])


def test_runnable_gets_the_sheet_and_tools_and_its_action_is_held() -> None:
    done: list[int] = []
    runnable = _FakeRunnable()
    node = GateNode(workflow(done), agent_from_runnable(runnable))
    out = node({"task": "refund", "context": {"order_id": "1"}})["gate"]

    assert out["outcome"] == "send" and out["reply"] == "refunded"
    assert done == [5]
    state = runnable.states[0]
    assert state["attempt"] == 1 and state["reasons"] == () and state["sheet"].case_id == "c"
    assert out["record"]["actions_run"][0]["tool"] == "refund"


def test_missing_output_key_is_a_clear_error_and_the_case_goes_to_a_person() -> None:
    class Silent:
        def invoke(self, state: Any, /) -> dict[str, Any]:
            return {"other": 1}

    out = GateNode(workflow([]), agent_from_runnable(Silent()))({"task": "t"})["gate"]
    assert out["outcome"] == "person" and "reply" in out["reason"]


def test_gate_node_needs_a_task() -> None:
    with pytest.raises(KeyError, match="task"):
        GateNode(workflow([]), agent_from_runnable(_FakeRunnable()))({})
