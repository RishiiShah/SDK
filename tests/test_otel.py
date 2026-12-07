"""Requirement 4.3 (R6): optional OpenTelemetry export, one span per case."""

import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("opentelemetry.sdk")

from opentelemetry.sdk.trace import TracerProvider  # noqa: E402
from opentelemetry.sdk.trace.export import SimpleSpanProcessor  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (  # noqa: E402
    InMemorySpanExporter,
)
from opentelemetry.trace import StatusCode  # noqa: E402

from gatework import AgentRequest, Trace, Workflow  # noqa: E402
from gatework.case import CaseResult, FactSheet, Outcome  # noqa: E402
from gatework.engines.memory import InMemoryEngine  # noqa: E402
from gatework.otel import OpenTelemetryExporter  # noqa: E402


def setup() -> tuple[OpenTelemetryExporter, InMemorySpanExporter]:
    memory = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(memory))
    return OpenTelemetryExporter(provider, clock_ns=lambda: 2_000_000_000), memory


RECORD: dict[str, Any] = {
    "case": "c_1",
    "workflow": "refund-bot",
    "rule_book": "refund",
    "outcome": "send",
    "would_outcome": "retry",
    "attempts": [{"attempt": 1}, {"attempt": 2}],
    "actions_run": [{"id": "A1"}],
    "timings": {"total_ms": 12.5, "added_ms": 3.25},
    "input_hash": "deadbeef",
}


def test_one_span_per_case_with_the_decision_as_attributes() -> None:
    exporter, memory = setup()
    exporter.export(RECORD)

    [span] = memory.get_finished_spans()
    assert span.name == "gatework.case refund-bot"
    attrs = dict(span.attributes or {})
    assert attrs["gatework.case"] == "c_1"
    assert attrs["gatework.rule_book"] == "refund"
    assert attrs["gatework.outcome"] == "send"
    assert attrs["gatework.would_outcome"] == "retry"
    assert attrs["gatework.attempts"] == 2
    assert attrs["gatework.actions_run"] == 1
    assert attrs["gatework.added_ms"] == 3.25
    assert attrs["gatework.input_hash"] == "deadbeef"


def test_the_span_lasts_as_long_as_the_case() -> None:
    exporter, memory = setup()
    exporter.export(RECORD)
    [span] = memory.get_finished_spans()
    assert span.end_time is not None and span.start_time is not None
    assert span.end_time == 2_000_000_000
    assert span.end_time - span.start_time == 12_500_000  # 12.5 ms in ns


def test_block_and_person_are_errors_and_send_is_not() -> None:
    exporter, memory = setup()
    for outcome in ("block", "person", "send"):
        exporter.export({**RECORD, "outcome": outcome})
    block, person, send = memory.get_finished_spans()
    assert block.status.status_code == StatusCode.ERROR
    assert person.status.status_code == StatusCode.ERROR
    assert send.status.status_code != StatusCode.ERROR


def test_missing_optional_fields_are_omitted_not_stringified() -> None:
    exporter, memory = setup()
    exporter.export({"case": "c", "workflow": "w", "outcome": "send"})
    attrs = dict(memory.get_finished_spans()[0].attributes or {})
    assert "gatework.rule_book" not in attrs
    assert "gatework.total_ms" not in attrs
    assert "None" not in attrs.values()


def test_a_real_case_exports_one_span() -> None:
    exporter, memory = setup()
    engine = InMemoryEngine()
    engine.queue_fact_sheet("r", FactSheet("c", sufficient=True, rule_book_id="r"))
    engine.queue_case_result("r", CaseResult("c", Outcome.SEND, Outcome.SEND))

    def agent(request: AgentRequest) -> str:
        return "ok"

    wf = Workflow("w", engine=engine, rule_book="r", trace=Trace(exporters=[exporter]))
    wf.run(agent, "t")
    assert [s.name for s in memory.get_finished_spans()] == ["gatework.case w"]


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
