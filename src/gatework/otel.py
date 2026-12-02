"""Optional OpenTelemetry export (Requirement 4.3). Install with ``pip install 'gatework[otel]'``.

Each trace record becomes one span named ``gatework.step <step>``, as long as the step took
(``timing_ms``), ending when the record is exported. The JSONL trace stays the audit record.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from gatework import __version__

_SCALARS = {
    "run": "gatework.run",
    "workflow": "gatework.workflow",
    "step": "gatework.step",
    "outcome": "gatework.outcome",
    "rubric": "gatework.rubric",
    "sufficiency": "gatework.sufficiency",
    "blocking": "gatework.blocking",
    "advisory": "gatework.advisory",
    "would_block": "gatework.would_block",
    "next": "gatework.next",
    "input_hash": "gatework.input_hash",
    "sufficiency_ms": "gatework.sufficiency_ms",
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
        if record.get("missing"):
            attributes["gatework.missing"] = tuple(str(m) for m in record["missing"])
        if record.get("timing_ms") is not None:
            attributes["gatework.timing_ms"] = float(record["timing_ms"])

        end = self._clock_ns()
        start = end - int(float(record.get("timing_ms") or 0.0) * 1_000_000)
        span = self._tracer.start_span(
            f"gatework.step {record.get('step', '?')}", start_time=start, attributes=attributes
        )
        if record.get("outcome") == "escalate":
            span.set_status(self._status(self._error, "escalated to a human"))
        span.end(end_time=end)
