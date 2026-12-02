"""Requirement 7.3 (R11): the SDK makes no network calls except to the configured engine."""

import socket
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "examples"))

import refund_bot  # noqa: E402
from gatework import Trace, Workflow  # noqa: E402
from gatework.queue import EscalationQueue  # noqa: E402


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Any attempt to resolve a name or open a connection is recorded and refused."""
    attempts: list[str] = []

    def refuse(*args: Any, **kwargs: Any) -> Any:
        attempts.append(f"{args!r}")
        raise AssertionError(f"network access attempted: {args!r}")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    return attempts


def test_a_full_run_with_trace_queue_and_rules_touches_no_network(
    no_network: list[str], tmp_path: Path
) -> None:
    queue = EscalationQueue(tmp_path / "q.jsonl")
    wf = Workflow("refund-bot", engine=refund_bot.make_engine(), escalation_queue=queue)
    wf.step("lookup", sufficiency=refund_bot.RUBRIC_REF)
    wf.step(
        "answer",
        output=refund_bot.RefundAnswer,
        rules=[refund_bot.order_exists, refund_bot.within_policy],
        max_retries=1,
    )

    answers = iter(
        [
            {"order_id": "8812", "refund_amount": 50.0, "policy_id": "p-us"},
        ]
    )
    result = wf.run(
        agent=lambda request: next(answers),
        task="refund",
        context={"order_id": "8812", "region": "US"},
        trace=Trace(tmp_path / "t.jsonl"),
    )
    eu = wf.run(
        agent=lambda request: {}, task="refund", context={"order_id": "8812", "region": "EU"}
    )

    assert result.status == "completed" and eu.status == "escalated"
    assert no_network == []


def test_importing_the_sdk_does_not_load_any_http_client() -> None:
    """The only wire the SDK may open is gRPC to the engine, so no HTTP client library should be
    pulled in by `import gatework` or the core modules."""
    code = textwrap.dedent(
        """
        import sys
        import gatework, gatework.workflow, gatework.gate, gatework.trace, gatework.queue
        import gatework.engines.memory, gatework.adapters.functions
        banned = {"requests", "httpx", "urllib3", "aiohttp", "http.client"}
        loaded = sorted(m for m in banned if m in sys.modules)
        print(",".join(loaded))
        """
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "", f"HTTP client libraries imported: {out.stdout.strip()}"
