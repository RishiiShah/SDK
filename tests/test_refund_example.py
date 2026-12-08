"""The refund-bot example, end to end, with the scripted in-memory engine."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "examples"))

import quickstart  # noqa: E402
import refund_bot  # noqa: E402
import strict_answer  # noqa: E402
import tool_calls  # noqa: E402
from gatework.case import Outcome  # noqa: E402
from gatework.engines.memory import InMemoryEngine  # noqa: E402
from tests import fake_engine_server  # noqa: E402


def test_eu_case_goes_to_a_person_before_the_agent_runs(tmp_path: Path) -> None:
    result = refund_bot.run_case("EU", tmp_path / "refund-bot.jsonl")

    assert result.outcome is Outcome.PERSON and result.released == ()
    [line] = [json.loads(x) for x in (tmp_path / "refund-bot.jsonl").read_text().splitlines()]
    assert line["sheet"]["missing"][0]["source"] == "policy.window_days"
    assert line["attempts"] == []  # the agent never ran


def test_wrong_amount_is_retried_then_sent_and_the_refund_runs_once(tmp_path: Path) -> None:
    result = refund_bot.run_case("US", tmp_path / "t.jsonl", wrong_first=True)

    assert result.outcome is Outcome.SEND
    assert result.reply is not None and "$52.99" in result.reply
    attempts = result.record["attempts"]
    assert ["$50.00" in a["reply"] for a in attempts] == [True, False]
    assert [r.action.tool for r in result.released] == ["issue_refund"]


def test_strict_example_sends_its_claims() -> None:
    result = strict_answer.main()
    assert result.outcome is Outcome.SEND
    assert result.record["attempts"][0]["claims"][0]["fact_id"] == "F1"


def test_quickstart_runs_on_the_scripted_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GATEWORK_ENGINE", raising=False)
    us, eu = quickstart.main()
    assert (us.outcome, eu.outcome) == (Outcome.SEND, Outcome.PERSON)
    assert [r.action.tool for r in us.released] == ["issue_refund"] and eu.released == ()


def test_quickstart_runs_against_an_engine_over_grpc() -> None:
    engine = refund_bot.script(refund_bot.script(InMemoryEngine(), "US"), "EU")
    with fake_engine_server.serve(engine) as (target, servicer):
        us, eu = quickstart.main(f"grpc://{target}")
    assert (us.outcome, eu.outcome) == (Outcome.SEND, Outcome.PERSON)
    assert set(servicer.seen_tenants) == {"demo"}


def test_quickstart_cli_fails_when_configured_engine_is_unavailable(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(Path(quickstart.__file__).resolve())],
        cwd=tmp_path,
        env={**os.environ, "GATEWORK_ENGINE": "grpc://127.0.0.1:1"},
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode != 0, result.stdout
    assert "engine error" in result.stdout


def test_tool_calling_example_holds_the_refund_until_send() -> None:
    result = tool_calls.main()
    assert result.outcome is Outcome.SEND
    assert result.reply is not None and "held" in result.reply
    assert [r.action.tool for r in result.released] == ["issue_refund"]
    assert result.record["attempts"][0]["lookups"][0]["tool"] == "get_order"
