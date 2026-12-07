"""Quickstart: run the refund bot against a running engine.

    python examples/quickstart.py

The engine URL defaults to grpc://127.0.0.1:7400 (override with GATEWORK_ENGINE). The engine must
serve the ``refund`` rule book; the real engine decides every outcome.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import refund_bot
from gatework.evidence import Engine


def main() -> int:
    engine = Engine(url=os.environ.get("GATEWORK_ENGINE", "grpc://127.0.0.1:7400"), tenant="demo")
    for region in ("US", "EU"):
        result = refund_bot.run_case(region, engine=engine)
        print(f"{region}: outcome={result.outcome.value} reason={result.reason!r}")
        for attempt in result.record["attempts"]:
            print(
                f"  attempt {attempt['attempt']}: {attempt.get('result') or attempt.get('error')}"
            )
    engine.close()
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    raise SystemExit(main())
