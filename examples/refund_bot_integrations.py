"""The refund bot behind two integrations, both feeding one escalation queue.

    python examples/refund_bot_integrations.py        # runs both for US and EU

* ``run_plain``: a plain Python function is the agent (``agent_from_function``).
* ``build_graph``: the whole gated workflow is a node in a LangGraph graph; a conditional edge
  sends escalated runs to a human step.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, TypedDict

import refund_bot
from gatework import RunResult, Workflow
from gatework.adapters.functions import agent_from_function
from gatework.queue import EscalationQueue


def make_workflow(queue: EscalationQueue) -> Workflow:
    wf = Workflow("refund-bot", engine=refund_bot.make_engine(), escalation_queue=queue)
    wf.step("lookup", sufficiency=refund_bot.RUBRIC_REF)
    wf.step(
        "answer",
        output=refund_bot.RefundAnswer,
        rules=[refund_bot.order_exists, refund_bot.within_policy],
        max_retries=1,
    )
    return wf


def run_plain(region: str, queue: EscalationQueue, *, wrong_first: bool = False) -> RunResult:
    """Plain function as the agent. A real one would call a model; this one is scripted."""

    def answer(task: str, context: dict[str, Any], feedback: str | None) -> dict[str, Any]:
        order_id = "0000" if wrong_first and feedback is None else context["order_id"]
        return {"order_id": order_id, "refund_amount": 50.0, "policy_id": "p-us"}

    return make_workflow(queue).run(
        agent=agent_from_function(answer),
        task="Customer asks for a refund on order 8812",
        context={"order_id": "8812", "region": region},
    )


class State(TypedDict, total=False):
    task: str
    context: dict[str, Any]
    gate: dict[str, Any]
    route: str


def build_graph(queue: EscalationQueue) -> Any:
    """A LangGraph graph whose first node is the gated workflow."""
    from langgraph.graph import END, START, StateGraph

    from gatework.adapters.langgraph import GateNode

    def agent(task: str, context: dict[str, Any]) -> dict[str, Any]:
        return {"order_id": context["order_id"], "refund_amount": 50.0, "policy_id": "p-us"}

    def route(state: State) -> str:
        return "human" if state["gate"]["status"] == "escalated" else "done"

    graph = StateGraph(State)
    graph.add_node("refund", GateNode(make_workflow(queue), agent_from_function(agent)))
    graph.add_node("human", lambda state: {"route": "human"})
    graph.add_node("done", lambda state: {"route": "done"})
    graph.add_edge(START, "refund")
    graph.add_conditional_edges("refund", route, {"human": "human", "done": "done"})
    graph.add_edge("human", END)
    graph.add_edge("done", END)
    return graph.compile()


if __name__ == "__main__":
    queue = EscalationQueue(Path("runs/escalations.jsonl"))
    for region in ("US", "EU"):
        plain = run_plain(region, queue)
        print(f"plain     {region}: {plain.status}")
        graph = build_graph(queue).invoke(
            {"task": "refund order 8812", "context": {"order_id": "8812", "region": region}}
        )
        print(f"langgraph {region}: {graph['gate']['status']} -> {graph['route']}")
    print(f"{len(queue.items())} item(s) in the escalation queue")
