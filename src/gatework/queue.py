"""Local person queue (PRD R5), the person's verdict on each flag, and reviews of passed cases.

A JSONL file, append-only. Each line has a ``kind``: ``escalation`` for a flagged case,
``resolution`` for what a person decided about it, ``review`` for a person's verdict on a case
that was sent (from the weekly random sample, or traced back from a complaint). Nothing is
edited or removed; the latest line for a case is the current one.

A flagged case is one the engine blocked or sent to a person, or, in watch mode, one that was
sent but that the engine would have stopped (outcome ``watch``). Queuing watch flags lets
people overrule them, so the false-alarm rate is known before blocking is switched on.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from gatework.trace import dumps

__all__ = [
    "Decision",
    "EscalationItem",
    "EscalationQueue",
    "FlagCounts",
    "Resolution",
    "Review",
    "Verdict",
]

#: ``approve``: the person agrees with the flag. ``overrule``: the flag was wrong (a false alarm).
Decision = Literal["approve", "overrule"]
#: A person's verdict on a sent case: ``correct``, or ``miss`` (wrong work was let through).
Verdict = Literal["correct", "miss"]
#: How the case came to be reviewed: the random ``sample`` of sent cases, or a ``complaint``.
Found = Literal["sample", "complaint"]


@dataclass
class EscalationItem:
    case: str
    workflow: str
    #: "block", "person", or "watch" (sent in watch mode; the engine would have stopped it).
    outcome: str
    reason: str
    #: The engine's item results that were not ok, for the person to read.
    items: list[Any] = field(default_factory=list)
    at: str = ""  # ISO-8601 UTC; filled in by the queue when empty
    #: What the engine would have decided outside watch mode ("retry", "block", "person").
    would_outcome: str = ""


@dataclass
class Resolution:
    case: str
    decision: Decision
    by: str
    note: str = ""
    at: str = ""

    @property
    def false_alarm(self) -> bool:
        """An overruled flag stopped correct work: the false-alarm signal."""
        return self.decision == "overrule"


@dataclass
class Review:
    case: str
    verdict: Verdict
    by: str
    found: Found = "sample"
    note: str = ""
    at: str = ""

    @property
    def miss(self) -> bool:
        """Wrong work that was sent: the miss signal."""
        return self.verdict == "miss"


@dataclass(frozen=True)
class FlagCounts:
    """Flag and false-alarm counts over a queue file, one per case (its latest lines)."""

    #: Flagged cases: blocked, sent to a person, or watch flags.
    flags: int
    #: Of those, watch flags: sent in watch mode, but the engine would have stopped them.
    watch: int
    #: Flagged cases a person has approved or overruled.
    resolved: int
    #: Resolved cases whose latest decision is overrule.
    false_alarms: int
    #: Of those, watch flags.
    watch_false_alarms: int

    @property
    def false_alarm_rate(self) -> float | None:
        """False alarms per resolved flag; None until a flag is resolved."""
        return self.false_alarms / self.resolved if self.resolved else None


class EscalationQueue:
    def __init__(self, path: str | Path, *, clock: Callable[[], float] = time.time) -> None:
        self._path = Path(path)
        self._clock = clock

    def append(self, item: EscalationItem) -> None:
        item.at = item.at or self._now()
        self._write({"kind": "escalation", **_fields(item)})

    def resolve(self, case: str, decision: Decision, *, by: str, note: str = "") -> Resolution:
        """Record a person's decision on a queued case."""
        if decision not in ("approve", "overrule"):
            raise ValueError(f"decision must be 'approve' or 'overrule', got {decision!r}")
        if not by.strip():
            raise ValueError("a resolution needs the person who made it (by=)")
        if not any(item.case == case for item in self.items()):
            raise KeyError(f"no queued case {case!r}")
        resolution = Resolution(case, decision, by, note, self._now())
        self._write({"kind": "resolution", **_fields(resolution)})
        return resolution

    def review(
        self,
        case: str,
        verdict: Verdict,
        *,
        by: str,
        found: Found = "sample",
        note: str = "",
    ) -> Review:
        """Record a person's verdict on a case that was sent."""
        if verdict not in ("correct", "miss"):
            raise ValueError(f"verdict must be 'correct' or 'miss', got {verdict!r}")
        if found not in ("sample", "complaint"):
            raise ValueError(f"found must be 'sample' or 'complaint', got {found!r}")
        if not by.strip():
            raise ValueError("a review needs the person who made it (by=)")
        if not case.strip():
            raise ValueError("a review needs the case it is about")
        review = Review(case, verdict, by, found, note, self._now())
        self._write({"kind": "review", **_fields(review)})
        return review

    def reviews(self) -> list[Review]:
        return [Review(**fields) for kind, fields in self._lines() if kind == "review"]

    def items(self) -> list[EscalationItem]:
        return [EscalationItem(**fields) for kind, fields in self._lines() if kind == "escalation"]

    def resolutions(self) -> list[Resolution]:
        return [Resolution(**fields) for kind, fields in self._lines() if kind == "resolution"]

    def counts(self) -> FlagCounts:
        """Count flags and false alarms in the queue file."""
        kinds = {item.case: item.outcome for item in self.items()}
        latest = {r.case: r for r in self.resolutions() if r.case in kinds}
        overruled = [case for case, r in latest.items() if r.false_alarm]
        return FlagCounts(
            flags=len(kinds),
            watch=sum(kind == "watch" for kind in kinds.values()),
            resolved=len(latest),
            false_alarms=len(overruled),
            watch_false_alarms=sum(kinds[case] == "watch" for case in overruled),
        )

    def _now(self) -> str:
        return datetime.fromtimestamp(self._clock(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _write(self, record: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(dumps(record) + "\n")

    def _lines(self) -> list[tuple[str, dict[str, Any]]]:
        if not self._path.exists():
            return []
        out = []
        for line in self._path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                out.append((record.pop("kind"), record))
        return out


def _fields(value: Any) -> dict[str, Any]:
    return {name: getattr(value, name) for name in value.__dataclass_fields__}
