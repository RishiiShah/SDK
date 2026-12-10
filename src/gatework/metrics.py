"""Roll up Step 5 metrics from a case trace and optional escalation queue.

Approver lives on queue resolution lines (ADR 015 append-only). This module joins the latest
resolution per case; it does not rewrite the trace.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from gatework.queue import EscalationQueue

__all__ = ["roll_up"]


def _jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError(f"{path}:{number}: expected an object")
        rows.append(row)
    return rows


def _percentile(samples: list[float], p: float) -> float | None:
    if not samples:
        return None
    ordered = sorted(samples)
    return ordered[math.ceil(len(ordered) * p) - 1]


def _last_attempt(record: dict[str, Any]) -> dict[str, Any] | None:
    attempts = record.get("attempts")
    if not isinstance(attempts, list) or not attempts:
        return None
    last = attempts[-1]
    return last if isinstance(last, dict) else None


def _money_from_actions(actions: list[Any]) -> tuple[int, Counter[str]]:
    count = 0
    by_currency: Counter[str] = Counter()
    for action in actions:
        if not isinstance(action, dict):
            continue
        args = action.get("args")
        if not isinstance(args, dict):
            continue
        cents = args.get("amount_cents")
        if type(cents) is not int or cents < 0:
            continue
        count += 1
        by_currency["UNKNOWN"] += cents
    return count, by_currency


def roll_up(
    trace_path: Path,
    queue_path: Path | None = None,
    *,
    review_sample: float | None = None,
    seed: int = 0,
) -> dict[str, Any]:
    """Aggregate miss/false-alarm surfaces available from local files (no hosted UI)."""
    records = [r for r in _jsonl(trace_path) if "outcome" in r or "attempts" in r]
    if not records:
        raise ValueError("trace has no case records")

    unchecked: list[float] = []
    added: list[float] = []
    would_block_actions = 0
    would_block_minor: Counter[str] = Counter()
    outcomes: Counter[str] = Counter()
    would_outcomes: Counter[str] = Counter()

    for record in records:
        outcomes[str(record.get("outcome") or "")] += 1
        would = str(record.get("would_outcome") or "")
        would_outcomes[would] += 1
        timings: dict[str, Any] = {}
        raw_timings = record.get("timings")
        if isinstance(raw_timings, dict):
            timings = raw_timings
        added_ms = timings.get("added_ms")
        if isinstance(added_ms, (int, float)):
            added.append(float(added_ms))
        attempt = _last_attempt(record)
        if attempt:
            result: dict[str, Any] = {}
            raw_result = attempt.get("result")
            if isinstance(raw_result, dict):
                result = raw_result
            share = result.get("unchecked_share")
            if isinstance(share, (int, float)) and 0 <= float(share) <= 1:
                unchecked.append(float(share))
            actions: list[Any] = []
            raw_actions = attempt.get("actions")
            if isinstance(raw_actions, list):
                actions = raw_actions
            if would == "block":
                count, money = _money_from_actions(actions)
                would_block_actions += count
                would_block_minor.update(money)

    report: dict[str, Any] = {
        "cases": len(records),
        "outcomes": dict(outcomes),
        "would_outcomes": dict(would_outcomes),
        "unchecked_share_mean": (sum(unchecked) / len(unchecked)) if unchecked else None,
        "added_ms_p50": _percentile(added, 0.50),
        "added_ms_p95": _percentile(added, 0.95),
        "would_block_actions": would_block_actions,
        "would_block_minor": dict(would_block_minor),
        "false_alarm_rate": None,
        "miss_rate": None,
        "reviews": None,
        "queue": None,
        "approvers": {},
        "review_sample": None,
        "note": (
            "Approver is joined from the queue, not stored on the case line (ADR 015). "
            "Miss rate = sampled sent cases a person marked miss / sampled sent cases reviewed; "
            "complaint misses are counted apart, since complaints are not a random sample. "
            "--review-sample lists sent cases to review."
        ),
    }

    if queue_path is not None:
        queue = EscalationQueue(queue_path)
        counts = queue.counts()
        latest = {r.case: r for r in queue.resolutions()}
        report["queue"] = {
            "flags": counts.flags,
            "watch": counts.watch,
            "resolved": counts.resolved,
            "false_alarms": counts.false_alarms,
            "watch_false_alarms": counts.watch_false_alarms,
            "false_alarm_rate": counts.false_alarm_rate,
        }
        report["false_alarm_rate"] = counts.false_alarm_rate
        report["approvers"] = {
            case: {
                "by": res.by,
                "decision": res.decision,
                "note": res.note,
                "at": res.at,
                "false_alarm": res.false_alarm,
            }
            for case, res in latest.items()
        }

    if queue_path is not None:
        sent = {str(r.get("case")) for r in records if r.get("outcome") == "send"}
        latest_review = {r.case: r for r in EscalationQueue(queue_path).reviews() if r.case in sent}
        sampled = [r for r in latest_review.values() if r.found == "sample"]
        sample_misses = sum(r.miss for r in sampled)
        report["reviews"] = {
            "sample_reviewed": len(sampled),
            "sample_misses": sample_misses,
            "complaint_misses": sum(
                r.miss for r in latest_review.values() if r.found == "complaint"
            ),
            "missed_cases": sorted(c for c, r in latest_review.items() if r.miss),
        }
        report["miss_rate"] = sample_misses / len(sampled) if sampled else None

    if review_sample is not None:
        if not 0 < review_sample <= 1:
            raise ValueError("review_sample must be in (0, 1]")
        sends = [r for r in records if r.get("outcome") == "send"]
        rng = _seeded(seed)
        picks = sorted(sends, key=lambda r: rng(str(r.get("case"))))
        n = max(1, math.ceil(len(picks) * review_sample)) if picks else 0
        report["review_sample"] = {
            "fraction": review_sample,
            "seed": seed,
            "eligible_sends": len(sends),
            "selected": [r.get("case") for r in picks[:n]],
        }

    return report


def _seeded(seed: int) -> Any:
    # Stable order without importing random: FNV-1a over case id + seed.
    def key(case: str) -> int:
        h = 2166136261 ^ seed
        for ch in case:
            h ^= ord(ch)
            h = (h * 16777619) & 0xFFFFFFFF
        return h

    return key


def _markdown(report: dict[str, Any]) -> str:
    q = report.get("queue") or {}
    lines = [
        "# Case metrics",
        "",
        f"Cases: {report['cases']}.",
        f"Unchecked share (mean): {report['unchecked_share_mean']}",
        f"Added ms p50/p95: {report['added_ms_p50']} / {report['added_ms_p95']}",
        (
            f"Would-block actions: {report['would_block_actions']}; "
            f"minor units: {report['would_block_minor']}"
        ),
        f"False-alarm rate (queue): {report['false_alarm_rate']}",
        f"Miss rate (reviewed sample): {report['miss_rate']}",
    ]
    reviews = report.get("reviews")
    if reviews:
        lines.append(
            f"Reviews: sample {reviews['sample_reviewed']} reviewed, "
            f"{reviews['sample_misses']} missed; complaint misses {reviews['complaint_misses']}."
        )
    if q:
        lines.append(
            f"Queue flags={q['flags']} watch={q['watch']} resolved={q['resolved']} "
            f"false_alarms={q['false_alarms']}."
        )
    sample = report.get("review_sample")
    if sample:
        lines.append(
            f"Review sample: {len(sample['selected'])}/{sample['eligible_sends']} "
            f"sends (fraction {sample['fraction']}, seed {sample['seed']})."
        )
    lines.append(str(report["note"]))
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, required=True, help="cases.jsonl from Workflow/Trace")
    parser.add_argument(
        "--queue", type=Path, help="escalations.jsonl for false alarms and approver"
    )
    parser.add_argument(
        "--review-sample", type=float, help="fraction of send cases to list for review"
    )
    parser.add_argument("--seed", type=int, default=0, help="seed for review sample order")
    parser.add_argument("--json", action="store_true", help="print JSON instead of markdown")
    args = parser.parse_args(argv)
    try:
        report = roll_up(
            args.trace,
            args.queue,
            review_sample=args.review_sample,
            seed=args.seed,
        )
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"metrics failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
