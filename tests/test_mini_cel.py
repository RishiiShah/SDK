"""The in-memory engine's tiny expression evaluator: a strict, safe subset of CEL for tests and
demos. The real engine runs full CEL; anything outside the subset is an error, never a pass."""

import pytest

from gatework.engines.mini_cel import ExpressionError, evaluate

VARS = {
    "output": {"order_id": "8812", "amount": 50, "tags": ["a"], "ok": True},
    "evidence": {"postgres.orders": {"id": "8812", "limit": 100}, "x": {"n": 2.5}},
}


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("output.order_id == evidence['postgres.orders'].id", True),
        ("output.order_id != '8812'", False),
        ("output.amount <= evidence['postgres.orders'].limit", True),
        ("output.amount > 50", False),
        ("output.amount >= 50 && output.ok", True),
        ("output.amount < 10 || output.ok == true", True),
        ("!(output.amount < 10)", True),
        ("evidence.x.n == 2.5", True),
        ('output.order_id == "8812"', True),
        ("output.amount == 50.0", True),
        ("'a' in output.tags", True),
        ("'b' in output.tags", False),
        ("'order_id' in output", True),
        ("(output.amount + 0) == 50", None),  # arithmetic is outside the subset
    ],
)
def test_the_subset_evaluates_like_cel(expression: str, expected: bool | None) -> None:
    if expected is None:
        with pytest.raises(ExpressionError):
            evaluate(expression, VARS)
    else:
        assert evaluate(expression, VARS) is expected


@pytest.mark.parametrize(
    "expression",
    [
        "output.missing == 1",  # absent field
        "output.order_id < 5",  # mixed-type ordering
        "output.(",
        "1 +",
        "",
        "output.order_id",  # not a boolean
        "__import__('os')",
        "output.__class__",
    ],
)
def test_anything_else_is_an_error_never_a_silent_pass(expression: str) -> None:
    with pytest.raises(ExpressionError):
        evaluate(expression, VARS)


def test_strings_and_numbers_never_compare_equal() -> None:
    assert evaluate("output.order_id == 8812", VARS) is False
