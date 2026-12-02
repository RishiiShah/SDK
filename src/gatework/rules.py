"""Rules: pure functions of (output, evidence) returning pass, Block, or Escalate.

Rules make no model calls (Requirement 2.2). They may read evidence through the engine
passed as the optional ``ev`` parameter.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, overload

from gatework.evidence import EngineError, EngineUnavailableError


def _require_reason(reason: str) -> None:
    if not reason or not reason.strip():
        raise ValueError("reason must be a non-empty string")


@dataclass(frozen=True)
class Block:
    """The output is wrong. The gate retries with ``reason``, then escalates."""

    reason: str
    evidence: tuple[Any, ...] = ()

    def __init__(self, reason: str, evidence: Any = ()) -> None:
        _require_reason(reason)
        object.__setattr__(self, "reason", reason)
        object.__setattr__(self, "evidence", tuple(evidence))


@dataclass(frozen=True)
class Escalate:
    """A human must decide. The gate does not retry."""

    reason: str
    evidence: tuple[Any, ...] = ()

    def __init__(self, reason: str, evidence: Any = ()) -> None:
        _require_reason(reason)
        object.__setattr__(self, "reason", reason)
        object.__setattr__(self, "evidence", tuple(evidence))


@dataclass(frozen=True)
class ToolCall:
    """A tool invocation the agent wants to make. Pre-call rules receive this as their subject."""

    name: str
    args: dict[str, Any]


RuleOutcome = Block | Escalate | None


class Rule:
    """A named, pure check. Build with the :func:`rule` decorator."""

    def __init__(self, fn: Callable[..., Any], name: str | None = None) -> None:
        self._fn = fn
        self.name = name or fn.__name__
        self._takes_ev = "ev" in inspect.signature(fn).parameters

    def evaluate(self, subject: Any, engine: Any) -> RuleOutcome:
        """Run the rule. A rule that cannot run fails closed: it escalates instead of crashing.

        Evidence can be missing or malformed (a NULL, an unexpected layout), and in warn mode the
        sufficiency check no longer guarantees otherwise. Configuration errors (unknown source or
        rubric, version mismatch) are bugs to fix and stay loud.
        """
        try:
            outcome = self._fn(subject, ev=engine) if self._takes_ev else self._fn(subject)
        except EngineUnavailableError as exc:
            return Escalate(f"rule {self.name!r} could not read evidence: {exc}")
        except EngineError:
            raise
        except Exception as exc:
            return Escalate(f"rule {self.name!r} could not run: {type(exc).__name__}: {exc}")
        if outcome is None or isinstance(outcome, (Block, Escalate)):
            return outcome
        raise TypeError(
            f"rule {self.name!r} must return None, Block, or Escalate, got {type(outcome).__name__}"
        )

    def __repr__(self) -> str:
        return f"Rule({self.name!r})"


@overload
def rule(fn: Callable[..., Any], /) -> Rule: ...
@overload
def rule(*, name: str | None = None) -> Callable[[Callable[..., Any]], Rule]: ...
def rule(
    fn: Callable[..., Any] | None = None, /, *, name: str | None = None
) -> Rule | Callable[[Callable[..., Any]], Rule]:
    """Declare a rule. Usable as ``@rule`` or ``@rule(name="...")``."""
    if fn is not None:
        return Rule(fn, name)
    return lambda f: Rule(f, name)
