"""Local person queue (PRD R5) and the person's verdict on each flag.

A JSONL file, append-only. Each line has a ``kind``: ``escalation`` for a case the engine
blocked or sent to a person, ``resolution`` for what a person decided about it. Nothing is
edited or removed; the latest resolution for a case is the current one.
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

__all__ = ["Decision", "EscalationItem", "EscalationQueue", "Resolution"]

#: ``approve``: the person agrees with the flag. ``overrule``: the flag was wrong (a false alarm).
Decision = Literal["approve", "overrule"]


@dataclass
class EscalationItem:
    case: str
    workflow: str
    #: "block" or "person".
    outcome: str
    reason: str
    #: The engine's item results that were not ok, for the person to read.
    items: list[Any] = field(default_factory=list)
    at: str = ""  # ISO-8601 UTC; filled in by the queue when empty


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

    def items(self) -> list[EscalationItem]:
        return [EscalationItem(**fields) for kind, fields in self._lines() if kind == "escalation"]

    def resolutions(self) -> list[Resolution]:
        return [Resolution(**fields) for kind, fields in self._lines() if kind == "resolution"]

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
