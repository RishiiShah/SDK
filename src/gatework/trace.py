"""Append-only JSONL trace: one record per case (Requirements 4.1, 4.2).

A case record holds the request, the fact sheet exactly as the engine sent it (seal included),
every check's inputs and result, the final outcome, the actions that ran and timings.
:mod:`gatework.replay` re-sends a record to an engine.

There is deliberately no API to edit or remove a record. Files are only ever opened in append
mode, so a trace on disk is a faithful, ordered history.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import warnings
from collections.abc import Sequence
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel


def _default(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=str)
    if isinstance(value, Decimal):
        return str(value)
    return str(value)


def dumps(record: Any) -> str:
    """Canonical JSON: sorted keys, compact separators, never raises on odd values."""
    return json.dumps(record, default=_default, sort_keys=True, separators=(",", ":"))


def input_hash(value: Any) -> str:
    """Stable SHA-256 of any JSON-able input. Key order does not matter."""
    return hashlib.sha256(dumps(value).encode()).hexdigest()


class TraceExporter(Protocol):
    """Secondary sink for trace records, for example OpenTelemetry."""

    def export(self, record: dict[str, Any]) -> None: ...


class Trace:
    def __init__(
        self, path: str | Path | None = None, *, exporters: Sequence[TraceExporter] = ()
    ) -> None:
        self._records: list[dict[str, Any]] = []
        self._path = Path(path) if path is not None else None
        self._saved: dict[Path, int] = {}
        self._exporters = tuple(exporters)
        #: Exceptions raised by exporters. A failing exporter never stops a run.
        self.export_errors: list[Exception] = []

    @property
    def records(self) -> tuple[dict[str, Any], ...]:
        return tuple(copy.deepcopy(r) for r in self._records)

    def append(self, record: dict[str, Any]) -> None:
        # Round-trip through JSON so the in-memory copy equals what is written to disk and
        # later mutation of the caller's dict cannot change history.
        frozen: dict[str, Any] = json.loads(dumps(record))
        self._records.append(frozen)
        if self._path is not None:
            self._write(self._path, [frozen])
            self._saved[self._path] = len(self._records)
        # Exporters run after the durable write, and their failures are contained: telemetry
        # is secondary to the audit record and must never break or lose it.
        for exporter in self._exporters:
            try:
                exporter.export(copy.deepcopy(frozen))
            except Exception as exc:
                self.export_errors.append(exc)
                warnings.warn(
                    f"trace exporter {type(exporter).__name__} failed: {exc}",
                    RuntimeWarning,
                    stacklevel=2,
                )

    def save(self, path: str | Path) -> None:
        """Append records not yet written to ``path``. Safe to call repeatedly."""
        target = Path(path)
        start = self._saved.get(target, 0)
        self._write(target, self._records[start:])
        self._saved[target] = len(self._records)

    @staticmethod
    def _write(path: Path, records: list[dict[str, Any]]) -> None:
        if not records:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for record in records:
                handle.write(dumps(record) + "\n")
