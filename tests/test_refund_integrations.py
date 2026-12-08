"""The refund bot as a plain function and as a LangGraph node, with one person queue."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "examples"))

import refund_bot_integrations as demo  # noqa: E402
from gatework.case import Outcome  # noqa: E402
from gatework.queue import EscalationQueue  # noqa: E402


def test_plain_python_sends_a_us_refund(tmp_path: Path) -> None:
    queue = EscalationQueue(tmp_path / "q.jsonl")
    result = demo.run_plain("US", queue)
    assert result.outcome is Outcome.SEND and len(result.released) == 1
    assert queue.items() == []


def test_plain_python_queues_eu_for_a_person(tmp_path: Path) -> None:
    queue = EscalationQueue(tmp_path / "q.jsonl")
    result = demo.run_plain("EU", queue)
    assert result.outcome is Outcome.PERSON
    [item] = queue.items()
    assert (item.case, item.workflow, item.outcome) == (result.case_id, "refund-bot", "person")


@pytest.mark.parametrize(("region", "route"), [("US", "done"), ("EU", "human")])
def test_langgraph_routes_on_the_outcome(region: str, route: str, tmp_path: Path) -> None:
    pytest.importorskip("langgraph")
    queue = EscalationQueue(tmp_path / "q.jsonl")
    final = demo.build_graph(region, queue).invoke(
        {"task": "refund order ORD-10236", "context": {"order_id": "ORD-10236", "region": region}}
    )
    assert final["route"] == route
    assert len(queue.items()) == (route == "human")
