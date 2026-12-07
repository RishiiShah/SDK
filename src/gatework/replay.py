"""Replay: send a case record's fact sheet and checks to an engine again and compare the results.

Same input, same result: a replay that differs means the engine, its data map or its rule book
changed, or the record was altered. The sheet goes back exactly as recorded, seal included.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gatework.case import Action, Claim, FactSheet, Lookup
from gatework.evidence import CaseEngineClient

__all__ = ["Difference", "ReplayReport", "replay", "replay_file"]


@dataclass(frozen=True)
class Difference:
    #: "precheck" or "attempt N".
    check: str
    recorded: dict[str, Any]
    replayed: dict[str, Any]


@dataclass(frozen=True)
class ReplayReport:
    case_id: str
    checks: int
    differences: tuple[Difference, ...] = ()

    @property
    def same(self) -> bool:
        return not self.differences


def _checks(record: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    if record.get("precheck"):
        yield "precheck", record["precheck"]
    for entry in record.get("attempts", []):
        # An attempt whose agent failed never reached the engine, so there is nothing to replay.
        if "result" in entry or "error" in entry:
            yield f"attempt {entry['attempt']}", entry


def replay(record: dict[str, Any], engine: CaseEngineClient) -> ReplayReport:
    """Re-run every check in one case record against ``engine``."""
    if not record.get("sheet"):
        raise ValueError(f"case {record.get('case')!r} has no fact sheet to replay")
    sheet = FactSheet.from_record(record["sheet"])
    differences = []
    count = 0
    for name, entry in _checks(record):
        count += 1
        try:
            result = engine.check_case(
                record["tenant"],
                sheet,
                entry["reply"],
                [Lookup(**x) for x in entry["lookups"]],
                [Action(**x) for x in entry["actions"]],
                [Claim(**x) for x in entry["claims"]],
                entry["attempt"],
            )
            replayed: dict[str, Any] = {"result": result.to_record()}
        except Exception as exc:
            replayed = {"error": f"{type(exc).__name__}: {exc}"}
        recorded: dict[str, Any] = {k: entry[k] for k in ("result", "error") if k in entry}
        if replayed != recorded:
            differences.append(Difference(name, recorded, replayed))
    return ReplayReport(record["case"], count, tuple(differences))


def replay_file(path: str | Path, engine: CaseEngineClient) -> list[ReplayReport]:
    """Replay every case record in a trace file."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [replay(json.loads(line), engine) for line in lines if line.strip()]
