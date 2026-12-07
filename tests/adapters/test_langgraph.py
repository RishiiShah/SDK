"""LangGraph adapter with real graphs: a graph as the agent, and the checked case as a node."""

from typing import Any, TypedDict

import pytest

pytest.importorskip("langgraph")

from langgraph.graph import END, START, StateGraph  # noqa: E402

from gatework import Workflow, action  # noqa: E402
from gatework.adapters.langgraph import GateNode, agent_from_runnable  # noqa: E402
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
