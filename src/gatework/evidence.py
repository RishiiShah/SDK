"""Evidence types and the engine client Protocol.

Every engine implementation (in-memory, gRPC, later in-process) satisfies :class:`EngineClient`,
so workflow code does not change between modes (Requirement 7.2).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Literal, Protocol, runtime_checkable


class Provenance(str, Enum):
    EXTRACTED = "extracted"  # deterministic read from a system of record
    INFERRED = "inferred"  # LLM or fuzzy match; never passes or blocks


@dataclass(frozen=True)
class EvidenceItem:
    source: str
    key: dict[str, Any]
    value: dict[str, Any]
    provenance: Provenance = Provenance.EXTRACTED
    freshness_secs: int = 0
    quality: float = 1.0
    normalizations: tuple[str, ...] = ()

    def to_trace(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "key": self.key,
            "provenance": self.provenance.value,
            "freshness_secs": self.freshness_secs,
            "quality": self.quality,
            "normalizations": list(self.normalizations),
        }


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


class EngineUnavailableError(EngineError):
    """The engine could not be reached. Callers fail closed (escalate), never pass."""


@runtime_checkable
class EngineClient(Protocol):
    def check_sufficiency(self, rubric_ref: str, context: dict[str, Any]) -> Verdict: ...

    def evaluate_output(
        self, rubric_ref: str, context: dict[str, Any], output: dict[str, Any]
    ) -> OutputVerdict: ...

    def get(self, source: str, **key: Any) -> dict[str, Any] | None: ...

    def exists(self, source: str, **key: Any) -> bool: ...


class RecordingEngine:
    """Wraps an engine and records every evidence read so it can go into the trace."""

    def __init__(self, inner: EngineClient) -> None:
        self._inner = inner
        self.reads: list[dict[str, Any]] = []

    def reset(self) -> None:
        self.reads = []

    def check_sufficiency(self, rubric_ref: str, context: dict[str, Any]) -> Verdict:
        return self._inner.check_sufficiency(rubric_ref, context)

    def evaluate_output(
        self, rubric_ref: str, context: dict[str, Any], output: dict[str, Any]
    ) -> OutputVerdict:
        return self._inner.evaluate_output(rubric_ref, context, output)

    def get(self, source: str, **key: Any) -> dict[str, Any] | None:
        value = self._inner.get(source, **key)
        self.reads.append({"op": "get", "source": source, "key": key, "found": value is not None})
        return value

    def exists(self, source: str, **key: Any) -> bool:
        found = self._inner.exists(source, **key)
        self.reads.append({"op": "exists", "source": source, "key": key, "found": found})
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
