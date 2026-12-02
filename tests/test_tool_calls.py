"""Requirement 2.8: pre-call rules run on tool calls before the tool executes."""

from typing import Any

from pydantic import BaseModel

from gatework import AgentRequest, Block, Escalate, ToolCall, Workflow, rule
from gatework.engines.memory import InMemoryEngine


class Done(BaseModel):
    ok: bool


@rule
def no_big_refunds(call: ToolCall) -> Block | None:
    if call.name == "issue_refund" and call.args.get("amount", 0) > 100:
        return Block("refund tool limited to 100")
    return None


@rule
def no_deletes(call: ToolCall) -> Escalate | None:
    return Escalate("deletes need a human") if call.name == "delete_order" else None


def make_workflow() -> Workflow:
    wf = Workflow("w", engine=InMemoryEngine())
    wf.step("act", output=Done, pre_rules=[no_big_refunds, no_deletes], max_retries=0)
    return wf


def test_blocked_tool_call_is_refused_with_reason_and_traced() -> None:
    seen: list[Any] = []

    def agent(request: AgentRequest) -> Any:
        seen.append(request.check_tool_call("issue_refund", {"amount": 500}))
        seen.append(request.check_tool_call("issue_refund", {"amount": 20}))
        return {"ok": True}

    result = make_workflow().run(agent=agent, task="t")

    assert [(d.allowed, d.reason) for d in seen] == [
        (False, "refund tool limited to 100"),
        (True, None),
    ]
    assert result.status == "completed"
    calls = result.trace.records[0]["tool_calls"]
    assert [(c["tool"], c["action"]) for c in calls] == [
        ("issue_refund", "block"),
        ("issue_refund", "allow"),
    ]
    assert calls[0]["reason"] == "refund tool limited to 100"


def test_escalating_tool_call_escalates_the_step_even_if_the_agent_continues() -> None:
    def agent(request: AgentRequest) -> Any:
        decision = request.check_tool_call("delete_order", {"id": "1"})
        assert decision.allowed is False
        return {"ok": True}

    result = make_workflow().run(agent=agent, task="t")
    assert result.status == "escalated"
    assert result.reason == "deletes need a human"
    assert result.trace.records[0]["outcome"] == "escalate"


def test_tool_call_rules_are_skipped_in_warn_mode_but_recorded() -> None:
    wf = Workflow("w", engine=InMemoryEngine(), warn_mode=True)
    wf.step("act", output=Done, pre_rules=[no_big_refunds])

    def agent(request: AgentRequest) -> Any:
        assert request.check_tool_call("issue_refund", {"amount": 500}).allowed is True
        return {"ok": True}

    result = wf.run(agent=agent, task="t")
    call = result.trace.records[0]["tool_calls"][0]
    assert call["action"] == "allow"
    assert call["would_block"] is True
