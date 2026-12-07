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
from gatework.case import Outcome  # noqa: E402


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


def test_full_cases_with_trace_queue_and_actions_touch_no_network(
    no_network: list[str], tmp_path: Path
) -> None:
    us = refund_bot.run_case("US", tmp_path / "t.jsonl", wrong_first=True)
    eu = refund_bot.run_case("EU", tmp_path / "t.jsonl")

    assert us.outcome is Outcome.SEND and eu.outcome is Outcome.PERSON
    assert no_network == []


def test_importing_the_sdk_does_not_load_any_http_client() -> None:
    """The only wire the SDK may open is gRPC to the engine, so no HTTP client library should be
    pulled in by `import gatework` or the core modules."""
    code = textwrap.dedent(
        """
        import sys
        import gatework, gatework.workflow, gatework.actions, gatework.trace, gatework.queue
        import gatework.replay, gatework.strict, gatework.engines.memory
        import gatework.adapters.functions
        banned = {"requests", "httpx", "urllib3", "aiohttp", "http.client"}
        loaded = sorted(m for m in banned if m in sys.modules)
        print(",".join(loaded))
        """
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "", f"HTTP client libraries imported: {out.stdout.strip()}"
