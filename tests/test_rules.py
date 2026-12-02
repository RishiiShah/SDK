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


# --- rules that cannot run ------------------------------------------------------------------


def test_a_rule_that_raises_fails_closed_with_the_rule_name_and_error() -> None:
    @rule
    def reads_a_missing_field(out: Answer) -> None:
        raise KeyError("max_refund")

    outcome = reads_a_missing_field.evaluate(Answer(amount=1), engine=None)
    assert isinstance(outcome, Escalate)
    assert "reads_a_missing_field" in outcome.reason
    assert "KeyError" in outcome.reason and "max_refund" in outcome.reason


def test_engine_outages_inside_a_rule_also_fail_closed() -> None:
    from gatework.evidence import EngineUnavailableError

    @rule
    def reads_evidence(out: Answer) -> None:
        raise EngineUnavailableError("connection refused")

    outcome = reads_evidence.evaluate(Answer(amount=1), engine=None)
    assert isinstance(outcome, Escalate)
    assert "connection refused" in outcome.reason


def test_configuration_errors_inside_a_rule_stay_loud() -> None:
    """A typo in a source name is a bug to fix, not a case to hand to a human."""
    from gatework.evidence import UnknownSourceError

    @rule
    def typo(out: Answer) -> None:
        raise UnknownSourceError("source 'postgres.ordrs' not registered")

    with pytest.raises(UnknownSourceError):
        typo.evaluate(Answer(amount=1), engine=None)


def test_a_wrong_return_type_is_still_a_programming_error_not_an_escalation() -> None:
    @rule
    def returns_garbage(out: Answer) -> bool:
        return True

    with pytest.raises(TypeError, match="returns_garbage"):
        returns_garbage.evaluate(Answer(amount=1), engine=None)
