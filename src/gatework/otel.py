"""Optional OpenTelemetry export (Requirement 4.3). Install with ``pip install 'gatework[otel]'``.

Each case record becomes one span named ``gatework.case <workflow>``, as long as the case took
(``timings.total_ms``), ending when the record is exported. The JSONL trace stays the audit
record.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from gatework import __version__

_SCALARS = {
    "case": "gatework.case",
    "workflow": "gatework.workflow",
    "rule_book": "gatework.rule_book",
    "outcome": "gatework.outcome",
    "would_outcome": "gatework.would_outcome",
    "input_hash": "gatework.input_hash",
}


class OpenTelemetryExporter:
    def __init__(
        self, tracer_provider: Any = None, *, clock_ns: Callable[[], int] = time.time_ns
    ) -> None:
        try:
            from opentelemetry import trace as otel_trace
        except ImportError as exc:
            raise ImportError(
                "OpenTelemetry export needs the optional dependency: pip install 'gatework[otel]'"
            ) from exc
        provider = tracer_provider or otel_trace.get_tracer_provider()
        self._tracer = provider.get_tracer("gatework", __version__)
        self._error = otel_trace.StatusCode.ERROR
        self._status = otel_trace.Status
        self._clock_ns = clock_ns

    def export(self, record: dict[str, Any]) -> None:
        attributes: dict[str, Any] = {
            name: record[key] for key, name in _SCALARS.items() if record.get(key) is not None
        }
        attributes["gatework.attempts"] = len(record.get("attempts") or [])
        attributes["gatework.actions_run"] = len(record.get("actions_run") or [])
        timings = record.get("timings") or {}
        for key in ("total_ms", "added_ms"):
            if timings.get(key) is not None:
                attributes[f"gatework.{key}"] = float(timings[key])

        end = self._clock_ns()
        start = end - int(float(timings.get("total_ms") or 0.0) * 1_000_000)
        span = self._tracer.start_span(
            f"gatework.case {record.get('workflow', '?')}", start_time=start, attributes=attributes
        )
        if record.get("outcome") in ("block", "person"):
            span.set_status(self._status(self._error, f"case outcome: {record['outcome']}"))
        span.end(end_time=end)
