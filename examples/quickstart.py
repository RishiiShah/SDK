"""Quickstart: ask a running engine whether the evidence is sufficient, then run the refund bot.

    docker compose up -d --build --wait      # in adapters-rubrics (the engine and its databases)
    python examples/quickstart.py            # this file

The engine URL defaults to grpc://127.0.0.1:7400 (override with GATEWORK_ENGINE).
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import refund_bot

from gatework.evidence import Engine


def main() -> int:
    engine = Engine(url=os.environ.get("GATEWORK_ENGINE", "grpc://127.0.0.1:7400"), tenant="demo")

    # The first thing a user wants to see: a sufficiency verdict from real data.
    verdict = engine.check_sufficiency("refund-rubric", {"order_id": "8812", "region": "US"})
    print(f"first verdict: {verdict.status} by {verdict.rubric_ref} (blocking={verdict.blocking})")
    for item in verdict.evidence:
        print(f"  evidence {item.source} {item.key} quality={item.quality}")

    out = Path(tempfile.mkdtemp())
    us = refund_bot.run_case("US", out / "us.jsonl", engine=engine, rubric_ref="refund-rubric")
    eu = refund_bot.run_case("EU", out / "eu.jsonl", engine=engine, rubric_ref="refund-rubric")
    print(f"US refund: {us.status}")
    print(f"EU refund: {eu.status} ({eu.reason})")

    ok = verdict.status == "sufficient" and us.status == "completed" and eu.status == "escalated"
    print("quickstart OK" if ok else "quickstart FAILED: unexpected result")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    raise SystemExit(main())
