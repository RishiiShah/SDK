"""The refund bot behind two integrations, both feeding one person queue.

    python examples/refund_bot_integrations.py        # runs both for US and EU

* ``run_plain``: a plain Python function is the agent (``agent_from_function``).
* ``build_graph``: the checked case is a node in a LangGraph graph; a conditional edge sends
  blocked and person cases to a human step.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, TypedDict

import refund_bot
from gatework import RunResult, ToolBox
from gatework.adapters.functions import agent_from_function
from gatework.queue import EscalationQueue


def answer(context: dict[str, Any], tools: ToolBox) -> str:
    """A real agent would call a model; this one is scripted."""
    order = tools.call("get_order", order_id=context["order_id"])
    tools.call("issue_refund", order_id=order["order_id"], amount_cents=order["total_cents"])
    return f"Your refund of $52.99 for order {order['order_id']} is on its way."


def run_plain(region: str, queue: EscalationQueue) -> RunResult:
    wf = refund_bot.make_workflow(refund_bot.make_engine(region), queue=queue)
    return wf.run(
        agent_from_function(answer),
        "Customer asks for a refund on order ORD-10236",
        context={"order_id": "ORD-10236", "region": region},
    )


class State(TypedDict, total=False):
    task: str
    context: dict[str, Any]
    gate: dict[str, Any]
    route: str


def build_graph(region: str, queue: EscalationQueue) -> Any:
    """A LangGraph graph whose first node is the checked case."""
    from langgraph.graph import END, START, StateGraph

    from gatework.adapters.langgraph import GateNode

    wf = refund_bot.make_workflow(refund_bot.make_engine(region), queue=queue)

    def route(state: State) -> str:
        return "done" if state["gate"]["outcome"] == "send" else "human"

    graph = StateGraph(State)
    graph.add_node("refund", GateNode(wf, agent_from_function(answer)))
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
        print(f"plain     {region}: {plain.outcome.value}")
        graph = build_graph(region, queue).invoke(
            {
                "task": "refund order ORD-10236",
                "context": {"order_id": "ORD-10236", "region": region},
            }
        )
        print(f"langgraph {region}: {graph['gate']['outcome']} -> {graph['route']}")
    print(f"{len(queue.items())} item(s) in the person queue")
