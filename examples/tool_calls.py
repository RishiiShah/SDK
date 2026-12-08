"""A tool-calling agent in an OpenAI-style message loop.

    python examples/tool_calls.py

The "model" is scripted (no network): it asks for a lookup, then for the refund, then writes its
reply. Each tool call is answered through ``tools.run_tool_call``, so the lookup runs and is
recorded and the refund is held: the model gets ``{"status": "held", ...}`` as the tool message
and carries on. The refund runs only after the (scripted) engine says send.
"""

from __future__ import annotations

import json
from typing import Any

import refund_bot
from gatework import RunResult, ToolBox
from gatework.adapters.functions import agent_from_function


def scripted_model(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Stands in for a chat completion call; returns the next assistant message."""
    tool_turns = [m for m in messages if m["role"] == "tool"]
    if not tool_turns:
        call = {"name": "get_order", "arguments": json.dumps({"order_id": "ORD-10236"})}
        return {"role": "assistant", "tool_calls": [{"id": "call_1", "function": call}]}
    if len(tool_turns) == 1:
        order = json.loads(tool_turns[0]["content"])
        args = {"order_id": order["order_id"], "amount_cents": order["total_cents"]}
        call = {"name": "issue_refund", "arguments": json.dumps(args)}
        return {"role": "assistant", "tool_calls": [{"id": "call_2", "function": call}]}
    held = json.loads(tool_turns[1]["content"])
    return {
        "role": "assistant",
        "content": f"Your refund of $52.99 is requested ({held['status']}: {held['note']}).",
    }


def answer(messages: list[dict[str, Any]], tools: ToolBox) -> str:
    """The usual tool loop: call the model, answer its tool calls, stop at a plain reply."""
    while True:
        reply = scripted_model(messages)
        messages.append(reply)
        calls = reply.get("tool_calls") or []
        if not calls:
            return str(reply["content"])
        for call in calls:
            content = tools.run_tool_call(call["function"]["name"], call["function"]["arguments"])
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})


def main() -> RunResult:
    wf = refund_bot.make_workflow(refund_bot.make_engine("US"))
    result = wf.run(
        agent_from_function(answer),
        "Customer asks for a refund on order ORD-10236",
        context={"order_id": "ORD-10236"},
    )
    print(f"outcome={result.outcome.value} reply={result.reply!r}")
    print(f"actions run={[r.action.tool for r in result.released]}")
    return result


if __name__ == "__main__":
    main()
