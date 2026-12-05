"""Plain-function adapter (Requirement 8.1): any callable becomes an agent; tools can be guarded."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from gatework import AgentRequest, Block, Escalate, Workflow, rule
from gatework.adapters.functions import ToolCallRefused, agent_from_function, guard_tool
from gatework.engines.memory import InMemoryEngine
from gatework.queue import EscalationQueue


class Answer(BaseModel):
    text: str


def request(**overrides: Any) -> AgentRequest:
    base: dict[str, Any] = {
        "step": "answer",
        "task": "do it",
        "context": {"k": "v"},
        "attempt": 0,
        "feedback": None,
        "verdict": None,
    }
    return AgentRequest(**{**base, **overrides})


# --- agent_from_function ----------------------------------------------------------------


def test_a_function_taking_only_the_task_is_an_agent() -> None:
    agent = agent_from_function(lambda task: {"text": task.upper()})
    assert agent(request()) == {"text": "DO IT"}


def test_functions_receive_exactly_the_fields_they_ask_for() -> None:
    seen: dict[str, Any] = {}

    def fn(
        task: str, context: dict[str, Any], feedback: str | None, attempt: int, step: str
    ) -> Any:
        seen.update(task=task, context=context, feedback=feedback, attempt=attempt, step=step)
        return {"text": "x"}

    agent_from_function(fn)(request(feedback="fix it", attempt=2))
    assert seen == {
        "task": "do it",
        "context": {"k": "v"},
        "feedback": "fix it",
        "attempt": 2,
        "step": "answer",
    }


def test_a_parameter_named_request_gets_the_whole_request() -> None:
    got: list[AgentRequest] = []
    agent_from_function(lambda request: got.append(request))(req := request())
    assert got == [req]


def test_var_keyword_functions_receive_everything() -> None:
    def fn(**kwargs: Any) -> Any:
        return sorted(kwargs)

    assert agent_from_function(fn)(request()) == [
        "attempt",
        "bundle",
        "context",
        "feedback",
        "request",
        "step",
        "task",
        "verdict",
    ]


def test_optional_parameters_keep_their_defaults_when_unknown() -> None:
    assert agent_from_function(lambda task, style="plain": style)(request()) == "plain"


def test_unsupported_required_parameters_fail_at_wiring_time_not_mid_run() -> None:
    with pytest.raises(TypeError, match="'temperature'.*task, context"):
        agent_from_function(lambda task, temperature: None)


def test_async_functions_are_rejected_clearly() -> None:
    async def fn(task: str) -> Any:
        return None

    with pytest.raises(TypeError, match="async"):
        agent_from_function(fn)


def test_the_adapter_drives_a_real_workflow_including_retry_feedback() -> None:
    @rule
    def short(out: Answer) -> Block | None:
        return Block("too long") if len(out.text) > 3 else None

    calls: list[str | None] = []

    def fn(task: str, feedback: str | None) -> Any:
        calls.append(feedback)
        return {"text": "ok" if feedback else "far too long"}

    wf = Workflow("w", engine=InMemoryEngine())
    wf.step("answer", output=Answer, rules=[short], max_retries=1)
    result = wf.run(agent=agent_from_function(fn), task="t")

    assert result.status == "completed"
    assert calls == [None, "too long"]


# --- guard_tool ---------------------------------------------------------------------------


@rule
def no_big_refunds(call: Any) -> Block | None:
    return Block("limited to 100") if call.args.get("amount", 0) > 100 else None


@rule
def no_deletes(call: Any) -> Escalate | None:
    return Escalate("needs a human") if call.name == "delete_order" else None


def run_with_agent(agent: Any) -> Any:
    wf = Workflow("w", engine=InMemoryEngine())
    wf.step("act", output=Answer, pre_rules=[no_big_refunds, no_deletes])
    return wf.run(agent=agent, task="t")


def test_an_allowed_tool_call_runs_and_returns_normally() -> None:
    log: list[Any] = []

    def refund(order_id: str, amount: float) -> str:
        log.append((order_id, amount))
        return "refunded"

    def agent(req: AgentRequest) -> Any:
        assert guard_tool(req, refund)("8812", amount=20) == "refunded"
        return {"text": "done"}

    result = run_with_agent(agent)
    assert result.status == "completed"
    assert log == [("8812", 20)]
    assert result.trace.records[0]["tool_calls"][0]["args"] == {"order_id": "8812", "amount": 20}


def test_a_blocked_tool_never_executes_and_raises_with_the_reason() -> None:
    log: list[Any] = []

    def refund(order_id: str, amount: float) -> str:
        log.append(amount)
        return "refunded"

    def agent(req: AgentRequest) -> Any:
        try:
            guard_tool(req, refund)("8812", amount=500)
        except ToolCallRefused as refused:
            assert refused.reason == "limited to 100"
            assert refused.action == "block"
            return {"text": "gave up"}
        raise AssertionError("tool should have been refused")

    result = run_with_agent(agent)
    assert result.status == "completed"
    assert log == []


def test_an_escalating_tool_is_refused_and_the_step_escalates() -> None:
    def delete_order(order_id: str) -> None:
        raise AssertionError("must not run")

    def agent(req: AgentRequest) -> Any:
        with pytest.raises(ToolCallRefused) as info:
            guard_tool(req, delete_order)("1")
        assert info.value.action == "escalate"
        return {"text": "done"}

    assert run_with_agent(agent).status == "escalated"


def test_tool_name_defaults_to_the_function_name_and_can_be_overridden() -> None:
    def agent(req: AgentRequest) -> Any:
        def issue_refund(amount: float) -> None: ...

        guard_tool(req, issue_refund)(amount=1)
        guard_tool(req, issue_refund, name="payments.refund")(amount=1)
        return {"text": "x"}

    result = run_with_agent(agent)
    assert [c["tool"] for c in result.trace.records[0]["tool_calls"]] == [
        "issue_refund",
        "payments.refund",
    ]


def test_wrong_arguments_raise_type_error_before_any_rule_runs() -> None:
    def agent(req: AgentRequest) -> Any:
        with pytest.raises(TypeError):
            guard_tool(req, lambda amount: None)(wrong=1)
        return {"text": "x"}

    result = run_with_agent(agent)
    assert result.trace.records[0]["tool_calls"] == []


def test_a_plain_function_agent_runs_through_the_workflow_unchanged() -> None:
    wf = Workflow("w")
    wf.step("answer", output=Answer)
    result = wf.run(
        agent=agent_from_function(lambda task, context: {"text": context["k"]}),
        task="do it",
        context={"k": "v"},
    )
    assert result.status == "completed"
    assert result.outputs["answer"] == Answer(text="v")


def test_an_escalating_refusal_the_agent_lets_escape_escalates_the_step(tmp_path: Path) -> None:
    def delete_order(order_id: str) -> None:
        raise AssertionError("must not run")

    queue = EscalationQueue(tmp_path / "queue.jsonl")
    wf = Workflow("w", engine=InMemoryEngine(), escalation_queue=queue)
    wf.step("act", output=Answer, pre_rules=[no_big_refunds, no_deletes])
    result = wf.run(agent=lambda req: guard_tool(req, delete_order)("1"), task="t")

    assert result.status == "escalated"
    assert result.reason == "needs a human"
    assert len(result.trace.records) == 1
    assert result.trace.records[0]["attempts"][-1]["action"] == "escalate"
    assert result.trace.records[0]["attempts"][-1]["reason"] == "needs a human"
    assert [item.reason for item in queue.items()] == ["needs a human"]


def test_a_blocking_refusal_the_agent_lets_escape_ends_the_step_without_running_the_tool() -> None:
    log: list[float] = []

    def refund(order_id: str, amount: float) -> str:
        log.append(amount)
        return "refunded"

    result = run_with_agent(lambda req: guard_tool(req, refund)("8812", amount=500))

    assert result.status == "escalated"
    assert result.reason == "limited to 100"
    assert len(result.trace.records) == 1
    assert result.trace.records[0]["attempts"][-1]["action"] == "block"
    assert log == []


def test_an_unrelated_agent_error_still_propagates() -> None:
    def agent(req: AgentRequest) -> Any:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        run_with_agent(agent)
