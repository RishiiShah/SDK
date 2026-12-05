"""LangGraph adapter (Requirement 8.1): use LangGraph graphs as agents, and the gate as a node."""

from typing import Any, TypedDict

import pytest
from pydantic import BaseModel

pytest.importorskip("langgraph")

from langgraph.graph import END, START, StateGraph  # noqa: E402

from gatework import AgentRequest, Block, Workflow, rule  # noqa: E402
from gatework.adapters.langgraph import GateNode, agent_from_runnable  # noqa: E402
from gatework.engines.memory import InMemoryEngine, Requirement  # noqa: E402


class Answer(BaseModel):
    order_id: str
    amount: float


class AgentState(TypedDict, total=False):
    task: str
    feedback: str | None
    context: dict[str, Any]
    attempt: int
    output: dict[str, Any]


def engine() -> InMemoryEngine:
    e = InMemoryEngine()
    e.add_source("postgres.orders", [{"id": "8812", "limit": 100}])
    e.add_rubric("r@v1", requires=[Requirement("postgres.orders", {"id": "{order_id}"})])
    return e


@rule
def exists(out: Answer, ev: Any = None) -> Block | None:
    return (
        None if ev.exists("postgres.orders", id=out.order_id) else Block(f"no order {out.order_id}")
    )


def workflow() -> Workflow:
    wf = Workflow("refunds", engine=engine())
    wf.step("lookup", sufficiency="r@v1")
    wf.step("answer", output=Answer, rules=[exists], max_retries=1)
    return wf


def answering_graph(order_ids: list[str], seen: list[AgentState]) -> Any:
    """A tiny LangGraph 'agent' that answers with the next order id each time it is invoked."""
    ids = iter(order_ids)

    def respond(state: AgentState) -> AgentState:
        seen.append(state)
        return {"output": {"order_id": next(ids), "amount": 10.0}}

    graph = StateGraph(AgentState)
    graph.add_node("respond", respond)
    graph.add_edge(START, "respond")
    graph.add_edge("respond", END)
    return graph.compile()


def test_a_compiled_graph_works_as_an_agent_including_retry_feedback() -> None:
    seen: list[AgentState] = []
    agent = agent_from_runnable(answering_graph(["0000", "8812"], seen))
    result = workflow().run(agent=agent, task="refund 8812", context={"order_id": "8812"})

    assert result.status == "completed"
    assert [s.get("feedback") for s in seen] == [None, "no order 0000"]
    assert [s["attempt"] for s in seen] == [0, 1]
    assert seen[0]["task"] == "refund 8812"
    assert seen[0]["context"] == {"order_id": "8812"}


def test_state_keys_are_configurable() -> None:
    class Custom(TypedDict, total=False):
        question: str
        answer: dict[str, Any]

    def respond(state: Custom) -> Custom:
        assert state["question"] == "q"
        return {"answer": {"order_id": "8812", "amount": 1.0}}

    graph = StateGraph(Custom)
    graph.add_node("respond", respond)
    graph.add_edge(START, "respond")
    graph.add_edge("respond", END)

    agent = agent_from_runnable(graph.compile(), task_key="question", output_key="answer")
    wf = Workflow("w", engine=engine())
    wf.step("answer", output=Answer)
    assert wf.run(agent=agent, task="q").status == "completed"


def test_a_missing_output_key_is_a_clear_error() -> None:
    graph = StateGraph(AgentState)
    graph.add_node("noop", lambda state: {})
    graph.add_edge(START, "noop")
    graph.add_edge("noop", END)
    agent = agent_from_runnable(graph.compile())
    with pytest.raises(KeyError, match="output"):
        agent(AgentRequest("answer", "t", {}, 0, None, None))


def test_the_gate_runs_as_a_node_inside_a_larger_graph() -> None:
    class Outer(TypedDict, total=False):
        task: str
        context: dict[str, Any]
        gate: dict[str, Any]

    node = GateNode(workflow(), agent_from_runnable(answering_graph(["8812"], [])))
    graph = StateGraph(Outer)
    graph.add_node("refund", node)
    graph.add_edge(START, "refund")
    graph.add_edge("refund", END)

    final = graph.compile().invoke({"task": "refund 8812", "context": {"order_id": "8812"}})
    gate = final["gate"]
    assert gate["status"] == "completed"
    assert gate["outputs"]["answer"] == {"order_id": "8812", "amount": 10.0}
    assert gate["run_id"].startswith("r_")
    assert gate["reason"] is None


def test_an_escalated_run_is_reported_in_state_so_the_graph_can_branch() -> None:
    class Outer(TypedDict, total=False):
        task: str
        context: dict[str, Any]
        gate: dict[str, Any]
        route: str

    def route(state: Outer) -> str:
        return "human" if state["gate"]["status"] == "escalated" else "done"

    node = GateNode(workflow(), agent_from_runnable(answering_graph(["8812"], [])))
    graph = StateGraph(Outer)
    graph.add_node("refund", node)
    graph.add_node("human", lambda s: {"route": "human"})
    graph.add_node("done", lambda s: {"route": "done"})
    graph.add_edge(START, "refund")
    graph.add_conditional_edges("refund", route, {"human": "human", "done": "done"})
    graph.add_edge("human", END)
    graph.add_edge("done", END)

    # Region/order 0000 has no evidence, so the sufficiency check escalates before the model runs.
    final = graph.compile().invoke({"task": "t", "context": {"order_id": "0000"}})
    assert final["route"] == "human"
    assert final["gate"]["status"] == "escalated"
    assert "postgres.orders" in final["gate"]["reason"]


def test_the_gate_node_requires_a_task_in_state() -> None:
    node = GateNode(workflow(), lambda req: {})
    with pytest.raises(KeyError, match="task"):
        node({"context": {}})


def test_custom_state_keys_for_the_gate_node() -> None:
    node = GateNode(
        workflow(),
        agent_from_runnable(answering_graph(["8812"], [])),
        task_key="q",
        context_key="ctx",
        result_key="out",
    )
    update = node({"q": "t", "ctx": {"order_id": "8812"}})
    assert set(update) == {"out"}
    assert update["out"]["status"] == "completed"


def test_real_graph_receives_verdict_evidence_when_declared_in_state() -> None:
    class VerdictState(TypedDict, total=False):
        task: str
        context: dict[str, Any]
        step: str
        verdict: Any
        output: dict[str, Any]

    class EvidenceAnswer(BaseModel):
        source: str
        order_id: str
        limit: float

    def respond(state: VerdictState) -> VerdictState:
        ev = state["verdict"].evidence[0]
        return {
            "output": {
                "source": ev.source,
                "order_id": ev.value["id"],
                "limit": ev.value["limit"],
            }
        }

    graph = StateGraph(VerdictState)
    graph.add_node("respond", respond)
    graph.add_edge(START, "respond")
    graph.add_edge("respond", END)

    wf = Workflow("refunds", engine=engine())
    wf.step("answer", sufficiency="r@v1", output=EvidenceAnswer)
    result = wf.run(
        agent=agent_from_runnable(graph.compile()),
        task="refund 8812",
        context={"order_id": "8812"},
    )

    assert result.status == "completed"
    assert result.outputs["answer"] == EvidenceAnswer(
        source="postgres.orders", order_id="8812", limit=100
    )


def test_real_graph_without_step_or_verdict_in_state_still_runs() -> None:
    seen: list[AgentState] = []
    wf = Workflow("refunds", engine=engine())
    wf.step("answer", sufficiency="r@v1", output=Answer, rules=[exists])

    result = wf.run(
        agent=agent_from_runnable(answering_graph(["8812"], seen)),
        task="refund 8812",
        context={"order_id": "8812"},
    )

    assert result.status == "completed"
    assert result.outputs["answer"] == Answer(order_id="8812", amount=10.0)
    assert "verdict" not in seen[0]
    assert "step" not in seen[0]
