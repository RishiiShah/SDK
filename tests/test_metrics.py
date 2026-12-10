"""Step 5 metrics rollup from trace + queue fixtures."""

from __future__ import annotations

import json
from pathlib import Path

from gatework.metrics import roll_up
from gatework.queue import EscalationItem, EscalationQueue


def _write_trace(path: Path) -> None:
    rows = [
        {
            "case": "c1",
            "outcome": "send",
            "would_outcome": "block",
            "timings": {"added_ms": 10.0},
            "attempts": [
                {
                    "actions": [
                        {
                            "tool": "issue_refund",
                            "args": {"order_id": "O1", "amount_cents": 500},
                        }
                    ],
                    "result": {"unchecked_share": 0.25},
                }
            ],
        },
        {
            "case": "c2",
            "outcome": "send",
            "would_outcome": "send",
            "timings": {"added_ms": 20.0},
            "attempts": [{"actions": [], "result": {"unchecked_share": 0.75}}],
        },
        {
            "case": "c3",
            "outcome": "person",
            "would_outcome": "person",
            "timings": {"added_ms": 30.0},
            "attempts": [{"actions": [], "result": {"unchecked_share": 0.5}}],
        },
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_roll_up_joins_approver_and_queue_false_alarms(tmp_path: Path) -> None:
    trace = tmp_path / "cases.jsonl"
    queue_path = tmp_path / "escalations.jsonl"
    _write_trace(trace)
    queue = EscalationQueue(queue_path)
    queue.append(
        EscalationItem(
            case="c1",
            workflow="refund",
            outcome="watch",
            reason="cap",
            would_outcome="block",
        )
    )
    queue.resolve("c1", "overrule", by="ana", note="ok refund")

    report = roll_up(trace, queue_path, review_sample=0.5, seed=1)
    assert report["cases"] == 3
    assert report["unchecked_share_mean"] == 0.5
    assert report["added_ms_p50"] == 20.0
    assert report["would_block_actions"] == 1
    assert report["would_block_minor"] == {"UNKNOWN": 500}
    assert report["false_alarm_rate"] == 1.0
    assert report["approvers"]["c1"]["by"] == "ana"
    assert report["approvers"]["c1"]["false_alarm"] is True
    assert report["review_sample"]["eligible_sends"] == 2
    assert len(report["review_sample"]["selected"]) == 1


def test_roll_up_without_queue(tmp_path: Path) -> None:
    trace = tmp_path / "cases.jsonl"
    _write_trace(trace)
    report = roll_up(trace)
    assert report["false_alarm_rate"] is None
    assert report["approvers"] == {}


def test_miss_rate_counts_sampled_reviews_of_sent_cases_only(tmp_path: Path) -> None:
    trace = tmp_path / "cases.jsonl"
    queue_path = tmp_path / "escalations.jsonl"
    _write_trace(trace)
    queue = EscalationQueue(queue_path)

    assert roll_up(trace, queue_path)["miss_rate"] is None, "no reviews yet"

    queue.review("c1", "correct", by="ana")
    queue.review("c2", "correct", by="ana")
    queue.review("c2", "miss", by="ben", note="wrong refund amount")  # latest line wins
    queue.review("c3", "miss", by="ana")  # went to a person, so not a sent case
    queue.review("c1", "miss", by="cy", found="complaint")  # replaces c1's sample review

    report = roll_up(trace, queue_path)
    assert report["reviews"] == {
        "sample_reviewed": 1,
        "sample_misses": 1,
        "complaint_misses": 1,
        "missed_cases": ["c1", "c2"],
    }
    assert report["miss_rate"] == 1.0


def test_reviews_need_a_person_and_a_known_verdict(tmp_path: Path) -> None:
    import pytest

    queue = EscalationQueue(tmp_path / "q.jsonl")
    with pytest.raises(ValueError):
        queue.review("c1", "wrong", by="ana")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        queue.review("c1", "miss", by=" ")
    with pytest.raises(ValueError):
        queue.review("c1", "miss", by="ana", found="rumour")  # type: ignore[arg-type]
    assert queue.reviews() == []
