"""LangGraph adapter with real graphs: a graph as the agent, and the checked case as a node."""

import json
from typing import Annotated, Any, TypedDict

import pytest

pytest.importorskip("langgraph")

from langchain_core.messages import AIMessage, ToolMessage  # noqa: E402
from langgraph.graph import END, START, StateGraph  # noqa: E402
from langgraph.graph.message import add_messages  # noqa: E402
from langgraph.prebuilt import tools_condition  # noqa: E402

from gatework import Workflow, action, lookup  # noqa: E402
from gatework.adapters.langgraph import GateNode, ToolCallNode, agent_from_runnable  # noqa: E402
from gatework.case import CaseResult, FactSheet, Outcome  # noqa: E402
from gatework.engines.memory import InMemoryEngine  # noqa: E402


class AgentState(TypedDict, total=False):
    task: str
    context: dict[str, Any]
    sheet: Any
    attempt: int
    reasons: Any
    tools: Any
    reply: str


class Outer(TypedDict, total=False):
    task: str
    gate: dict[str, Any]
    route: str


def agent_graph() -> Any:
    def answer(state: AgentState) -> dict[str, Any]:
        state["tools"].call("refund", amount=5)
        wrong = state["attempt"] == 1
        return {"reply": "refund $5" if not wrong else "refund $50"}

    graph = StateGraph(AgentState)
    graph.add_node("answer", answer)
    graph.add_edge(START, "answer")
    graph.add_edge("answer", END)
    return graph.compile()


def test_a_graph_agent_retries_and_its_action_runs_once_after_send() -> None:
    done: list[int] = []

    def refund(amount: int) -> None:
        done.append(amount)

    engine = InMemoryEngine()
    engine.queue_fact_sheet("r", FactSheet("c", sufficient=True, rule_book_id="r"))
    engine.queue_case_result("r", CaseResult("c", Outcome.RETRY, Outcome.RETRY, reason="$50"))
    engine.queue_case_result("r", CaseResult("c", Outcome.SEND, Outcome.SEND))
    wf = Workflow("w", engine=engine, rule_book="r", tools=[action(refund)])

    outer = StateGraph(Outer)
    outer.add_node("gate", GateNode(wf, agent_from_runnable(agent_graph())))
    outer.add_node("human", lambda state: {"route": "human"})
    outer.add_node("done", lambda state: {"route": "done"})
    outer.add_edge(START, "gate")
    outer.add_conditional_edges(
        "gate",
        lambda s: "done" if s["gate"]["outcome"] == "send" else "human",
        {"human": "human", "done": "done"},
    )
    outer.add_edge("human", END)
    outer.add_edge("done", END)
    final = outer.compile().invoke({"task": "refund"})

    assert final["route"] == "done" and final["gate"]["reply"] == "refund $5"
    assert done == [5]
    assert len(final["gate"]["record"]["attempts"]) == 2


class ChatState(TypedDict, total=False):
    messages: Annotated[list[Any], add_messages]
    sheet: Any
    reasons: Any
    tools: Any
    attempt: int
    reply: str


def tool_calling_graph() -> Any:
    """A ToolNode-style agent: a scripted model node, a tool node, and tools_condition routing."""

    def model(state: ChatState) -> dict[str, Any]:
        messages = state["messages"]
        tool_messages = [m for m in messages if isinstance(m, ToolMessage)]
        if not tool_messages:
            calls = [{"name": "get_order", "args": {"order_id": "8812"}, "id": "t1"}]
            return {"messages": [AIMessage("", tool_calls=calls)]}
        if len(tool_messages) == 1:
            order = json.loads(str(tool_messages[0].content))
            args = {"amount": 50 if state["attempt"] == 1 else order["total"]}
            return {
                "messages": [
                    AIMessage("", tool_calls=[{"name": "refund", "args": args, "id": "t2"}])
                ]
            }
        held = json.loads(str(tool_messages[1].content))
        reply = f"Refund of ${held['args']['amount']} requested."
        return {"messages": [AIMessage(reply)], "reply": reply}

    graph = StateGraph(ChatState)
    graph.add_node("model", model)
    graph.add_node("tools", ToolCallNode())
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", tools_condition, {"tools": "tools", END: END})
    graph.add_edge("tools", "model")
    return graph.compile()


def test_a_tool_calling_graph_gets_held_results_retries_and_its_refund_runs_once() -> None:
    done: list[int] = []

    def get_order(order_id: str) -> dict[str, Any]:
        return {"order_id": order_id, "total": 52}

    def refund(amount: int) -> str:
        done.append(amount)
        return "rf-1"

    engine = InMemoryEngine()
    engine.queue_fact_sheet("r", FactSheet("c", sufficient=True, rule_book_id="r", rendered="F1"))
    engine.queue_case_result("r", CaseResult("c", Outcome.RETRY, Outcome.RETRY, reason="$50"))
    engine.queue_case_result("r", CaseResult("c", Outcome.SEND, Outcome.SEND))
    wf = Workflow("w", engine=engine, rule_book="r", tools=[lookup(get_order), action(refund)])
    out = wf.run(agent_from_runnable(tool_calling_graph(), messages_key="messages"), "refund")

    assert out.outcome is Outcome.SEND and out.reply == "Refund of $52 requested."
    assert done == [52]  # the first attempt's $50 refund was held and never ran
    first, second = out.record["attempts"]
    assert [a["args"] for a in first["actions"]] == [{"amount": 50}]
    assert first["lookups"][0]["tool"] == "get_order"
    calls = [args for name, args in engine.case_calls if name == "check_case"]
    assert calls[1]["reply_text"] == "Refund of $52 requested."
