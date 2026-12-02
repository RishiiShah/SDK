"""Task 8 demo: the same refund bot as a plain function and as a LangGraph node, with a queue."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "examples"))

import refund_bot_integrations as demo  # noqa: E402
from gatework.queue import EscalationQueue  # noqa: E402


def test_plain_python_completes_a_us_refund_and_retries_with_feedback(tmp_path: Path) -> None:
    queue = EscalationQueue(tmp_path / "q.jsonl")
    result = demo.run_plain("US", queue, wrong_first=True)

    assert result.status == "completed"
    attempts = result.trace.records[1]["attempts"]
    assert [a["action"] for a in attempts] == ["retry", "allow"]
    assert queue.items() == []


def test_plain_python_escalates_eu_to_the_queue(tmp_path: Path) -> None:
    queue = EscalationQueue(tmp_path / "q.jsonl")
    result = demo.run_plain("EU", queue)

    assert result.status == "escalated"
    [item] = queue.items()
    assert (item.workflow, item.step) == ("refund-bot", "lookup")
    assert item.run == result.run_id
    assert item.evidence == ["mongo.policies: no record for region=EU"]


def test_langgraph_node_completes_a_us_refund(tmp_path: Path) -> None:
    pytest.importorskip("langgraph")
    queue = EscalationQueue(tmp_path / "q.jsonl")
    final = demo.build_graph(queue).invoke(
        {"task": "refund order 8812", "context": {"order_id": "8812", "region": "US"}}
    )

    assert final["gate"]["status"] == "completed"
    assert final["gate"]["outputs"]["answer"]["order_id"] == "8812"
    assert final["route"] == "done"
    assert queue.items() == []


def test_langgraph_routes_eu_to_a_human_and_the_item_is_queued(tmp_path: Path) -> None:
    pytest.importorskip("langgraph")
    queue = EscalationQueue(tmp_path / "q.jsonl")
    final = demo.build_graph(queue).invoke(
        {"task": "refund order 8812", "context": {"order_id": "8812", "region": "EU"}}
    )

    assert final["gate"]["status"] == "escalated"
    assert final["route"] == "human"
    [item] = queue.items()
    assert item.run == final["gate"]["run_id"]
    assert "mongo.policies" in item.reason
