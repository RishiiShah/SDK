"""Requirements 1.4, 2.3-2.7: gate order, retry cap, escalation, warn mode, determinism."""

from pydantic import BaseModel

from gatework import Block, Escalate, rule
from gatework.gate import Gate


class Refund(BaseModel):
    order_id: str
    refund_amount: float


@rule
def small_refund(out: Refund) -> Block | None:
    return Block("refund too large") if out.refund_amount > 100 else None


@rule
def needs_human(out: Refund) -> Escalate | None:
    return Escalate("manager approval needed") if out.refund_amount > 1000 else None


GOOD = {"order_id": "1", "refund_amount": 10.0}
BIG = {"order_id": "1", "refund_amount": 500.0}
HUGE = {"order_id": "1", "refund_amount": 5000.0}


def gate(**kwargs: object) -> Gate:
    return Gate(engine=None, **kwargs)  # type: ignore[arg-type]


def test_allows_valid_output_passing_all_rules() -> None:
    decision = gate().evaluate(Refund, GOOD, [small_refund], attempt=0, max_retries=1)
    assert decision.action == "allow"
    assert decision.value == Refund(order_id="1", refund_amount=10.0)
    assert [r.outcome for r in decision.rule_results] == ["pass"]


def test_block_retries_with_the_failed_rules_reason() -> None:
    decision = gate().evaluate(Refund, BIG, [small_refund], attempt=0, max_retries=1)
    assert decision.action == "retry"
    assert decision.reason == "refund too large"
    assert decision.rule_results[0].rule == "small_refund"


def test_retries_exhausted_escalates() -> None:
    decision = gate().evaluate(Refund, BIG, [small_refund], attempt=1, max_retries=1)
    assert decision.action == "escalate"
    assert decision.reason is not None
    assert "retries exhausted" in decision.reason
    assert "refund too large" in decision.reason


def test_zero_retries_escalates_on_first_block() -> None:
    decision = gate().evaluate(Refund, BIG, [small_refund], attempt=0, max_retries=0)
    assert decision.action == "escalate"


def test_escalate_rule_escalates_without_retry() -> None:
    decision = gate().evaluate(Refund, HUGE, [needs_human], attempt=0, max_retries=5)
    assert decision.action == "escalate"
    assert decision.reason == "manager approval needed"


def test_contract_failure_retries_and_skips_rules() -> None:
    calls: list[int] = []

    @rule
    def spy(out: Refund) -> None:
        calls.append(1)

    decision = gate().evaluate(Refund, {"order_id": "1"}, [spy], attempt=0, max_retries=1)
    assert decision.action == "retry"
    assert decision.reason is not None
    assert "refund_amount" in decision.reason
    assert calls == []
    assert decision.rule_results == []


def test_contract_failure_after_retries_escalates() -> None:
    decision = gate().evaluate(Refund, {"nope": 1}, [], attempt=2, max_retries=2)
    assert decision.action == "escalate"


def test_first_non_pass_rule_wins_and_later_rules_do_not_run() -> None:
    calls: list[str] = []

    @rule
    def later(out: Refund) -> None:
        calls.append("later")

    decision = gate().evaluate(Refund, BIG, [small_refund, later], attempt=0, max_retries=1)
    assert decision.action == "retry"
    assert calls == []


def test_warn_mode_records_would_be_block_and_allows() -> None:
    decision = gate(warn_mode=True).evaluate(Refund, BIG, [small_refund], attempt=0, max_retries=1)
    assert decision.action == "allow"
    assert decision.would_block is True
    assert decision.rule_results[0].outcome == "block"
    assert decision.rule_results[0].reason == "refund too large"


def test_warn_mode_does_not_waive_contract_failures() -> None:
    decision = gate(warn_mode=True).evaluate(Refund, {"x": 1}, [], attempt=0, max_retries=1)
    assert decision.action == "retry"


def test_same_input_gives_identical_decisions() -> None:
    first = gate().evaluate(Refund, BIG, [small_refund, needs_human], attempt=0, max_retries=1)
    second = gate().evaluate(Refund, BIG, [small_refund, needs_human], attempt=0, max_retries=1)
    assert first == second


@rule
def explodes(out: Refund) -> None:
    raise ZeroDivisionError("boom")


def test_a_crashing_rule_escalates_without_retrying_because_the_agent_cannot_fix_it() -> None:
    decision = gate().evaluate(Refund, GOOD, [explodes], attempt=0, max_retries=5)
    assert decision.action == "escalate"
    assert decision.reason is not None and "explodes" in decision.reason
    assert decision.rule_results[0].outcome == "escalate"


def test_warn_mode_records_a_crashing_rule_and_lets_the_run_continue() -> None:
    decision = gate(warn_mode=True).evaluate(Refund, GOOD, [explodes], attempt=0, max_retries=1)
    assert decision.action == "allow"
    assert decision.would_block is True
    assert decision.rule_results[0].outcome == "escalate"


def test_a_crashing_pre_call_rule_refuses_the_tool_call() -> None:
    from gatework.rules import ToolCall

    @rule
    def broken_guard(call: ToolCall) -> None:
        raise RuntimeError("cannot read policy")

    decision = gate().check_tool_call(ToolCall("refund", {}), [broken_guard])
    assert decision.allowed is False
    assert decision.action == "escalate"
    assert decision.reason is not None and "cannot read policy" in decision.reason
