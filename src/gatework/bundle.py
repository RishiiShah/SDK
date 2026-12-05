"""Context bundle: the evidence a sufficiency check fetched, numbered so an agent can cite it.

The bundle is what the agent is meant to answer from. Each record gets a short id (``E1``,
``E2``, ...) in the order the engine returned the evidence, so the same verdict always yields the
same ids. An agent cites a field as ``{E1.total}``; :mod:`gatework.citations` fills in the value.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from gatework.evidence import MissingItem, Provenance, Verdict

_MISSING = object()


@dataclass(frozen=True)
class BundleRecord:
    id: str
    source: str
    key: dict[str, Any]
    fields: dict[str, Any]
    provenance: Provenance
    freshness_secs: int
    reference: str  # the engine's digest of the record value

    def lookup(self, path: str) -> Any:
        """The value at a dotted field path, or ``_MISSING`` when the record has no such field."""
        value: Any = self.fields
        for part in path.split("."):
            if not isinstance(value, dict) or part not in value:
                return _MISSING
            value = value[part]
        return value


@dataclass(frozen=True)
class Bundle:
    records: tuple[BundleRecord, ...] = ()
    missing: tuple[MissingItem, ...] = ()

    @classmethod
    def from_verdict(cls, verdict: Verdict) -> Bundle:
        records = tuple(
            BundleRecord(
                id=f"E{index}",
                source=item.source,
                key=dict(item.key),
                fields=dict(item.value),
                provenance=item.provenance,
                freshness_secs=item.freshness_secs,
                reference=item.reference,
            )
            for index, item in enumerate(verdict.evidence, start=1)
        )
        return cls(records, verdict.missing)

    def record(self, record_id: str) -> BundleRecord | None:
        return next((r for r in self.records if r.id == record_id), None)

    def render(self) -> str:
        """Plain text for a prompt: every record with its id and fields, then what is missing."""
        lines = ["Evidence (cite a field as {E1.field}; do not type values yourself):"]
        for r in self.records:
            note = " (inferred: do not cite)" if r.provenance is Provenance.INFERRED else ""
            fields = json.dumps(r.fields, sort_keys=True, ensure_ascii=False, default=str)
            lines.append(f"{r.id} {r.source} {json.dumps(r.key, sort_keys=True)}{note}: {fields}")
        if not self.records:
            lines.append("(none)")
        if self.missing:
            lines.append("Not available (say you could not confirm these):")
            lines.extend(f"- {m}" for m in self.missing)
        return "\n".join(lines)
