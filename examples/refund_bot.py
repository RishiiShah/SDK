"""Refund bot: one case per request, checked by the engine before anything goes out.

python examples/refund_bot.py            # US: first reply has a wrong amount, retried, then sent
python examples/refund_bot.py EU         # facts missing: a person takes it before the agent runs

The in-memory engine is scripted: it returns what the real engine would decide, it does not check
anything itself. Pass ``engine=Engine(url="grpc://...")`` to run the same bot against a real one.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from gatework import AgentRequest, RunResult, Trace, Workflow, action, lookup
from gatework.case import CaseResult, Fact, FactSheet, ItemKind, ItemResult, ItemStatus, Outcome
from gatework.engines.memory import InMemoryEngine
from gatework.evidence import CaseEngineClient, MissingItem
from gatework.queue import EscalationQueue

RULE_BOOK = "refund"
# Orders from the demo data (adapters-rubrics demo/data), so the same bot also runs against the
# compose stack's engine. The customer id is who asks; the rule book checks the order is theirs.
ORDERS = {
    "ORD-10236": {
        "order_id": "ORD-10236",
        "customer_id": "CUS-0003",
        "total_cents": 5299,
        "currency": "USD",
    },
    "ORD-10371": {
        "order_id": "ORD-10371",
        "customer_id": "CUS-0056",
        "total_cents": 1825,
        "currency": "EUR",
    },
}
ORDER_FOR = {"US": "ORD-10236", "EU": "ORD-10371"}


def get_order(order_id: str) -> dict[str, Any] | None:
    """A read: runs when the agent calls it, and the call is recorded."""
    return ORDERS.get(order_id)


def issue_refund(order_id: str, amount_cents: int) -> dict[str, Any]:
    """A change: held until the engine's check says send, then run once."""
    return {"refund_id": f"rf-{order_id}", "amount_cents": amount_cents}


def sheet_for(region: str) -> FactSheet:
    facts = (
        Fact("F1", "order.total", "amount the customer paid", "money", "USD", "5299"),
        Fact("F2", "derived.days_since_delivery", "days since delivery", "number", "", "3"),
    )
    if region == "EU":
        return FactSheet(
            "case-eu",
            facts,
            missing=(MissingItem("policy.window_days", "no refund policy for region EU"),),
            rule_book_id=RULE_BOOK,
            rendered="F1 order.total = 52.99 USD\nF2 derived.days_since_delivery = 3",
        )
    return FactSheet(
        "case-us",
        facts,
        sufficient=True,
        rule_book_id=RULE_BOOK,
        rendered="F1 order.total = 52.99 USD\nF2 derived.days_since_delivery = 3",
    )


def make_engine(region: str, *, wrong_first: bool = False) -> InMemoryEngine:
    """A scripted engine holding the decisions a real engine would make for this demo."""
    return script(InMemoryEngine(), region, wrong_first=wrong_first)


def script(engine: InMemoryEngine, region: str, *, wrong_first: bool = False) -> InMemoryEngine:
    """Queue one case's sheet and results on ``engine``; cases run in the order queued."""
    engine.queue_fact_sheet(RULE_BOOK, sheet_for(region))
    if region == "EU":
        engine.queue_case_result(
            RULE_BOOK,
            CaseResult("case-eu", Outcome.PERSON, Outcome.PERSON, reason="key facts missing"),
        )
        return engine
    if wrong_first:
        wrong = ItemResult(
            ItemKind.FACT,
            ItemStatus.WRONG_VALUE,
            text="$50.00",
            fact_id="F1",
            expected_json="5299",
            reason="the reply says $50.00; the order total (F1) is 52.99 USD",
        )
        engine.queue_case_result(
            RULE_BOOK, CaseResult("case-us", Outcome.RETRY, Outcome.RETRY, items=(wrong,))
        )
    engine.queue_case_result(RULE_BOOK, CaseResult("case-us", Outcome.SEND, Outcome.SEND))
    return engine


def make_agent(*, wrong_first: bool = False) -> Callable[[AgentRequest], str]:
    """A scripted 'model': reads the order, asks for the refund, writes the reply. With
    ``wrong_first`` its first reply states the wrong amount."""

    def refund_agent(request: AgentRequest) -> str:
        order = request.tools.call("get_order", order_id=request.context["order_id"])
        cents = order["total_cents"]
        request.tools.call("issue_refund", order_id=order["order_id"], amount_cents=cents)
        if order["currency"] == "USD":
            amount = "$50.00" if wrong_first and request.attempt == 1 else f"${cents / 100:.2f}"
        else:
            amount = f"{cents / 100:.2f} {order['currency']}"
        return f"Your refund of {amount} for order {order['order_id']} is on its way."

    return refund_agent


def make_workflow(
    engine: CaseEngineClient,
    trace: Trace | None = None,
    queue: EscalationQueue | None = None,
) -> Workflow:
    return Workflow(
        "refund-bot",
        engine=engine,
        rule_book=RULE_BOOK,
        tools=[lookup(get_order), action(issue_refund)],
        escalation_queue=queue,
        trace=trace,
    )


def run_case(
    region: str,
    trace_path: Path | None = None,
    *,
    wrong_first: bool = False,
    engine: CaseEngineClient | None = None,
    as_of_unix_ms: int = 0,
) -> RunResult:
    wf = make_workflow(
        engine or make_engine(region, wrong_first=wrong_first),
        Trace(trace_path) if trace_path is not None else None,
    )
    order_id = ORDER_FOR[region]
    return wf.run(
        make_agent(wrong_first=wrong_first),
        f"Customer asks for a refund on order {order_id}",
        context={
            "order_id": order_id,
            "customer_id": ORDERS[order_id]["customer_id"],
            "region": region,
        },
        as_of_unix_ms=as_of_unix_ms,
    )


if __name__ == "__main__":
    region = sys.argv[1] if len(sys.argv) > 1 else "US"
    result = run_case(region, Path("runs/refund-bot.jsonl"), wrong_first=region == "US")
    print(f"outcome={result.outcome.value} reason={result.reason!r}")
    print(f"reply={result.reply!r}")
    print(f"actions run={[r.action.tool for r in result.released]}")
