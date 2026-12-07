"""Engine client protocol, errors and the small types shared with the case types.

A workflow needs a :class:`CaseEngineClient`: the gRPC client and the scripted in-memory engine
both satisfy it, so workflow code does not change between modes.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Sequence

    from gatework.case import Action, CaseResult, Claim, FactSheet, Lookup
    from gatework.engines.grpc import GrpcEngine


class Provenance(str, Enum):
    EXTRACTED = "extracted"  # deterministic read from a system of record
    INFERRED = "inferred"  # LLM or fuzzy match; never passes or blocks


@dataclass(frozen=True)
class MissingItem:
    source: str
    reason: str

    def __str__(self) -> str:
        return f"{self.source}: {self.reason}"


class EngineError(Exception):
    """Base class for engine failures."""


class UnknownRubricError(EngineError):
    """The requested rubric does not exist. This is an error, not an insufficient verdict."""


class UnsupportedApiVersionError(EngineError):
    """Client and engine disagree on the contract version."""


class EngineUnavailableError(EngineError):
    """The engine could not be reached. Callers fail closed (escalate), never pass."""


@runtime_checkable
class CaseEngineClient(Protocol):
    """An engine with the fact sheet and case check calls, which a :class:`~gatework.Workflow`
    needs."""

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


def Engine(url: str, **options: Any) -> GrpcEngine:  # noqa: N802
    """Connect to a running engine, e.g. ``Engine(url="grpc://localhost:7400")``.

    Options are passed to :class:`gatework.engines.grpc.GrpcEngine` (``tenant``, ``timeout``).
    """
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if parsed.scheme != "grpc" or not parsed.hostname or parsed.port is None:
        raise ValueError(f"engine url must look like grpc://host:port, got {url!r}")
    from gatework.engines.grpc import GrpcEngine

    return GrpcEngine(f"{parsed.hostname}:{parsed.port}", **options)
