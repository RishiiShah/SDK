"""Context first, then a deterministic hallucination check.

The engine fetches the records the rubric names and hands them to the agent as a numbered bundle.
The agent writes its reply with placeholders such as {E1.total}; the SDK fills in the real values
and rejects any digit the agent typed itself.

python examples/cited_answer.py
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from gatework import Bundle, Workflow
from gatework.adapters.functions import agent_from_function
from gatework.engines.memory import InMemoryEngine, Requirement


class Reply(BaseModel):
    answer: str


def make_engine() -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "8812", "total": 42.5, "status": "shipped"}])
    engine.add_source("mongo.policies", [{"region": "US", "window_days": 30}])
    engine.add_rubric(
        "order-rubric@v1",
        requires=[
            Requirement("postgres.orders", {"id": "{order_id}"}),
            Requirement("mongo.policies", {"region": "{region}"}),
        ],
    )
    return engine


def main() -> None:
    wf = Workflow("support", engine=make_engine())
    wf.step("answer", output=Reply, sufficiency="order-rubric@v1", cite="answer", max_retries=1)

    attempts = iter(
        [
            # First draft types a number itself: rejected, and the reason goes back as feedback.
            {"answer": "Your order totals 40.00 and you have 30 days to return it."},
            {"answer": "Order {E1.id} is {E1.status}; returns close after {E2.window_days} days."},
        ]
    )

    def agent(bundle: Bundle, feedback: str | None) -> Any:
        print(bundle.render())  # what a real agent would put in its prompt
        if feedback:
            print(f"feedback: {feedback}")
        return next(attempts)

    result = wf.run(
        agent_from_function(agent),
        "Where is my order?",
        context={"order_id": "8812", "region": "US"},
    )
    print(f"status={result.status}")
    print(result.outputs["answer"])


if __name__ == "__main__":
    main()
