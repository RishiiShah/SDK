"""Scripted in-memory engine for tests, demos and local development.

It does not build fact sheets or check replies. Tests queue what the real engine would return,
and every call is recorded. It is deterministic and makes no network or model calls.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from typing import Any

from gatework.case import Action, CaseResult, Claim, FactSheet, Lookup
from gatework.evidence import EngineError, UnknownRubricError

__all__ = ["InMemoryEngine"]


class InMemoryEngine:
    def __init__(self) -> None:
        self._fact_sheets: dict[str, deque[FactSheet | Exception]] = {}
        self._case_results: dict[str, deque[CaseResult | Exception]] = {}
        #: Every build_fact_sheet and check_case call, as (call name, arguments), in order.
        self.case_calls: list[tuple[str, dict[str, Any]]] = []

    def queue_fact_sheet(self, rule_book_ref: str, sheet: FactSheet | Exception) -> None:
        """Queue a sheet (or an error to raise) for ``build_fact_sheet(rule_book_ref)``."""
        self._fact_sheets.setdefault(rule_book_ref, deque()).append(sheet)

    def queue_case_result(self, rule_book_id: str, result: CaseResult | Exception) -> None:
        """Queue a result (or an error to raise) for ``check_case`` on a sheet whose
        ``rule_book_id`` matches; each call takes the next one, so retries script in order."""
        self._case_results.setdefault(rule_book_id, deque()).append(result)

    def build_fact_sheet(
        self,
        tenant: str,
        rule_book_ref: str,
        context: dict[str, Any],
        as_of_unix_ms: int = 0,
    ) -> FactSheet:
        self.case_calls.append(
            (
                "build_fact_sheet",
                {
                    "tenant": tenant,
                    "rule_book_ref": rule_book_ref,
                    "context": dict(context),
                    "as_of_unix_ms": as_of_unix_ms,
                },
            )
        )
        queue = self._fact_sheets.get(rule_book_ref)
        if not queue:
            raise UnknownRubricError(f"no fact sheet queued for rule book: {rule_book_ref}")
        sheet = queue.popleft()
        if isinstance(sheet, Exception):
            raise sheet
        return sheet

    def check_case(
        self,
        tenant: str,
        fact_sheet: FactSheet,
        reply_text: str,
        lookups: Sequence[Lookup],
        actions: Sequence[Action],
        claims: Sequence[Claim] = (),
        attempt: int = 1,
    ) -> CaseResult:
        self.case_calls.append(
            (
                "check_case",
                {
                    "tenant": tenant,
                    "fact_sheet": fact_sheet,
                    "reply_text": reply_text,
                    "lookups": tuple(lookups),
                    "actions": tuple(actions),
                    "claims": tuple(claims),
                    "attempt": attempt,
                },
            )
        )
        queue = self._case_results.get(fact_sheet.rule_book_id)
        if not queue:
            # Fail loudly: a missing script must never look like a passing check.
            raise EngineError(f"no case result queued for rule book: {fact_sheet.rule_book_id}")
        result = queue.popleft()
        if isinstance(result, Exception):
            raise result
        return result
