"""Allow ``python -m gatework.metrics`` via ``python -m gatework`` routing if needed."""

from __future__ import annotations

import sys


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "metrics":
        from gatework.metrics import main as metrics_main

        return metrics_main(sys.argv[2:])
    print(
        "usage: python -m gatework metrics --trace cases.jsonl [--queue escalations.jsonl]",
        file=sys.stderr,
    )
    print("   or: python -m gatework.metrics --trace cases.jsonl", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
