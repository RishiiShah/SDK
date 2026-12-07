"""Fact sheet and case check types (phase 1 contract, ADR 014).

Frozen mirrors of the ``BuildFactSheet`` and ``CheckCase`` proto messages. Engine replies keep
their JSON fields as the exact text the engine sent (``value_json``, ``key_json``, ...), with
parsed views as properties: the engine seals the fact sheet, so a sheet must go back to
``CheckCase`` byte for byte, and re-encoding parsed JSON could change it. Requests the caller
builds (``Lookup``, ``Action``, ``Claim``) take plain Python values instead.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from google.protobuf import json_format

from gatework._proto.gatework.v1 import engine_pb2 as pb
from gatework.evidence import MissingItem, Provenance

__all__ = [
    "Action",
    "CaseResult",
    "Claim",
    "Fact",
    "FactSheet",
    "ItemKind",
    "ItemResult",
    "ItemStatus",
    "Lookup",
    "MissingItem",
    "Outcome",
    "RuleNote",
]


class ItemKind(str, Enum):
    UNSPECIFIED = "unspecified"
    FACT = "fact"
    ACTION = "action"
    CLAIM = "claim"
    DECISION = "decision"


class ItemStatus(str, Enum):
    # Unspecified is never read as ok.
    UNSPECIFIED = "unspecified"
    OK = "ok"
    WRONG_VALUE = "wrong_value"
    WRONG_MEANING = "wrong_meaning"
    MADE_UP = "made_up"
    BREAKS_RULE = "breaks_rule"
    UNSURE = "unsure"


class Outcome(str, Enum):
    # Unspecified is never read as send.
    UNSPECIFIED = "unspecified"
    SEND = "send"
    RETRY = "retry"
    BLOCK = "block"
    PERSON = "person"


_KINDS = {k: getattr(pb, f"ITEM_KIND_{k.name}") for k in ItemKind}
_STATUSES = {s: getattr(pb, f"ITEM_STATUS_{s.name}") for s in ItemStatus}
_OUTCOMES = {o: getattr(pb, f"OUTCOME_{o.name}") for o in Outcome}
_PROVENANCES = {
    Provenance.EXTRACTED: pb.PROVENANCE_EXTRACTED,
    Provenance.INFERRED: pb.PROVENANCE_INFERRED,
}


def _from_pb_enum(table: dict[Any, int], value: int, unknown: Any) -> Any:
    # A value this SDK does not know (a newer engine) reads as unspecified, never as a pass.
    return next((k for k, v in table.items() if v == value), unknown)


def _dumps(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _loads(text: str) -> Any:
    return json.loads(text) if text else None


def _to_record(message: Any) -> dict[str, Any]:
    # Proto JSON keeps every field exactly (JSON text fields stay text), so a recorded sheet
    # rebuilds byte for byte and its seal still holds on replay.
    record: dict[str, Any] = json_format.MessageToDict(message, preserving_proto_field_name=True)
    return record


def _from_record(record: dict[str, Any], message: Any) -> Any:
    return json_format.ParseDict(record, message)


@dataclass(frozen=True)
class Fact:
    id: str
    name: str
    meaning: str = ""
    type: str = ""
    unit: str = ""
    value_json: str = "null"
    source: str = ""
    key_json: str = ""
    age_secs: int = 0
    provenance: Provenance = Provenance.EXTRACTED
    unsure: bool = False
    unsure_reason: str = ""
    derived: bool = False

    @property
    def value(self) -> Any:
        return _loads(self.value_json)

    @property
    def key(self) -> Any:
        return _loads(self.key_json)

    def to_proto(self) -> Any:
        return pb.Fact(
            id=self.id,
            name=self.name,
            meaning=self.meaning,
            type=self.type,
            unit=self.unit,
            value_json=self.value_json,
            source=self.source,
            key_json=self.key_json,
            age_secs=self.age_secs,
            provenance=_PROVENANCES[self.provenance],
            unsure=self.unsure,
            unsure_reason=self.unsure_reason,
            derived=self.derived,
        )

    @classmethod
    def from_proto(cls, m: Any) -> Fact:
        return cls(
            id=m.id,
            name=m.name,
            meaning=m.meaning,
            type=m.type,
            unit=m.unit,
            value_json=m.value_json,
            source=m.source,
            key_json=m.key_json,
            age_secs=m.age_secs,
            # Unspecified provenance is never trusted enough to block (same rule as evidence).
            provenance=Provenance.EXTRACTED
            if m.provenance == pb.PROVENANCE_EXTRACTED
            else Provenance.INFERRED,
            unsure=m.unsure,
            unsure_reason=m.unsure_reason,
            derived=m.derived,
        )


@dataclass(frozen=True)
class RuleNote:
    """A rule from the rule book that applies to this case (proto ``RuleSummary``)."""

    id: str
    reason: str = ""
    applies_to: str = ""


@dataclass(frozen=True)
class FactSheet:
    case_id: str
    facts: tuple[Fact, ...] = ()
    missing: tuple[MissingItem, ...] = ()
    rules: tuple[RuleNote, ...] = ()
    sufficient: bool = False
    data_map_id: str = ""
    data_map_version: str = ""
    rule_book_id: str = ""
    rule_book_version: str = ""
    as_of_unix_ms: int = 0
    seal: str = ""
    rendered: str = ""
    api_version: str = "1"

    def to_proto(self) -> Any:
        return pb.FactSheet(
            api_version=self.api_version,
            case_id=self.case_id,
            facts=[f.to_proto() for f in self.facts],
            missing=[pb.MissingItem(source=m.source, reason=m.reason) for m in self.missing],
            rules=[
                pb.RuleSummary(id=r.id, reason=r.reason, applies_to=r.applies_to)
                for r in self.rules
            ],
            sufficient=self.sufficient,
            data_map_id=self.data_map_id,
            data_map_version=self.data_map_version,
            rule_book_id=self.rule_book_id,
            rule_book_version=self.rule_book_version,
            as_of_unix_ms=self.as_of_unix_ms,
            seal=self.seal,
            rendered=self.rendered,
        )

    def to_record(self) -> dict[str, Any]:
        """The sheet as exact JSON for a case record."""
        return _to_record(self.to_proto())

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> FactSheet:
        return cls.from_proto(_from_record(record, pb.FactSheet()))

    @classmethod
    def from_proto(cls, m: Any) -> FactSheet:
        return cls(
            api_version=m.api_version,
            case_id=m.case_id,
            facts=tuple(Fact.from_proto(f) for f in m.facts),
            missing=tuple(MissingItem(i.source, i.reason) for i in m.missing),
            rules=tuple(RuleNote(r.id, r.reason, r.applies_to) for r in m.rules),
            sufficient=m.sufficient,
            data_map_id=m.data_map_id,
            data_map_version=m.data_map_version,
            rule_book_id=m.rule_book_id,
            rule_book_version=m.rule_book_version,
            as_of_unix_ms=m.as_of_unix_ms,
            seal=m.seal,
            rendered=m.rendered,
        )


@dataclass(frozen=True)
class Lookup:
    """A read the agent made, as seen by the tool wrapper."""

    tool: str
    args: Any = field(default_factory=dict)
    result: Any = None

    def to_proto(self) -> Any:
        return pb.Lookup(
            tool=self.tool, args_json=_dumps(self.args), result_json=_dumps(self.result)
        )


@dataclass(frozen=True)
class Action:
    """A tool call the agent wants to make; held until the check decides."""

    id: str
    tool: str
    args: Any = field(default_factory=dict)

    def to_proto(self) -> Any:
        return pb.Action(id=self.id, tool=self.tool, args_json=_dumps(self.args))


@dataclass(frozen=True)
class Claim:
    """Strict mode only: a claim the agent ties to a fact number."""

    type: str
    fact_id: str
    value: Any = None

    def to_proto(self) -> Any:
        return pb.Claim(type=self.type, fact_id=self.fact_id, value_json=_dumps(self.value))


@dataclass(frozen=True)
class ItemResult:
    kind: ItemKind
    status: ItemStatus
    text: str = ""
    #: Unicode code point offsets into the reply text, end exclusive; both 0 when the item has no
    #: place in the reply.
    span_start: int = 0
    span_end: int = 0
    fact_id: str = ""
    rule_id: str = ""
    expected_json: str = ""
    found_json: str = ""
    reason: str = ""

    @property
    def expected(self) -> Any:
        """The expected value, or None when the engine sent none."""
        return _loads(self.expected_json)

    @property
    def found(self) -> Any:
        """The value found in the reply, or None when the engine sent none."""
        return _loads(self.found_json)

    def to_proto(self) -> Any:
        return pb.ItemResult(
            kind=_KINDS[self.kind],
            text=self.text,
            span_start=self.span_start,
            span_end=self.span_end,
            status=_STATUSES[self.status],
            fact_id=self.fact_id,
            rule_id=self.rule_id,
            expected_json=self.expected_json,
            found_json=self.found_json,
            reason=self.reason,
        )

    @classmethod
    def from_proto(cls, m: Any) -> ItemResult:
        return cls(
            kind=_from_pb_enum(_KINDS, m.kind, ItemKind.UNSPECIFIED),
            status=_from_pb_enum(_STATUSES, m.status, ItemStatus.UNSPECIFIED),
            text=m.text,
            span_start=m.span_start,
            span_end=m.span_end,
            fact_id=m.fact_id,
            rule_id=m.rule_id,
            expected_json=m.expected_json,
            found_json=m.found_json,
            reason=m.reason,
        )


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    outcome: Outcome
    #: The outcome outside watch mode; equals ``outcome`` when watch is off.
    would_outcome: Outcome = Outcome.UNSPECIFIED
    items: tuple[ItemResult, ...] = ()
    unchecked_share: float = 0.0
    watch: bool = False
    reason: str = ""
    data_map_version: str = ""
    rule_book_version: str = ""
    as_of_unix_ms: int = 0
    api_version: str = "1"

    def to_proto(self) -> Any:
        return pb.CaseResult(
            api_version=self.api_version,
            case_id=self.case_id,
            items=[i.to_proto() for i in self.items],
            unchecked_share=self.unchecked_share,
            outcome=_OUTCOMES[self.outcome],
            would_outcome=_OUTCOMES[self.would_outcome],
            watch=self.watch,
            reason=self.reason,
            data_map_version=self.data_map_version,
            rule_book_version=self.rule_book_version,
            as_of_unix_ms=self.as_of_unix_ms,
        )

    def to_record(self) -> dict[str, Any]:
        """The result as exact JSON for a case record."""
        return _to_record(self.to_proto())

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> CaseResult:
        return cls.from_proto(_from_record(record, pb.CaseResult()))

    @classmethod
    def from_proto(cls, m: Any) -> CaseResult:
        return cls(
            api_version=m.api_version,
            case_id=m.case_id,
            items=tuple(ItemResult.from_proto(i) for i in m.items),
            unchecked_share=m.unchecked_share,
            outcome=_from_pb_enum(_OUTCOMES, m.outcome, Outcome.UNSPECIFIED),
            would_outcome=_from_pb_enum(_OUTCOMES, m.would_outcome, Outcome.UNSPECIFIED),
            watch=m.watch,
            reason=m.reason,
            data_map_version=m.data_map_version,
            rule_book_version=m.rule_book_version,
            as_of_unix_ms=m.as_of_unix_ms,
        )
