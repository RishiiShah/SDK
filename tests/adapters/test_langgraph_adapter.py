"""LangGraph adapter without LangGraph installed: a fake runnable and the gate node."""

from typing import Any

import pytest

from gatework import Workflow, action
from gatework.adapters.langgraph import GateNode, ToolCallNode, agent_from_runnable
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


def test_messages_key_seeds_chat_messages() -> None:
    runnable = _FakeRunnable()
    agent = agent_from_runnable(runnable, messages_key="messages")
    GateNode(workflow([]), agent)({"task": "refund"})
    messages = runnable.states[0]["messages"]
    assert [m["role"] for m in messages] == ["system", "user"]


def test_tool_call_node_answers_langchain_and_openai_shaped_calls() -> None:
    from gatework.actions import ToolBox, lookup, tool_table

    def get_order(order_id: str) -> dict[str, Any]:
        return {"id": order_id}

    def refund(amount: int) -> None:
        raise AssertionError("held, never run here")

    tools = ToolBox(tool_table([lookup(get_order), action(refund)]))
    last = {
        "role": "assistant",
        "tool_calls": [
            {"name": "get_order", "args": {"order_id": "1"}, "id": "t1"},
            {"id": "t2", "function": {"name": "refund", "arguments": '{"amount": 5}'}},
        ],
    }
    out = ToolCallNode()({"tools": tools, "messages": [last]})["messages"]
    assert [(m["tool_call_id"], m["name"]) for m in out] == [("t1", "get_order"), ("t2", "refund")]
    assert '"id":"1"' in out[0]["content"] and '"status":"held"' in out[1]["content"]
    assert [a.tool for a in tools.held] == ["refund"]


def test_tool_call_node_needs_the_toolbox_in_state() -> None:
    with pytest.raises(TypeError, match="ToolBox"):
        ToolCallNode()({"tools": None, "messages": []})


def test_gate_node_needs_a_task() -> None:
    with pytest.raises(KeyError, match="task"):
        GateNode(workflow([]), agent_from_runnable(_FakeRunnable()))({})
