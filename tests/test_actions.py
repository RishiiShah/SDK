"""Tool wrapper: lookups run and are recorded; actions are held with ids."""

import json
from typing import Any

import pytest

from gatework.actions import ToolBox, action, lookup, run_held, tool_table
from gatework.case import Action


def read(order_id: str, *, full: bool = False) -> dict[str, Any]:
    return {"id": order_id, "full": full}


def refund(order_id: str, amount: int) -> str:
    raise AssertionError("an action must not run while held")


def box() -> ToolBox:
    return ToolBox(tool_table([lookup(read), action(refund, name="issue_refund")]))


def test_lookups_run_and_record_bound_arguments() -> None:
    tools = box()
    assert tools["read"]("1", full=True) == {"id": "1", "full": True}
    [seen] = tools.lookups
    assert (seen.tool, seen.args, seen.result) == (
        "read",
        {"order_id": "1", "full": True},
        {"id": "1", "full": True},
    )


def test_actions_are_held_with_sequential_ids() -> None:
    tools = box()
    first = tools.call("issue_refund", "1", 5)
    tools.call("issue_refund", order_id="2", amount=6)
    assert first == {
        "status": "held",
        "action_id": "A1",
        "tool": "issue_refund",
        "args": {"order_id": "1", "amount": 5},
        "note": "runs only after the check passes",
    }
    assert [(a.id, a.args) for a in tools.held] == [
        ("A1", {"order_id": "1", "amount": 5}),
        ("A2", {"order_id": "2", "amount": 6}),
    ]


def test_unknown_tool_and_bad_arguments_fail_before_anything_is_held() -> None:
    tools = box()
    with pytest.raises(KeyError, match="unknown tool"):
        tools.call("delete_everything")
    with pytest.raises(TypeError):
        tools.call("issue_refund", "1")
    assert tools.held == []


def test_model_tool_calls_take_json_text_or_a_mapping_and_answer_json() -> None:
    tools = box()
    looked = tools.run_tool_call("read", '{"order_id": "1"}')
    held = tools.run_tool_call("issue_refund", {"order_id": "1", "amount": 5})
    assert json.loads(looked) == {"id": "1", "full": False}
    assert json.loads(held)["status"] == "held" and len(tools.held) == 1
    with pytest.raises(TypeError, match="JSON object"):
        tools.run_tool_call("read", "[1]")


def test_run_held_passes_a_copy_of_the_arguments() -> None:
    seen: list[dict[str, Any]] = []

    def store(item: dict[str, Any]) -> None:
        item["changed"] = True
        seen.append(item)

    held = [Action("A1", "store", {"item": {"a": 1}})]
    out = run_held("c", held, tool_table([action(store)]))
    assert out.error is None and held[0].args == {"item": {"a": 1}}
    assert out.released[0].operation_id == "c:A1"
