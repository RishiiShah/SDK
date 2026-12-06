"""UC-1 refund bot from the PRD, running on the in-memory engine.

python examples/refund_bot.py            # US customer: answered, retried once
python examples/refund_bot.py EU         # no EU policy: escalates to a person before the model acts
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from gatework import AgentRequest, Block, Escalate, RunResult, Workflow, rule
from gatework.engines.memory import InMemoryEngine, Requirement
from gatework.evidence import EngineClient

RUBRIC_REF = "refund-rubric@v3"


class RefundAnswer(BaseModel):
    order_id: str
    refund_amount: float
    policy_id: str


@rule
def order_exists(out: RefundAnswer, ev: Any = None) -> Block | None:
    if not ev.exists("postgres.orders", id=out.order_id):
        return Block(f"Order not found: {out.order_id}")
    return None


@rule
def within_policy(out: RefundAnswer, ev: Any = None) -> Escalate | None:
    order = ev.get("postgres.orders", id=out.order_id)
    policy = ev.get("mongo.policies", id=out.policy_id)
    if (
        out.refund_amount > policy["max_refund"]
        or order["days_since_delivery"] > policy["window_days"]
    ):
        return Escalate("Refund outside policy", evidence=[order, policy])
    return None


def make_engine() -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "8812", "days_since_delivery": 3}])
    engine.add_source(
        "mongo.policies",
        [{"id": "p-us", "region": "US", "max_refund": 100.0, "window_days": 30}],
    )
    engine.add_rubric(
        "refund-rubric@v3",
        requires=[
            Requirement("postgres.orders", {"id": "{order_id}"}),
            Requirement("mongo.policies", {"region": "{region}"}),
        ],
    )
    return engine


def make_workflow(engine: EngineClient, rubric_ref: str = RUBRIC_REF) -> Workflow:
    wf = Workflow("refund-bot", engine=engine)
    # The engine checks evidence before the model acts.
    wf.step("lookup", sufficiency=rubric_ref)
    wf.step("answer", output=RefundAnswer, rules=[order_exists, within_policy], max_retries=1)
    return wf


def run_case(
    region: str,
    trace_path: Path,
    *,
    first_answer_order_id: str = "8812",
    amount: float = 50.0,
    policy_id: str = "p-us",
    engine: EngineClient | None = None,
    rubric_ref: str = RUBRIC_REF,
) -> RunResult:
    """Run the bot with a scripted 'model' that first answers with ``first_answer_order_id``.

    Defaults to the in-memory engine; pass ``engine`` (e.g. ``Engine(url="grpc://...")``) and
    its ``rubric_ref`` to run the identical workflow against a real engine.
    """
    answers = iter(
        [
            {
                "order_id": first_answer_order_id,
                "refund_amount": amount,
                "policy_id": policy_id,
            },
            {"order_id": "8812", "refund_amount": amount, "policy_id": policy_id},
        ]
    )

    def my_agent(request: AgentRequest) -> Any:
        return next(answers)

    result = make_workflow(engine or make_engine(), rubric_ref).run(
        agent=my_agent,
        task="Customer asks for refund on order 8812",
        context={"order_id": "8812", "region": region},
    )
    result.trace.save(trace_path)
    return result


if __name__ == "__main__":
    region = sys.argv[1] if len(sys.argv) > 1 else "US"
    outcome = run_case(region, Path("runs/refund-bot.jsonl"))
    print(f"status={outcome.status} reason={outcome.reason}")
    for line in outcome.trace.records:
        print(line)
