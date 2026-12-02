"""Requirement 1.3: unknown fields in step output are a contract failure."""

from pydantic import BaseModel

from gatework.contract import validate_output


class Refund(BaseModel):
    order_id: str
    refund_amount: float


def test_valid_dict_passes() -> None:
    result = validate_output(Refund, {"order_id": "8812", "refund_amount": 10.0})
    assert result.ok
    assert result.value == Refund(order_id="8812", refund_amount=10.0)


def test_unknown_field_is_rejected_even_when_model_ignores_extras() -> None:
    result = validate_output(Refund, {"order_id": "8812", "refund_amount": 10.0, "surprise": "x"})
    assert not result.ok
    assert result.error is not None
    assert "surprise" in result.error


def test_missing_field_is_rejected_with_field_name() -> None:
    result = validate_output(Refund, {"order_id": "8812"})
    assert not result.ok
    assert result.error is not None
    assert "refund_amount" in result.error


def test_wrong_type_is_rejected() -> None:
    result = validate_output(Refund, {"order_id": "8812", "refund_amount": "lots"})
    assert not result.ok


def test_model_instance_passes_through() -> None:
    instance = Refund(order_id="1", refund_amount=1.0)
    assert validate_output(Refund, instance).value == instance


def test_json_string_is_accepted() -> None:
    result = validate_output(Refund, '{"order_id": "1", "refund_amount": 2}')
    assert result.ok


def test_non_object_json_is_rejected() -> None:
    assert not validate_output(Refund, "[1, 2]").ok
    assert not validate_output(Refund, "not json").ok
    assert not validate_output(Refund, 42).ok
