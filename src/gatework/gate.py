"""Gate: runs the contract, then rules, and decides allow / retry / escalate.

Order is fixed: contract first (Requirement 1.4), then rules in declared order. The first
rule that does not pass decides. Given the same inputs the decision is identical (2.3).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

from gatework.contract import validate_output
from gatework.rules import Block, Escalate, Rule, ToolCall

Action = Literal["allow", "retry", "escalate"]
RuleOutcomeName = Literal["pass", "block", "escalate"]


@dataclass(frozen=True)
class RuleResult:
    rule: str
    outcome: RuleOutcomeName
    reason: str | None = None
    evidence: tuple[Any, ...] = ()


@dataclass(frozen=True)
class GateDecision:
    action: Action
    reason: str | None = None
    value: BaseModel | None = None
    rule_results: list[RuleResult] = field(default_factory=list)
    would_block: bool = False  # warn mode: a rule would have blocked or escalated


@dataclass(frozen=True)
class ToolCallDecision:
    allowed: bool
    action: Literal["allow", "block", "escalate"]
    reason: str | None = None
    rule: str | None = None
    would_block: bool = False  # warn mode: a rule would have refused this call


class Gate:
    def __init__(self, engine: Any, *, warn_mode: bool = False) -> None:
        self._engine = engine
        self._warn_mode = warn_mode

    def evaluate(
        self,
        contract: type[BaseModel],
        raw_output: Any,
        rules: Sequence[Rule],
        *,
        attempt: int,
        max_retries: int,
    ) -> GateDecision:
        """Judge one attempt. ``attempt`` is zero-based."""
        checked = validate_output(contract, raw_output)
        if not checked.ok or checked.value is None:
            return self._retry_or_escalate(
                checked.error or "contract violation", attempt, max_retries
            )

        value = checked.value
        results: list[RuleResult] = []
        for r in rules:
            outcome = r.evaluate(value, self._engine)
            if outcome is None:
                results.append(RuleResult(rule=r.name, outcome="pass"))
                continue

            kind: RuleOutcomeName = "block" if isinstance(outcome, Block) else "escalate"
            results.append(RuleResult(r.name, kind, outcome.reason, outcome.evidence))
            if self._warn_mode:
                return GateDecision("allow", outcome.reason, value, results, would_block=True)
            if isinstance(outcome, Escalate):
                return GateDecision("escalate", outcome.reason, value, results)
            return self._retry_or_escalate(outcome.reason, attempt, max_retries, value, results)

        return GateDecision("allow", None, value, results)

    @staticmethod
    def _retry_or_escalate(
        reason: str,
        attempt: int,
        max_retries: int,
        value: BaseModel | None = None,
        results: list[RuleResult] | None = None,
    ) -> GateDecision:
        results = results if results is not None else []
        if attempt < max_retries:
            return GateDecision("retry", reason, value, results)
        return GateDecision("escalate", f"retries exhausted: {reason}", value, results)

    def check_tool_call(self, call: ToolCall, rules: Sequence[Rule]) -> ToolCallDecision:
        """Run pre-call rules. The first rule that does not pass decides (Requirement 2.8)."""
        for r in rules:
            outcome = r.evaluate(call, self._engine)
            if outcome is None:
                continue
            if self._warn_mode:
                return ToolCallDecision(True, "allow", outcome.reason, r.name, would_block=True)
            if isinstance(outcome, Escalate):
                return ToolCallDecision(False, "escalate", outcome.reason, r.name)
            return ToolCallDecision(False, "block", outcome.reason, r.name)
        return ToolCallDecision(True, "allow")
