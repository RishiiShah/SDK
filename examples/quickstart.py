"""Quickstart: the refund bot for a US and an EU customer.

    python examples/quickstart.py                                  # scripted engine
    GATEWORK_ENGINE=grpc://127.0.0.1:7400 python examples/quickstart.py   # running engine

Without ``GATEWORK_ENGINE`` the in-memory engine is scripted with what a real engine would decide.
With it, the engine must serve the ``refund`` rule book and decides every outcome; the orders
(ORD-10236 US, ORD-10371 EU) are in the demo data the adapters-rubrics compose stack loads.
"""

from __future__ import annotations

import os

import refund_bot
from gatework import Outcome, RunResult
from gatework.evidence import Engine


def main(url: str | None = None) -> list[RunResult]:
    url = url or os.environ.get("GATEWORK_ENGINE")
    engine = Engine(url=url, tenant="demo") if url else None
    results = []
    try:
        for region in ("US", "EU"):
            # Seeded orders belong to 2026; keep this example reproducible as time passes.
            result = refund_bot.run_case(region, engine=engine, as_of_unix_ms=1789041600000)
            results.append(result)
            print(f"{region}: outcome={result.outcome.value} reason={result.reason!r}")
            print(f"  would_outcome={result.would_outcome.value}")
            print(f"  reply={result.reply!r}")
            print(f"  actions run={[r.action.tool for r in result.released]}")
    finally:
        if engine is not None:
            engine.close()
    return results


if __name__ == "__main__":
    expected = [
        Outcome.SEND,
        Outcome.BLOCK if os.environ.get("GATEWORK_ENGINE") else Outcome.PERSON,
    ]
    if [result.would_outcome for result in main()] != expected:
        raise SystemExit("quickstart failed: unexpected US/EU decisions")
