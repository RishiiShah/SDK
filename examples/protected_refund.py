"""Protected refund: the agent proposes, the application commits.

The agent never writes. After the protected step's strict post-check passes, the workflow hands
a ``Release`` to ``RefundWriter.commit``. The writer is application code, not part of the SDK:

* it applies only the verified arguments (order from the original request scope, amount from the
  validated output), never text re-parsed from the model;
* it re-checks the limit inside the same SQLite transaction as the write, so a limit that changed
  after verification makes the write fail instead of going through;
* it is keyed by the release's ``operation_id``, so a repeated or retried run cannot pay twice.

The SDK cannot sandbox arbitrary callbacks and does not coordinate transactions across stores;
the conditional write must live in the store that owns the fact.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from gatework import AgentRequest, Release, RunResult, Workflow
from gatework.engines.memory import InMemoryEngine, OutputRule, Requirement

RUBRIC = "refund-limit@v1"


class RefundProposal(BaseModel):
    order_id: str
    amount: float


class PreconditionFailed(Exception):
    """The store refused the write: the verified facts no longer hold, or the id was reused."""


SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, refund_limit REAL NOT NULL);
CREATE TABLE IF NOT EXISTS refunds (
    operation_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    amount REAL NOT NULL
);
"""


class RefundWriter:
    """Trusted writer. ``before_write`` is a test hook that runs inside the transaction."""

    def __init__(
        self, db: sqlite3.Connection, *, before_write: Callable[[], None] | None = None
    ) -> None:
        self.db = db
        self.calls: list[Release] = []
        self._before_write = before_write

    def commit(self, release: Release) -> dict[str, Any]:
        self.calls.append(release)
        proposal = release.value
        assert isinstance(proposal, RefundProposal)
        order_id = str(release.scope["order_id"])
        if proposal.order_id != order_id:
            raise PreconditionFailed(
                f"proposal names order {proposal.order_id}, request was for {order_id}"
            )
        self.db.execute("BEGIN IMMEDIATE")
        try:
            done = self.db.execute(
                "SELECT order_id, amount FROM refunds WHERE operation_id = ?",
                (release.operation_id,),
            ).fetchone()
            if done is not None:
                if tuple(done) != (order_id, proposal.amount):
                    raise PreconditionFailed(
                        f"operation {release.operation_id} was already used for other arguments"
                    )
                self.db.execute("COMMIT")
                return {"operation_id": release.operation_id, "replayed": True}
            if self._before_write is not None:
                self._before_write()
            written = self.db.execute(
                "INSERT INTO refunds (operation_id, order_id, amount) "
                "SELECT ?, id, ? FROM orders WHERE id = ? AND ? <= refund_limit",
                (release.operation_id, proposal.amount, order_id, proposal.amount),
            ).rowcount
            if written != 1:
                raise PreconditionFailed(
                    f"refund of {proposal.amount} for order {order_id} no longer within its limit"
                )
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        return {"operation_id": release.operation_id, "replayed": False}


def open_store(orders: dict[str, float]) -> sqlite3.Connection:
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO orders (id, refund_limit) VALUES (?, ?)", orders.items())
    return db


def engine_for(db: sqlite3.Connection) -> InMemoryEngine:
    """The engine's view of the orders table (in production: the database adapter)."""
    engine = InMemoryEngine()
    rows = db.execute("SELECT id, refund_limit FROM orders").fetchall()
    engine.add_source("db.orders", [{"id": i, "limit": limit} for i, limit in rows])
    engine.add_rubric(
        RUBRIC,
        requires=[Requirement("db.orders", {"id": "{order_id}"})],
        outputs=[
            OutputRule("output.order_id == evidence['db.orders'].id", "block", "wrong order"),
            OutputRule("output.amount <= evidence['db.orders'].limit", "block", "over the limit"),
        ],
    )
    return engine


def build(engine: InMemoryEngine, writer: RefundWriter, *, max_retries: int = 0) -> Workflow:
    wf = Workflow("refunds", engine=engine)
    wf.step(
        "refund",
        output=RefundProposal,
        sufficiency=RUBRIC,
        output_rubric=RUBRIC,
        max_retries=max_retries,
        protected=True,
        commit=writer.commit,
    )
    return wf


def run(
    wf: Workflow, agent: Callable[[AgentRequest], Any], order_id: str, run_id: str | None = None
) -> RunResult:
    return wf.run(agent, "refund the order", context={"order_id": order_id}, run_id=run_id)


if __name__ == "__main__":
    store = open_store({"A": 10.0})
    writer = RefundWriter(store)
    result = run(build(engine_for(store), writer), lambda r: {"order_id": "A", "amount": 7}, "A")
    print(result.status, store.execute("SELECT * FROM refunds").fetchall())
