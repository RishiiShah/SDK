"""In-memory engine for tests, demos and local development.

Mirrors the real engine's semantics: missing, stale and conflicting evidence are
``insufficient`` (Requirements 3.4, 3.5); only certified rubrics are blocking (3.6).
It is deterministic and makes no network or model calls.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from gatework.evidence import (
    EvidenceItem,
    MissingItem,
    UnknownRubricError,
    UnknownSourceError,
    Verdict,
)

__all__ = ["InMemoryEngine", "Requirement", "UnknownRubricError", "UnknownSourceError"]


@dataclass(frozen=True)
class Requirement:
    """One piece of evidence a rubric needs. Key values may use ``{context_var}`` templates."""

    source: str
    key: dict[str, str]
    max_age_secs: int | None = None


@dataclass
class _Rubric:
    requires: tuple[Requirement, ...]
    certified: bool


@dataclass
class _Source:
    records: list[dict[str, Any]]
    freshness_secs: int


class InMemoryEngine:
    def __init__(self) -> None:
        self._sources: dict[str, _Source] = {}
        self._rubrics: dict[str, _Rubric] = {}

    def add_source(
        self, name: str, records: Iterable[dict[str, Any]], *, freshness_secs: int = 0
    ) -> None:
        self._sources[name] = _Source([dict(r) for r in records], freshness_secs)

    def add_rubric(
        self, ref: str, requires: Iterable[Requirement], *, certified: bool = True
    ) -> None:
        self._rubrics[ref] = _Rubric(tuple(requires), certified)

    # --- EngineClient ---------------------------------------------------------------

    def get(self, source: str, **key: Any) -> dict[str, Any] | None:
        matches = self._match(source, key)
        return dict(matches[0]) if matches else None

    def exists(self, source: str, **key: Any) -> bool:
        return bool(self._match(source, key))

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

            found.append(EvidenceItem(req.source, key, dict(matches[0]), freshness_secs=age))

        return Verdict(
            status="insufficient" if missing else "sufficient",
            rubric_id=rubric_id,
            rubric_version=version,
            missing=tuple(missing),
            blocking=rubric.certified,
            evidence=tuple(found),
        )

    # --- internals ------------------------------------------------------------------

    def _match(self, source: str, key: dict[str, Any]) -> list[dict[str, Any]]:
        src = self._sources.get(source)
        if src is None:
            raise UnknownSourceError(f"source '{source}' not registered")
        return [r for r in src.records if all(r.get(k) == v for k, v in key.items())]


def _fmt(key: dict[str, Any]) -> str:
    return ", ".join(f"{k}={v}" for k, v in sorted(key.items()))
