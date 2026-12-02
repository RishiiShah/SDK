"""Requirement 4.3 (R6): optional OpenTelemetry export, one span per step."""

import sys
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

pytest.importorskip("opentelemetry.sdk")

from opentelemetry.sdk.trace import TracerProvider  # noqa: E402
from opentelemetry.sdk.trace.export import SimpleSpanProcessor  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (  # noqa: E402
    InMemorySpanExporter,
)
from opentelemetry.trace import StatusCode  # noqa: E402

from gatework import AgentRequest, Block, Trace, Workflow, rule  # noqa: E402
from gatework.engines.memory import InMemoryEngine, Requirement  # noqa: E402
from gatework.otel import OpenTelemetryExporter  # noqa: E402


class Answer(BaseModel):
    order_id: str


def setup() -> tuple[OpenTelemetryExporter, InMemorySpanExporter]:
    memory = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(memory))
    return OpenTelemetryExporter(provider, clock_ns=lambda: 2_000_000_000), memory


RECORD: dict[str, Any] = {
    "run": "r_1",
    "workflow": "refund-bot",
    "step": "answer",
    "rubric": "refund-rubric@abc123",
    "sufficiency": "sufficient",
    "blocking": True,
    "advisory": False,
    "would_block": False,
    "missing": [],
    "attempts": [{"attempt": 0}, {"attempt": 1}],
    "outcome": "allow",
    "next": "end",
    "timing_ms": 12.5,
    "input_hash": "deadbeef",
}


def test_one_span_per_record_with_the_decision_as_attributes() -> None:
    exporter, memory = setup()
    exporter.export(RECORD)

    [span] = memory.get_finished_spans()
    assert span.name == "gatework.step answer"
    attrs = dict(span.attributes or {})
    assert attrs["gatework.run"] == "r_1"
    assert attrs["gatework.workflow"] == "refund-bot"
    assert attrs["gatework.step"] == "answer"
    assert attrs["gatework.outcome"] == "allow"
    assert attrs["gatework.rubric"] == "refund-rubric@abc123"
    assert attrs["gatework.sufficiency"] == "sufficient"
    assert attrs["gatework.attempts"] == 2
    assert attrs["gatework.would_block"] is False
    assert attrs["gatework.input_hash"] == "deadbeef"


def test_the_span_lasts_as_long_as_the_step() -> None:
    exporter, memory = setup()
    exporter.export(RECORD)
    [span] = memory.get_finished_spans()
    assert span.end_time is not None and span.start_time is not None
    assert span.end_time == 2_000_000_000
    assert span.end_time - span.start_time == 12_500_000  # 12.5 ms in ns


def test_escalations_are_errors_and_other_outcomes_are_not() -> None:
    exporter, memory = setup()
    exporter.export(
        {**RECORD, "outcome": "escalate", "missing": ["mongo.policies: no record for region=EU"]}
    )
    exporter.export({**RECORD, "outcome": "abstain"})
    exporter.export(RECORD)
    escalate, abstain, ok = memory.get_finished_spans()
    assert escalate.status.status_code == StatusCode.ERROR
    assert abstain.status.status_code != StatusCode.ERROR
    assert ok.status.status_code != StatusCode.ERROR
    assert dict(escalate.attributes or {})["gatework.missing"] == (
        "mongo.policies: no record for region=EU",
    )


def test_missing_optional_fields_are_omitted_not_stringified() -> None:
    exporter, memory = setup()
    minimal = {"run": "r", "workflow": "w", "step": "s", "outcome": "allow", "timing_ms": 1.0}
    exporter.export(minimal)
    attrs = dict(memory.get_finished_spans()[0].attributes or {})
    assert "gatework.rubric" not in attrs
    assert "gatework.sufficiency" not in attrs
    assert "None" not in attrs.values()


def test_a_real_workflow_run_exports_one_span_per_step() -> None:
    exporter, memory = setup()
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "8812"}])
    engine.add_rubric("r@v1", requires=[Requirement("postgres.orders", {"id": "{order_id}"})])

    @rule
    def fine(out: Answer) -> Block | None:
        return None

    wf = Workflow("w", engine=engine)
    wf.step("lookup", sufficiency="r@v1")
    wf.step("answer", output=Answer, rules=[fine])

    def agent(request: AgentRequest) -> Any:
        return {"order_id": "8812"}

    wf.run(agent=agent, task="t", context={"order_id": "8812"}, trace=Trace(exporters=[exporter]))
    assert [s.name for s in memory.get_finished_spans()] == [
        "gatework.step lookup",
        "gatework.step answer",
    ]


def test_a_failing_exporter_never_breaks_the_run_or_loses_the_jsonl_record(tmp_path: Path) -> None:
    class Broken:
        def export(self, record: dict[str, Any]) -> None:
            raise RuntimeError("collector down")

    path = tmp_path / "t.jsonl"
    trace = Trace(path, exporters=[Broken()])
    with pytest.warns(RuntimeWarning, match="collector down"):
        trace.append({"run": "r", "step": "s"})

    assert path.read_text().count("\n") == 1  # the audit record was written first
    assert len(trace.records) == 1
    assert [str(e) for e in trace.export_errors] == ["collector down"]


def test_every_exporter_is_tried_even_if_an_earlier_one_fails() -> None:
    seen: list[str] = []

    class Broken:
        def export(self, record: dict[str, Any]) -> None:
            raise RuntimeError("boom")

    class Good:
        def export(self, record: dict[str, Any]) -> None:
            seen.append(record["step"])

    trace = Trace(exporters=[Broken(), Good()])
    with pytest.warns(RuntimeWarning):
        trace.append({"step": "s"})
    assert seen == ["s"]


def test_without_opentelemetry_installed_the_error_says_how_to_fix_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "opentelemetry", None)
    monkeypatch.setitem(sys.modules, "opentelemetry.trace", None)
    with pytest.raises(ImportError, match=r"gatework\[otel\]"):
        OpenTelemetryExporter()
