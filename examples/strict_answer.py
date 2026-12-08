"""Strict mode: the agent ties each fact in its reply to a fact number on the sheet.

    python examples/strict_answer.py

The agent returns a ``Reply`` with claims; the engine checks each claim against the fact it names
(here the engine is scripted, so the decision is fixed).
"""

from __future__ import annotations

from gatework import AgentRequest, Reply, RunResult, Workflow, claim
from gatework.case import CaseResult, Fact, FactSheet, Outcome
from gatework.engines.memory import InMemoryEngine

SHEET = FactSheet(
    "case-1",
    (Fact("F1", "order.total", "amount the customer paid", "money", "USD", "5299"),),
    sufficient=True,
    rule_book_id="order-status",
    rendered="F1 order.total = 52.99 USD",
)


def agent(request: AgentRequest) -> Reply:
    return Reply(
        "Your order total was $52.99.",
        claims=(claim(request.sheet, "F1"),),
    )


def main() -> RunResult:
    engine = InMemoryEngine()
    engine.queue_fact_sheet("order-status", SHEET)
    engine.queue_case_result("order-status", CaseResult("case-1", Outcome.SEND, Outcome.SEND))
    result = Workflow("order-status", engine=engine, rule_book="order-status").run(
        agent, "What did I pay for order ORD-10236?", context={"order_id": "ORD-10236"}
    )
    print(f"outcome={result.outcome.value} reply={result.reply!r}")
    print(f"claims sent: {result.record['attempts'][0]['claims']}")
    return result


if __name__ == "__main__":
    main()
