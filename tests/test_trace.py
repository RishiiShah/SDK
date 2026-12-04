"""Requirement 4.1, 4.2: append-only JSONL trace."""

import json
from pathlib import Path
from typing import Any

from gatework.trace import Trace, input_hash


def test_append_writes_one_json_line_per_record(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    trace = Trace(path)
    trace.append({"run": "r1", "step": "a"})
    trace.append({"run": "r1", "step": "b"})

    lines = path.read_text().splitlines()
    assert [json.loads(line)["step"] for line in lines] == ["a", "b"]


def test_earlier_lines_are_never_rewritten(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    trace = Trace(path)
    trace.append({"step": "a"})
    first = path.read_bytes()
    trace.append({"step": "b"})
    assert path.read_bytes().startswith(first)


def test_existing_file_content_is_preserved(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    path.write_text('{"old": true}\n')
    Trace(path).append({"new": True})
    assert path.read_text().splitlines()[0] == '{"old": true}'


def test_records_view_is_immutable_snapshot() -> None:
    trace = Trace()
    trace.append({"step": "a"})
    snapshot = trace.records
    trace.append({"step": "b"})
    assert len(snapshot) == 1
    assert len(trace.records) == 2
    assert isinstance(snapshot, tuple)


def test_records_are_copied_so_callers_cannot_mutate_history() -> None:
    trace = Trace()
    record: dict[str, Any] = {"step": "a", "tags": ["x"]}
    trace.append(record)
    record["step"] = "changed"
    record["tags"].append("y")
    assert trace.records[0] == {"step": "a", "tags": ["x"]}


def test_save_appends_unsaved_records_and_creates_directories(tmp_path: Path) -> None:
    trace = Trace()
    trace.append({"step": "a"})
    target = tmp_path / "runs" / "out.jsonl"
    trace.save(target)
    trace.append({"step": "b"})
    trace.save(target)
    trace.save(target)  # idempotent: nothing new to write

    assert [json.loads(x)["step"] for x in target.read_text().splitlines()] == ["a", "b"]


def test_non_json_values_are_serialised_not_crashing(tmp_path: Path) -> None:
    from decimal import Decimal

    trace = Trace(tmp_path / "t.jsonl")
    trace.append({"amount": Decimal("1.5")})
    assert json.loads((tmp_path / "t.jsonl").read_text())["amount"] == "1.5"


def test_input_hash_is_stable_and_order_independent() -> None:
    assert input_hash({"a": 1, "b": 2}) == input_hash({"b": 2, "a": 1})
    assert input_hash({"a": 1}) != input_hash({"a": 2})
    assert len(input_hash("x")) == 64


def test_models_dataclasses_enums_and_sets_serialise_deterministically() -> None:
    import dataclasses
    from enum import Enum

    from pydantic import BaseModel

    class Color(Enum):
        RED = "red"

    class M(BaseModel):
        x: int

    @dataclasses.dataclass
    class D:
        y: int

    trace = Trace()
    trace.append({"m": M(x=1), "d": D(y=2), "e": Color.RED, "s": {"b", "a"}})
    assert trace.records[0] == {"m": {"x": 1}, "d": {"y": 2}, "e": "red", "s": ["a", "b"]}


def test_evidence_snapshot_survives_later_record_mutation() -> None:
    from gatework.evidence import EvidenceItem

    value: dict[str, Any] = {"id": "sample", "readings": [13]}
    key = {"id": "sample"}
    record = EvidenceItem(source="lab.samples", key=key, value=value).to_trace()
    value["readings"].append(99)
    key["id"] = "another"
    assert record["value"] == {"id": "sample", "readings": [13]}
    assert record["key"] == {"id": "sample"}
