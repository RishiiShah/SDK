"""Strict mode: the agent ties each fact it states to a fact number on the sheet.

The agent returns a :class:`Reply` with claims; the engine checks each claim against the fact it
names. The SDK does not judge claims itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from gatework.case import Claim, FactSheet

__all__ = ["Reply", "claim"]

_FROM_SHEET: Any = object()


@dataclass(frozen=True)
class Reply:
    """What an agent may return instead of plain text: the reply and its strict-mode claims."""

    text: str
    claims: tuple[Claim, ...] = ()


def claim(sheet: FactSheet, fact_id: str, value: Any = _FROM_SHEET) -> Claim:
    """A claim that the reply states fact ``fact_id``, with ``value`` (default: the sheet's value).

    An unknown fact id is not an error here: it reaches the engine, which reports it as made up.
    """
    fact = next((f for f in sheet.facts if f.id == fact_id), None)
    if value is _FROM_SHEET:
        value = fact.value if fact is not None else None
    return Claim(type=fact.type if fact is not None else "", fact_id=fact_id, value=value)
