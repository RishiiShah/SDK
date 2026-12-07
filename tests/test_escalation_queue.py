"""Person queue: blocked and person cases are queued; a person's approve or overrule is recorded."""

from pathlib import Path

import pytest

from gatework.queue import EscalationItem, EscalationQueue


def queue(tmp_path: Path) -> EscalationQueue:
    q = EscalationQueue(tmp_path / "q.jsonl", clock=lambda: 0.0)
    q.append(EscalationItem("c1", "refund-bot", "block", "breaks a rule", [{"rule_id": "no-eu"}]))
    q.append(EscalationItem("c2", "refund-bot", "person", "key facts missing"))
    return q


def test_items_round_trip_with_a_timestamp(tmp_path: Path) -> None:
    items = queue(tmp_path).items()
    assert [(i.case, i.outcome) for i in items] == [("c1", "block"), ("c2", "person")]
    assert items[0].items == [{"rule_id": "no-eu"}]
    assert items[0].at == "1970-01-01T00:00:00Z"


def test_overrule_is_recorded_as_a_false_alarm(tmp_path: Path) -> None:
    q = queue(tmp_path)
    q.resolve("c1", "overrule", by="ana", note="refund was within policy")
    q.resolve("c2", "approve", by="ben")
    first, second = q.resolutions()
    assert (first.case, first.by, first.false_alarm) == ("c1", "ana", True)
    assert first.note == "refund was within policy"
    assert (second.decision, second.false_alarm) == ("approve", False)
    assert len(q.items()) == 2  # resolutions never remove items


def test_resolution_input_is_checked(tmp_path: Path) -> None:
    q = queue(tmp_path)
    with pytest.raises(ValueError, match="decision"):
        q.resolve("c1", "maybe", by="ana")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="by="):
        q.resolve("c1", "approve", by=" ")
    with pytest.raises(KeyError, match="c9"):
        q.resolve("c9", "approve", by="ana")
    assert q.resolutions() == []


def test_counts_are_per_case_and_use_the_latest_resolution(tmp_path: Path) -> None:
    q = queue(tmp_path)
    q.append(EscalationItem("c3", "refund-bot", "watch", "would retry", would_outcome="retry"))
    q.append(EscalationItem("c4", "refund-bot", "watch", "would block", would_outcome="block"))
    q.resolve("c1", "overrule", by="ana")
    q.resolve("c1", "approve", by="ben")  # the later decision wins
    q.resolve("c3", "overrule", by="ana")
    q.resolve("c4", "approve", by="ana")

    counts = q.counts()
    assert (counts.flags, counts.watch, counts.resolved) == (4, 2, 3)
    assert (counts.false_alarms, counts.watch_false_alarms) == (1, 1)
    assert counts.false_alarm_rate == 1 / 3


def test_no_resolutions_means_no_false_alarm_rate(tmp_path: Path) -> None:
    assert queue(tmp_path).counts().false_alarm_rate is None


def test_an_empty_queue_has_no_items(tmp_path: Path) -> None:
    q = EscalationQueue(tmp_path / "none.jsonl")
    assert q.items() == [] and q.resolutions() == []
