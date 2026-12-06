"""Evidence types and the engine client Protocol.

Every engine implementation (in-memory, gRPC, later in-process) satisfies :class:`EngineClient`,
so workflow code does not change between modes (Requirement 7.2).
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Literal, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Sequence

    from gatework.case import Action, CaseResult, Claim, FactSheet, Lookup


class Provenance(str, Enum):
    EXTRACTED = "extracted"  # deterministic read from a system of record
    INFERRED = "inferred"  # LLM or fuzzy match; never passes or blocks


class ReadMode(str, Enum):
    CACHED = "cached"  # may serve a cached observation
    AUTHORITATIVE = "authoritative"  # must read the system of record now


Verification = Literal["legacy", "strict"]


def value_digest(value: Any) -> str:
    """``sha256:<hex>`` over compact, key-sorted JSON; the engine computes the same digest.

    It identifies the exact value a check judged. It does not make that value retrievable from
    the source, so a trace keeps the value itself next to it.
    """
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


@dataclass(frozen=True)
class EvidenceItem:
    source: str
    key: dict[str, Any]
    value: dict[str, Any]
    provenance: Provenance = Provenance.EXTRACTED
    freshness_secs: int = 0
    quality: float = 1.0
    normalizations: tuple[str, ...] = ()
    read_mode: ReadMode = ReadMode.CACHED
    reference: str = ""

    def to_trace(self, *, audit: bool = False) -> dict[str, Any]:
        """A copy for the trace. ``audit`` adds the read mode and digest (protected post-checks);
        without it the legacy shape is unchanged."""
        record = {
            "source": self.source,
            "key": deepcopy(self.key),
            "value": deepcopy(self.value),
            "provenance": self.provenance.value,
            "freshness_secs": self.freshness_secs,
            "quality": self.quality,
            "normalizations": list(self.normalizations),
        }
        if audit:
            record["read_mode"] = self.read_mode.value
            record["digest"] = self.reference
        return record


@dataclass(frozen=True)
class MissingItem:
    source: str
    reason: str

    def __str__(self) -> str:
        return f"{self.source}: {self.reason}"


@dataclass(frozen=True)
class Verdict:
    status: Literal["sufficient", "insufficient"]
    rubric_id: str
    rubric_version: str
    missing: tuple[MissingItem, ...] = ()
    blocking: bool = False  # only certified rubrics decided on extracted evidence block
    evidence: tuple[EvidenceItem, ...] = ()
    # Failing warn checks and gaps in corroborating sources. They never change the status.
    warnings: tuple[MissingItem, ...] = ()

    @property
    def rubric_ref(self) -> str:
        return f"{self.rubric_id}@{self.rubric_version}"


@dataclass(frozen=True)
class OutputVerdict:
    """The engine's judgement of a model output against the rubric's `outputs` checks."""

    decision: Literal["pass", "block", "escalate"]
    rubric_id: str
    rubric_version: str
    reason: str = ""
    check: str = ""
    blocking: bool = False  # only certified rubrics enforce
    missing: tuple[MissingItem, ...] = ()
    warnings: tuple[MissingItem, ...] = ()  # the sufficiency warnings; never change the decision
    verification: Verification = "legacy"
    evidence: tuple[EvidenceItem, ...] = ()

    @property
    def rubric_ref(self) -> str:
        return f"{self.rubric_id}@{self.rubric_version}"


class EngineError(Exception):
    """Base class for engine failures."""


class UnknownRubricError(EngineError):
    """The requested rubric does not exist. This is an error, not an insufficient verdict."""


class UnknownSourceError(EngineError):
    """The evidence source is not registered. A typo must not look like 'record not found'."""


class UnsupportedApiVersionError(EngineError):
    """Client and engine disagree on the contract version."""


class UnsupportedCapabilityError(EngineError):
    """The engine cannot do what was requested (e.g. strict verification). Callers fail closed."""


class EngineUnavailableError(EngineError):
    """The engine could not be reached. Callers fail closed (escalate), never pass."""


@runtime_checkable
class EngineClient(Protocol):
    def check_sufficiency(self, rubric_ref: str, context: dict[str, Any]) -> Verdict: ...

    def evaluate_output(
        self,
        rubric_ref: str,
        context: dict[str, Any],
        output: dict[str, Any],
        *,
        verification: Verification = "legacy",
    ) -> OutputVerdict: ...

    def get(self, source: str, **key: Any) -> dict[str, Any] | None: ...

    def exists(self, source: str, **key: Any) -> bool: ...


@runtime_checkable
class StrictEngineClient(EngineClient, Protocol):
    """An engine that can read a record from the system of record, bypassing any cache."""

    def read(self, source: str, key: dict[str, Any], *, mode: ReadMode) -> EvidenceItem | None: ...


@runtime_checkable
class CaseEngineClient(EngineClient, Protocol):
    """An engine with the fact sheet and case check calls (phase 1 contract).

    A separate protocol so engines without these calls still satisfy :class:`EngineClient`.
    """

    def build_fact_sheet(
        self,
        tenant: str,
        rule_book_ref: str,
        context: dict[str, Any],
        as_of_unix_ms: int = 0,
    ) -> FactSheet: ...

    def check_case(
        self,
        tenant: str,
        fact_sheet: FactSheet,
        reply_text: str,
        lookups: Sequence[Lookup],
        actions: Sequence[Action],
        claims: Sequence[Claim] = (),
        attempt: int = 1,
    ) -> CaseResult: ...


class RecordingEngine:
    """Wraps an engine and records every evidence read so it can go into the trace."""

    def __init__(self, inner: EngineClient, *, read_mode: ReadMode = ReadMode.CACHED) -> None:
        self._inner = inner
        self._read_mode = read_mode
        self.reads: list[dict[str, Any]] = []

    def reset(self) -> None:
        self.reads = []

    def check_sufficiency(self, rubric_ref: str, context: dict[str, Any]) -> Verdict:
        return self._inner.check_sufficiency(rubric_ref, context)

    def evaluate_output(
        self,
        rubric_ref: str,
        context: dict[str, Any],
        output: dict[str, Any],
        *,
        verification: Verification = "legacy",
    ) -> OutputVerdict:
        if verification == "legacy":  # keeps inner engines that predate the argument working
            return self._inner.evaluate_output(rubric_ref, context, output)
        return self._inner.evaluate_output(rubric_ref, context, output, verification=verification)

    def _read(self, source: str, key: dict[str, Any]) -> EvidenceItem | None:
        if self._read_mode is ReadMode.CACHED:
            return None
        if not isinstance(self._inner, StrictEngineClient):
            raise UnsupportedCapabilityError(
                f"{type(self._inner).__name__} cannot do authoritative reads"
            )
        return self._inner.read(source, key, mode=ReadMode.AUTHORITATIVE)

    def get(self, source: str, **key: Any) -> dict[str, Any] | None:
        if self._read_mode is ReadMode.CACHED:
            value = self._inner.get(source, **key)
        else:
            item = self._read(source, key)
            value = None if item is None else dict(item.value)
        self.reads.append(
            {
                "op": "get",
                "source": source,
                "key": deepcopy(key),
                "found": value is not None,
                "value": deepcopy(value),
                "read_mode": self._read_mode.value,
            }
        )
        return value

    def exists(self, source: str, **key: Any) -> bool:
        if self._read_mode is ReadMode.CACHED:
            found = self._inner.exists(source, **key)
        else:
            found = self._read(source, key) is not None
        self.reads.append(
            {
                "op": "exists",
                "source": source,
                "key": key,
                "found": found,
                "read_mode": self._read_mode.value,
            }
        )
        return found


def Engine(url: str, **options: Any) -> EngineClient:  # noqa: N802
    """Connect to a running engine, e.g. ``Engine(url="grpc://localhost:7400")``.

    Options are passed to :class:`gatework.engines.grpc.GrpcEngine` (``tenant``, ``timeout``).
    """
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if parsed.scheme != "grpc" or not parsed.hostname or parsed.port is None:
        raise ValueError(f"engine url must look like grpc://host:port, got {url!r}")
    from gatework.engines.grpc import GrpcEngine

    return GrpcEngine(f"{parsed.hostname}:{parsed.port}", **options)
