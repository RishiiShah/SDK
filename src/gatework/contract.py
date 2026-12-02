"""Contracts: Pydantic models for step output. Unknown fields are rejected (Requirement 1.3)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError


@dataclass(frozen=True)
class ContractResult:
    ok: bool
    value: BaseModel | None = None
    error: str | None = None


def _fail(message: str) -> ContractResult:
    return ContractResult(ok=False, error=message)


def validate_output(model: type[BaseModel], raw: Any) -> ContractResult:
    """Validate ``raw`` (model instance, dict, or JSON object string) against ``model``.

    Extra keys are rejected here, regardless of the model's own ``extra`` setting, so a
    contract can never silently drop what the agent produced.
    """
    if isinstance(raw, model):
        return ContractResult(ok=True, value=raw)

    data: Any = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            return _fail(f"output is not valid JSON: {exc.msg}")

    if not isinstance(data, dict):
        return _fail(f"output must be an object, got {type(data).__name__}")

    known = {
        name for name, field in model.model_fields.items() for name in (name, field.alias or name)
    }
    unknown = sorted(set(data) - known)
    if unknown:
        return _fail(f"unknown field(s): {', '.join(unknown)}")

    try:
        return ContractResult(ok=True, value=model.model_validate(data))
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or '<root>'}: {err['msg']}"
            for err in exc.errors()
        )
        return _fail(f"contract violation: {problems}")
