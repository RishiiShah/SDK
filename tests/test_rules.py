"""Requirement 2.1, 2.2: rules are pure functions returning pass / Block / Escalate."""

import pytest
from pydantic import BaseModel

from gatework import Block, Escalate, rule
from gatework.rules import Rule


class Answer(BaseModel):
    amount: float


def test_rule_returns_none_for_pass() -> None:
    @rule
    def positive(out: Answer) -> Block | None:
        if out.amount <= 0:
            return Block("amount must be positive")
        return None

    assert isinstance(positive, Rule)
    assert positive.name == "positive"
    assert positive.evaluate(Answer(amount=5), engine=None) is None


def test_rule_can_block_with_reason() -> None:
    @rule
    def positive(out: Answer) -> Block | None:
        return Block("amount must be positive") if out.amount <= 0 else None

    outcome = positive.evaluate(Answer(amount=-1), engine=None)
    assert outcome == Block("amount must be positive")


def test_rule_can_escalate_with_evidence() -> None:
    @rule
    def too_big(out: Answer) -> Escalate | None:
        return Escalate("over limit", evidence=[{"limit": 10}]) if out.amount > 10 else None

    outcome = too_big.evaluate(Answer(amount=50), engine=None)
    assert isinstance(outcome, Escalate)
    assert outcome.reason == "over limit"
    assert outcome.evidence == ({"limit": 10},)


def test_rule_receives_engine_through_ev_parameter() -> None:
    seen: list[object] = []

    @rule
    def uses_engine(out: Answer, ev: object = None) -> None:
        seen.append(ev)

    sentinel = object()
    uses_engine.evaluate(Answer(amount=1), engine=sentinel)
    assert seen == [sentinel]


def test_rule_with_custom_name() -> None:
    @rule(name="custom")
    def anything(out: Answer) -> None:
        return None

    assert anything.name == "custom"


def test_rule_returning_something_else_is_a_programming_error() -> None:
    @rule
    def bad(out: Answer) -> bool:
        return False

    with pytest.raises(TypeError, match="bad"):
        bad.evaluate(Answer(amount=1), engine=None)


def test_block_and_escalate_require_a_reason() -> None:
    with pytest.raises(ValueError, match="reason"):
        Block("")
    with pytest.raises(ValueError, match="reason"):
        Escalate("  ")
