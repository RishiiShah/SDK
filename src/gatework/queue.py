"""Local human escalation queue (Requirement 8.2, PRD R5).

A JSONL file: one line per escalated run, append-only. A review tool, a cron job or a person
with ``tail`` reads it. Nothing here resolves or removes items; resolution is the reviewer's
system of record.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from gatework.trace import dumps


@dataclass
class EscalationItem:
    run: str
    workflow: str
    step: str
    reason: str
    evidence: list[Any] = field(default_factory=list)
    at: str = ""  # ISO-8601 UTC; filled in by the queue when empty


class EscalationQueue:
    def __init__(self, path: str | Path, *, clock: Callable[[], float] = time.time) -> None:
        self._path = Path(path)
        self._clock = clock

    def append(self, item: EscalationItem) -> None:
        at = item.at or datetime.fromtimestamp(self._clock(), tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        record = {
            "run": item.run,
            "workflow": item.workflow,
            "step": item.step,
            "reason": item.reason,
            "evidence": item.evidence,
            "at": at,
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(dumps(record) + "\n")

    def items(self) -> list[EscalationItem]:
        if not self._path.exists():
            return []
        return [
            EscalationItem(**json.loads(line))
            for line in self._path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
