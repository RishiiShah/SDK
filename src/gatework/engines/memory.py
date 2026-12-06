"""In-memory engine for tests, demos and local development.

Mirrors the real engine's semantics: missing, stale and conflicting evidence are
``insufficient`` (Requirements 3.4, 3.5); only certified rubrics are blocking (3.6).
It is deterministic and makes no network or model calls.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

from gatework.case import Action, CaseResult, Claim, FactSheet, Lookup
from gatework.engines.mini_cel import ExpressionError, evaluate
from gatework.evidence import (
    EngineError,
    EvidenceItem,
    MissingItem,
    OutputVerdict,
    ReadMode,
    UnknownRubricError,
    UnknownSourceError,
    Verdict,
    Verification,
    value_digest,
)

__all__ = [
    "InMemoryEngine",
    "OutputRule",
    "Requirement",
    "UnknownRubricError",
    "UnknownSourceError",
]


@dataclass(frozen=True)
class Requirement:
    """One piece of evidence a rubric needs. Key values may use ``{context_var}`` templates."""

    source: str
    key: dict[str, str]
    max_age_secs: int | None = None
    #: Top-level record keys the rubric may read; key fields are always kept. ``None`` keeps the
    #: whole record (legacy). Matching is literal: ``"address"`` keeps the whole subtree.
    fields: tuple[str, ...] | None = None


@dataclass(frozen=True)
class OutputRule:
    """A rubric output check: CEL over `output` and `evidence` (records keyed by source).

    The in-memory engine supports a strict subset of CEL (see ``mini_cel``); the real engine
    runs full CEL."""

    check: str
    on_fail: Literal["block", "escalate"]
    reason: str


@dataclass
class _Rubric:
    requires: tuple[Requirement, ...]
    certified: bool
    outputs: tuple[OutputRule, ...] = ()


@dataclass
class _Source:
    records: list[dict[str, Any]]
    freshness_secs: int


class InMemoryEngine:
    def __init__(self) -> None:
        self._sources: dict[str, _Source] = {}
        self._rubrics: dict[str, _Rubric] = {}
        # Scripted replies for the fact sheet and case check calls: this engine does not build
        # sheets or check replies itself, tests queue what the real engine would return.
        self._fact_sheets: dict[str, deque[FactSheet]] = {}
        self._case_results: dict[str, deque[CaseResult]] = {}
        #: Every build_fact_sheet and check_case call, as (call name, arguments), in order.
        self.case_calls: list[tuple[str, dict[str, Any]]] = []

    def add_source(
        self, name: str, records: Iterable[dict[str, Any]], *, freshness_secs: int = 0
    ) -> None:
        self._sources[name] = _Source([dict(r) for r in records], freshness_secs)

    def add_rubric(
        self,
        ref: str,
        requires: Iterable[Requirement],
        *,
        certified: bool = True,
        outputs: Iterable[OutputRule] = (),
    ) -> None:
        self._rubrics[ref] = _Rubric(tuple(requires), certified, tuple(outputs))

    def queue_fact_sheet(self, rule_book_ref: str, sheet: FactSheet) -> None:
        """Queue a sheet for ``build_fact_sheet(rule_book_ref)``; each call takes the next one."""
        self._fact_sheets.setdefault(rule_book_ref, deque()).append(sheet)

    def queue_case_result(self, rule_book_id: str, result: CaseResult) -> None:
        """Queue a result for ``check_case`` on a sheet whose ``rule_book_id`` matches; each
        call takes the next one, so retries can be scripted in order."""
        self._case_results.setdefault(rule_book_id, deque()).append(result)

    # --- CaseEngineClient (scripted) -------------------------------------------------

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
        return queue.popleft()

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
        return queue.popleft()

    # --- EngineClient ---------------------------------------------------------------

    def get(self, source: str, **key: Any) -> dict[str, Any] | None:
        matches = self._match(source, key)
        return dict(matches[0]) if matches else None

    def exists(self, source: str, **key: Any) -> bool:
        return bool(self._match(source, key))

    def read(self, source: str, key: dict[str, Any], *, mode: ReadMode) -> EvidenceItem | None:
        # No cache in memory, so every mode reads the same records.
        matches = self._match(source, key)
        if not matches:
            return None
        return EvidenceItem(
            source,
            dict(key),
            dict(matches[0]),
            freshness_secs=self._sources[source].freshness_secs,
            read_mode=mode,
            reference=value_digest(matches[0]),
        )

    def check_sufficiency(self, rubric_ref: str, context: dict[str, Any]) -> Verdict:
        rubric = self._rubrics.get(rubric_ref)
        if rubric is None:
            raise UnknownRubricError(f"unknown rubric: {rubric_ref}")
        rubric_id, _, version = rubric_ref.partition("@")

        missing: list[MissingItem] = []
        found: list[EvidenceItem] = []
        for req in rubric.requires:
            try:
                key = {k: v.format(**context) for k, v in req.key.items()}
            except KeyError as exc:
                missing.append(
                    MissingItem(req.source, f"context variable {exc.args[0]!r} not provided")
                )
                continue

            if req.source not in self._sources:
                missing.append(
                    MissingItem(
                        req.source, f"source unavailable: source '{req.source}' not registered"
                    )
                )
                continue

            matches = self._match(req.source, key)
            if not matches:
                missing.append(MissingItem(req.source, f"no record for {_fmt(key)}"))
                continue
            if any(m != matches[0] for m in matches[1:]):
                missing.append(MissingItem(req.source, f"conflicting records for {_fmt(key)}"))
                continue

            age = self._sources[req.source].freshness_secs
            if req.max_age_secs is not None and age > req.max_age_secs:
                missing.append(
                    MissingItem(req.source, f"stale: {age}s old, limit {req.max_age_secs}s")
                )
                continue

            value = _project(matches[0], req)
            found.append(
                EvidenceItem(
                    req.source, key, value, freshness_secs=age, reference=value_digest(value)
                )
            )

        return Verdict(
            status="insufficient" if missing else "sufficient",
            rubric_id=rubric_id,
            rubric_version=version,
            missing=tuple(missing),
            blocking=rubric.certified,
            evidence=tuple(found),
        )

    def evaluate_output(
        self,
        rubric_ref: str,
        context: dict[str, Any],
        output: dict[str, Any],
        *,
        verification: Verification = "legacy",
    ) -> OutputVerdict:
        verdict = self.check_sufficiency(rubric_ref, context)
        rubric = self._rubrics[rubric_ref]
        # No cache here, so strict evidence is an authoritative read of the same records.
        mode = ReadMode.AUTHORITATIVE if verification == "strict" else ReadMode.CACHED
        base = {
            "rubric_id": verdict.rubric_id,
            "rubric_version": verdict.rubric_version,
            "blocking": rubric.certified,
            "verification": verification,
            "evidence": tuple(replace(e, read_mode=mode) for e in verdict.evidence),
        }
        if verification == "strict" and not (rubric.certified and rubric.outputs):
            # Strict: a pass needs certified output checks; empty or uncertified checks stop here.
            return OutputVerdict(
                "escalate",
                reason="strict verification needs a certified rubric with output checks",
                **base,  # type: ignore[arg-type]
            )
        if not rubric.outputs:
            return OutputVerdict("pass", **base)  # type: ignore[arg-type]
        if verdict.status == "insufficient":
            return OutputVerdict(
                "escalate",
                reason="cannot check the output: the evidence is insufficient",
                missing=verdict.missing,
                **base,  # type: ignore[arg-type]
            )
        evidence = {e.source: e.value for e in verdict.evidence}
        for rule in rubric.outputs:
            try:
                if evaluate(rule.check, {"output": output, "evidence": evidence}):
                    continue
                decision, reason = rule.on_fail, rule.reason
            except ExpressionError as exc:
                decision, reason = "escalate", f"{rule.reason} (the check could not run: {exc})"
            return OutputVerdict(decision, reason=reason, check=rule.check, **base)  # type: ignore[arg-type]
        return OutputVerdict("pass", **base)  # type: ignore[arg-type]

    # --- internals ------------------------------------------------------------------

    def _match(self, source: str, key: dict[str, Any]) -> list[dict[str, Any]]:
        src = self._sources.get(source)
        if src is None:
            raise UnknownSourceError(f"source '{source}' not registered")
        return [r for r in src.records if all(r.get(k) == v for k, v in key.items())]


def _project(record: dict[str, Any], req: Requirement) -> dict[str, Any]:
    if req.fields is None:
        return dict(record)
    kept = set(req.fields) | set(req.key)
    return {k: v for k, v in record.items() if k in kept}


def _fmt(key: dict[str, Any]) -> str:
    return ", ".join(f"{k}={v}" for k, v in sorted(key.items()))
