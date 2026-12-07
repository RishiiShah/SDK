"""In-process engine: the Rust engine as a compiled Python extension (local mode).

It implements the old rubric calls (:class:`gatework.evidence.EngineClient`) only, not the case
calls a :class:`~gatework.Workflow` needs; it goes in phase 4 of the reset plan. The extension
(``gatework-engine``) is a separate, licensed wheel, so this SDK imports it lazily and explains
what is missing if it is not installed.

This mode serves fixture data held in memory, with the same verdict logic as the server. Database
adapters run in the server (``adapters-rubrics``); use :class:`~gatework.engines.grpc.GrpcEngine`
for real systems of record.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from gatework.evidence import (
    EvidenceItem,
    MissingItem,
    OutputVerdict,
    Provenance,
    ReadMode,
    UnknownRubricError,
    UnknownSourceError,
    UnsupportedCapabilityError,
    Verdict,
    Verification,
    value_digest,
)

_INSTALL_HINT = (
    "the in-process engine needs the compiled 'gatework-engine' wheel (a separate, licensed "
    "package); install it, or use Engine(url='grpc://...') to talk to a running engine"
)


@dataclass(frozen=True)
class Requirement:
    """One piece of evidence a rubric needs. Key values may use ``{context_var}`` templates."""

    source: str
    key: dict[str, str]
    max_age_secs: int | None = None
    #: Top-level record keys the rubric may read; key fields are always kept. ``None`` keeps the
    #: whole record.
    fields: tuple[str, ...] | None = None


@dataclass(frozen=True)
class OutputRule:
    """A rubric output check: CEL over `output` and `evidence` (records keyed by source)."""

    check: str
    on_fail: Literal["block", "escalate"]
    reason: str


def _yaml_scalar(text: str) -> str:
    return json.dumps(text)  # JSON strings are valid YAML double-quoted scalars


class InProcessEngine:
    def __init__(self, clock: Callable[[], int] | None = None) -> None:
        try:
            import gatework_engine
        except ImportError as exc:
            raise ImportError(_INSTALL_HINT) from exc
        self._native = gatework_engine.NativeEngine()
        self._errors = gatework_engine
        self._clock = clock or (lambda: int(time.time()))
        #: user-facing reference ("refund-rubric@v3") -> (native reference, user-facing version)
        self._aliases: dict[str, tuple[str, str]] = {}

    # --- setup (same shape as InMemoryEngine) -----------------------------------------------

    def add_source(
        self,
        name: str,
        records: Iterable[dict[str, Any]],
        *,
        freshness_secs: int = 0,
        provenance: str = "extracted",
        quality: float = 1.0,
        normalizations: Sequence[tuple[str, str]] = (),
    ) -> None:
        """Register fixture records. They count as observed ``freshness_secs`` before now, and
        grow older as the clock advances."""
        observed_at = self._clock() - freshness_secs
        payload = [
            {
                "provenance": provenance,
                "observed_at": observed_at,
                "quality": quality,
                "normalizations": [{"path": p, "description": d} for p, d in normalizations],
                "value": record,
            }
            for record in records
        ]
        self._native.add_source(name, json.dumps(payload))

    def add_rubric(
        self,
        ref: str,
        requires: Iterable[Requirement],
        *,
        certified: bool = True,
        outputs: Iterable[OutputRule] = (),
    ) -> None:
        rubric_id, _, label = ref.partition("@")
        lines = [f"id: {rubric_id}", "requires:"]
        for req in requires:
            lines.append(f"  - source: {_yaml_scalar(req.source)}")
            lines.append("    key:")
            lines.extend(f"      {_yaml_scalar(k)}: {_yaml_scalar(v)}" for k, v in req.key.items())
            if req.max_age_secs is not None:
                lines.append(f"    max_age_secs: {req.max_age_secs}")
            if req.fields is not None:
                lines.append("    fields:")
                lines.extend(f"      - {_yaml_scalar(f)}" for f in req.fields)
        rules = list(outputs)
        if rules:
            lines.append("outputs:")
            for rule in rules:
                lines.append(f"  - check: {_yaml_scalar(rule.check)}")
                lines.append(f"    on_fail: {rule.on_fail}")
                lines.append(f"    reason: {_yaml_scalar(rule.reason)}")
        native_ref = self._native.add_rubric(
            "\n".join(lines) + "\n", "certified" if certified else "draft"
        )
        self._aliases[ref] = (native_ref, label or native_ref.partition("@")[2])

    # --- EngineClient -----------------------------------------------------------------------

    def check_sufficiency(self, rubric_ref: str, context: dict[str, Any]) -> Verdict:
        native_ref, version = self._aliases.get(rubric_ref, (rubric_ref, ""))
        now = self._clock()
        try:
            raw = json.loads(self._native.check(native_ref, json.dumps(context), now))
        except self._errors.UnknownRubric as exc:
            raise UnknownRubricError(str(exc)) from exc
        return Verdict(
            status=raw["status"],
            rubric_id=raw["rubric_id"],
            rubric_version=version or raw["rubric_version"],
            missing=tuple(MissingItem(m["source"], m["reason"]) for m in raw["missing"]),
            warnings=tuple(MissingItem(m["source"], m["reason"]) for m in raw.get("warnings", [])),
            blocking=raw["blocking"],
            evidence=tuple(_evidence(item, now) for item in raw["evidence"]),
        )

    def evaluate_output(
        self,
        rubric_ref: str,
        context: dict[str, Any],
        output: dict[str, Any],
        *,
        verification: Verification = "legacy",
    ) -> OutputVerdict:
        native_ref, version = self._aliases.get(rubric_ref, (rubric_ref, ""))
        args = (native_ref, json.dumps(context), json.dumps(output), self._clock())
        try:
            if verification == "legacy":
                raw = json.loads(self._native.evaluate(*args))
            else:
                # Older wheels lack the argument; TypeError maps to unsupported, no downgrade.
                raw = json.loads(self._native.evaluate(*args, verification=verification))
        except self._errors.UnknownRubric as exc:
            raise UnknownRubricError(str(exc)) from exc
        except TypeError as exc:
            raise UnsupportedCapabilityError(
                f"the installed gatework-engine does not support verification={verification!r}"
            ) from exc
        return OutputVerdict(
            decision=raw["decision"],
            rubric_id=raw["rubric_id"],
            rubric_version=version or raw["rubric_version"],
            reason=raw["reason"],
            check=raw["check"],
            blocking=raw["blocking"],
            missing=tuple(MissingItem(m["source"], m["reason"]) for m in raw["missing"]),
            warnings=tuple(MissingItem(m["source"], m["reason"]) for m in raw.get("warnings", [])),
            # The verdict's own field, not the request: an engine that ran legacy must say so.
            verification=raw.get("verification", "legacy"),
            evidence=tuple(_evidence(item, self._clock()) for item in raw.get("evidence", [])),
        )

    def get(self, source: str, **key: Any) -> dict[str, Any] | None:
        try:
            found = self._native.get(source, json.dumps(key))
        except self._errors.UnknownSource as exc:
            raise UnknownSourceError(str(exc)) from exc
        return None if found is None else dict(json.loads(found))

    def read(self, source: str, key: dict[str, Any], *, mode: ReadMode) -> EvidenceItem | None:
        native_read = getattr(self._native, "read", None)
        if native_read is None:  # an older wheel: fail closed rather than serve cached reads
            raise UnsupportedCapabilityError(
                f"the installed gatework-engine cannot do mode={mode.value!r} reads"
            )
        try:
            found = native_read(source, json.dumps(key), mode.value)
        except self._errors.UnknownSource as exc:
            raise UnknownSourceError(str(exc)) from exc
        if found is None:
            return None
        e = json.loads(found)
        served = ReadMode(e["read_mode"])
        if served is not mode:
            raise UnsupportedCapabilityError(f"asked for a {mode.value} read, got {served.value}")
        return EvidenceItem(
            source=e["source"],
            key=dict(key),
            value=e["value"],
            provenance=Provenance(e["provenance"]),
            freshness_secs=max(self._clock() - e["observed_at"], 0),
            quality=e["quality"],
            normalizations=tuple(f"{n['path']}: {n['description']}" for n in e["normalizations"]),
            read_mode=served,
            reference=value_digest(e["value"]),
        )

    def exists(self, source: str, **key: Any) -> bool:
        try:
            return bool(self._native.exists(source, json.dumps(key)))
        except self._errors.UnknownSource as exc:
            raise UnknownSourceError(str(exc)) from exc

    def close(self) -> None:
        """Nothing to release; present so callers can treat every engine alike."""


def _evidence(item: dict[str, Any], now: int) -> EvidenceItem:
    e = item["evidence"]
    return EvidenceItem(
        source=e["source"],
        key=item["key"],
        value=e["value"],
        provenance=Provenance(e["provenance"]),
        freshness_secs=max(now - e["observed_at"], 0),
        quality=e["quality"],
        normalizations=tuple(f"{n['path']}: {n['description']}" for n in e["normalizations"]),
        read_mode=ReadMode(item.get("read_mode", "cached")),
        reference=item.get("digest", ""),
    )
