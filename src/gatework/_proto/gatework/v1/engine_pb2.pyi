from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class Provenance(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    PROVENANCE_UNSPECIFIED: _ClassVar[Provenance]
    PROVENANCE_EXTRACTED: _ClassVar[Provenance]
    PROVENANCE_INFERRED: _ClassVar[Provenance]

class VerdictStatus(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    VERDICT_STATUS_UNSPECIFIED: _ClassVar[VerdictStatus]
    VERDICT_STATUS_SUFFICIENT: _ClassVar[VerdictStatus]
    VERDICT_STATUS_INSUFFICIENT: _ClassVar[VerdictStatus]

class ReadMode(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    READ_MODE_UNSPECIFIED: _ClassVar[ReadMode]
    READ_MODE_CACHED: _ClassVar[ReadMode]
    READ_MODE_AUTHORITATIVE: _ClassVar[ReadMode]

class Verification(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    VERIFICATION_UNSPECIFIED: _ClassVar[Verification]
    VERIFICATION_LEGACY: _ClassVar[Verification]
    VERIFICATION_STRICT: _ClassVar[Verification]

class Decision(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    DECISION_UNSPECIFIED: _ClassVar[Decision]
    DECISION_PASS: _ClassVar[Decision]
    DECISION_BLOCK: _ClassVar[Decision]
    DECISION_ESCALATE: _ClassVar[Decision]

class ItemKind(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    ITEM_KIND_UNSPECIFIED: _ClassVar[ItemKind]
    ITEM_KIND_FACT: _ClassVar[ItemKind]
    ITEM_KIND_ACTION: _ClassVar[ItemKind]
    ITEM_KIND_CLAIM: _ClassVar[ItemKind]
    ITEM_KIND_DECISION: _ClassVar[ItemKind]

class ItemStatus(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    ITEM_STATUS_UNSPECIFIED: _ClassVar[ItemStatus]
    ITEM_STATUS_OK: _ClassVar[ItemStatus]
    ITEM_STATUS_WRONG_VALUE: _ClassVar[ItemStatus]
    ITEM_STATUS_WRONG_MEANING: _ClassVar[ItemStatus]
    ITEM_STATUS_MADE_UP: _ClassVar[ItemStatus]
    ITEM_STATUS_BREAKS_RULE: _ClassVar[ItemStatus]
    ITEM_STATUS_UNSURE: _ClassVar[ItemStatus]

class Outcome(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    OUTCOME_UNSPECIFIED: _ClassVar[Outcome]
    OUTCOME_SEND: _ClassVar[Outcome]
    OUTCOME_RETRY: _ClassVar[Outcome]
    OUTCOME_BLOCK: _ClassVar[Outcome]
    OUTCOME_PERSON: _ClassVar[Outcome]
PROVENANCE_UNSPECIFIED: Provenance
PROVENANCE_EXTRACTED: Provenance
PROVENANCE_INFERRED: Provenance
VERDICT_STATUS_UNSPECIFIED: VerdictStatus
VERDICT_STATUS_SUFFICIENT: VerdictStatus
VERDICT_STATUS_INSUFFICIENT: VerdictStatus
READ_MODE_UNSPECIFIED: ReadMode
READ_MODE_CACHED: ReadMode
READ_MODE_AUTHORITATIVE: ReadMode
VERIFICATION_UNSPECIFIED: Verification
VERIFICATION_LEGACY: Verification
VERIFICATION_STRICT: Verification
DECISION_UNSPECIFIED: Decision
DECISION_PASS: Decision
DECISION_BLOCK: Decision
DECISION_ESCALATE: Decision
ITEM_KIND_UNSPECIFIED: ItemKind
ITEM_KIND_FACT: ItemKind
ITEM_KIND_ACTION: ItemKind
ITEM_KIND_CLAIM: ItemKind
ITEM_KIND_DECISION: ItemKind
ITEM_STATUS_UNSPECIFIED: ItemStatus
ITEM_STATUS_OK: ItemStatus
ITEM_STATUS_WRONG_VALUE: ItemStatus
ITEM_STATUS_WRONG_MEANING: ItemStatus
ITEM_STATUS_MADE_UP: ItemStatus
ITEM_STATUS_BREAKS_RULE: ItemStatus
ITEM_STATUS_UNSURE: ItemStatus
OUTCOME_UNSPECIFIED: Outcome
OUTCOME_SEND: Outcome
OUTCOME_RETRY: Outcome
OUTCOME_BLOCK: Outcome
OUTCOME_PERSON: Outcome

class Normalization(_message.Message):
    __slots__ = ("source", "path", "description")
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    PATH_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    source: str
    path: str
    description: str
    def __init__(self, source: _Optional[str] = ..., path: _Optional[str] = ..., description: _Optional[str] = ...) -> None: ...

class Evidence(_message.Message):
    __slots__ = ("source", "key", "value_json", "provenance", "freshness_secs", "quality", "normalizations", "key_json", "read_mode", "reference")
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    KEY_FIELD_NUMBER: _ClassVar[int]
    VALUE_JSON_FIELD_NUMBER: _ClassVar[int]
    PROVENANCE_FIELD_NUMBER: _ClassVar[int]
    FRESHNESS_SECS_FIELD_NUMBER: _ClassVar[int]
    QUALITY_FIELD_NUMBER: _ClassVar[int]
    NORMALIZATIONS_FIELD_NUMBER: _ClassVar[int]
    KEY_JSON_FIELD_NUMBER: _ClassVar[int]
    READ_MODE_FIELD_NUMBER: _ClassVar[int]
    REFERENCE_FIELD_NUMBER: _ClassVar[int]
    source: str
    key: str
    value_json: str
    provenance: Provenance
    freshness_secs: int
    quality: float
    normalizations: _containers.RepeatedCompositeFieldContainer[Normalization]
    key_json: str
    read_mode: ReadMode
    reference: str
    def __init__(self, source: _Optional[str] = ..., key: _Optional[str] = ..., value_json: _Optional[str] = ..., provenance: _Optional[_Union[Provenance, str]] = ..., freshness_secs: _Optional[int] = ..., quality: _Optional[float] = ..., normalizations: _Optional[_Iterable[_Union[Normalization, _Mapping]]] = ..., key_json: _Optional[str] = ..., read_mode: _Optional[_Union[ReadMode, str]] = ..., reference: _Optional[str] = ...) -> None: ...

class MissingItem(_message.Message):
    __slots__ = ("source", "reason")
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    source: str
    reason: str
    def __init__(self, source: _Optional[str] = ..., reason: _Optional[str] = ...) -> None: ...

class Verdict(_message.Message):
    __slots__ = ("api_version", "status", "missing", "rubric_id", "rubric_version", "blocking", "evidence", "warnings")
    API_VERSION_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    MISSING_FIELD_NUMBER: _ClassVar[int]
    RUBRIC_ID_FIELD_NUMBER: _ClassVar[int]
    RUBRIC_VERSION_FIELD_NUMBER: _ClassVar[int]
    BLOCKING_FIELD_NUMBER: _ClassVar[int]
    EVIDENCE_FIELD_NUMBER: _ClassVar[int]
    WARNINGS_FIELD_NUMBER: _ClassVar[int]
    api_version: str
    status: VerdictStatus
    missing: _containers.RepeatedCompositeFieldContainer[MissingItem]
    rubric_id: str
    rubric_version: str
    blocking: bool
    evidence: _containers.RepeatedCompositeFieldContainer[Evidence]
    warnings: _containers.RepeatedCompositeFieldContainer[MissingItem]
    def __init__(self, api_version: _Optional[str] = ..., status: _Optional[_Union[VerdictStatus, str]] = ..., missing: _Optional[_Iterable[_Union[MissingItem, _Mapping]]] = ..., rubric_id: _Optional[str] = ..., rubric_version: _Optional[str] = ..., blocking: _Optional[bool] = ..., evidence: _Optional[_Iterable[_Union[Evidence, _Mapping]]] = ..., warnings: _Optional[_Iterable[_Union[MissingItem, _Mapping]]] = ...) -> None: ...

class CheckRequest(_message.Message):
    __slots__ = ("api_version", "tenant", "rubric_ref", "context_json")
    API_VERSION_FIELD_NUMBER: _ClassVar[int]
    TENANT_FIELD_NUMBER: _ClassVar[int]
    RUBRIC_REF_FIELD_NUMBER: _ClassVar[int]
    CONTEXT_JSON_FIELD_NUMBER: _ClassVar[int]
    api_version: str
    tenant: str
    rubric_ref: str
    context_json: str
    def __init__(self, api_version: _Optional[str] = ..., tenant: _Optional[str] = ..., rubric_ref: _Optional[str] = ..., context_json: _Optional[str] = ...) -> None: ...

class EvidenceRequest(_message.Message):
    __slots__ = ("api_version", "tenant", "source", "key_json", "read_mode")
    API_VERSION_FIELD_NUMBER: _ClassVar[int]
    TENANT_FIELD_NUMBER: _ClassVar[int]
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    KEY_JSON_FIELD_NUMBER: _ClassVar[int]
    READ_MODE_FIELD_NUMBER: _ClassVar[int]
    api_version: str
    tenant: str
    source: str
    key_json: str
    read_mode: ReadMode
    def __init__(self, api_version: _Optional[str] = ..., tenant: _Optional[str] = ..., source: _Optional[str] = ..., key_json: _Optional[str] = ..., read_mode: _Optional[_Union[ReadMode, str]] = ...) -> None: ...

class EvidenceReply(_message.Message):
    __slots__ = ("api_version", "found", "evidence", "read_mode")
    API_VERSION_FIELD_NUMBER: _ClassVar[int]
    FOUND_FIELD_NUMBER: _ClassVar[int]
    EVIDENCE_FIELD_NUMBER: _ClassVar[int]
    READ_MODE_FIELD_NUMBER: _ClassVar[int]
    api_version: str
    found: bool
    evidence: Evidence
    read_mode: ReadMode
    def __init__(self, api_version: _Optional[str] = ..., found: _Optional[bool] = ..., evidence: _Optional[_Union[Evidence, _Mapping]] = ..., read_mode: _Optional[_Union[ReadMode, str]] = ...) -> None: ...

class ExistsReply(_message.Message):
    __slots__ = ("api_version", "exists", "read_mode")
    API_VERSION_FIELD_NUMBER: _ClassVar[int]
    EXISTS_FIELD_NUMBER: _ClassVar[int]
    READ_MODE_FIELD_NUMBER: _ClassVar[int]
    api_version: str
    exists: bool
    read_mode: ReadMode
    def __init__(self, api_version: _Optional[str] = ..., exists: _Optional[bool] = ..., read_mode: _Optional[_Union[ReadMode, str]] = ...) -> None: ...

class EvaluateRequest(_message.Message):
    __slots__ = ("api_version", "tenant", "rubric_ref", "context_json", "output_json", "verification")
    API_VERSION_FIELD_NUMBER: _ClassVar[int]
    TENANT_FIELD_NUMBER: _ClassVar[int]
    RUBRIC_REF_FIELD_NUMBER: _ClassVar[int]
    CONTEXT_JSON_FIELD_NUMBER: _ClassVar[int]
    OUTPUT_JSON_FIELD_NUMBER: _ClassVar[int]
    VERIFICATION_FIELD_NUMBER: _ClassVar[int]
    api_version: str
    tenant: str
    rubric_ref: str
    context_json: str
    output_json: str
    verification: Verification
    def __init__(self, api_version: _Optional[str] = ..., tenant: _Optional[str] = ..., rubric_ref: _Optional[str] = ..., context_json: _Optional[str] = ..., output_json: _Optional[str] = ..., verification: _Optional[_Union[Verification, str]] = ...) -> None: ...

class OutputVerdict(_message.Message):
    __slots__ = ("api_version", "decision", "reason", "check", "rubric_id", "rubric_version", "blocking", "missing", "warnings", "verification", "evidence")
    API_VERSION_FIELD_NUMBER: _ClassVar[int]
    DECISION_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    CHECK_FIELD_NUMBER: _ClassVar[int]
    RUBRIC_ID_FIELD_NUMBER: _ClassVar[int]
    RUBRIC_VERSION_FIELD_NUMBER: _ClassVar[int]
    BLOCKING_FIELD_NUMBER: _ClassVar[int]
    MISSING_FIELD_NUMBER: _ClassVar[int]
    WARNINGS_FIELD_NUMBER: _ClassVar[int]
    VERIFICATION_FIELD_NUMBER: _ClassVar[int]
    EVIDENCE_FIELD_NUMBER: _ClassVar[int]
    api_version: str
    decision: Decision
    reason: str
    check: str
    rubric_id: str
    rubric_version: str
    blocking: bool
    missing: _containers.RepeatedCompositeFieldContainer[MissingItem]
    warnings: _containers.RepeatedCompositeFieldContainer[MissingItem]
    verification: Verification
    evidence: _containers.RepeatedCompositeFieldContainer[Evidence]
    def __init__(self, api_version: _Optional[str] = ..., decision: _Optional[_Union[Decision, str]] = ..., reason: _Optional[str] = ..., check: _Optional[str] = ..., rubric_id: _Optional[str] = ..., rubric_version: _Optional[str] = ..., blocking: _Optional[bool] = ..., missing: _Optional[_Iterable[_Union[MissingItem, _Mapping]]] = ..., warnings: _Optional[_Iterable[_Union[MissingItem, _Mapping]]] = ..., verification: _Optional[_Union[Verification, str]] = ..., evidence: _Optional[_Iterable[_Union[Evidence, _Mapping]]] = ...) -> None: ...

class FactSheetRequest(_message.Message):
    __slots__ = ("api_version", "tenant", "rule_book_ref", "context_json", "as_of_unix_ms")
    API_VERSION_FIELD_NUMBER: _ClassVar[int]
    TENANT_FIELD_NUMBER: _ClassVar[int]
    RULE_BOOK_REF_FIELD_NUMBER: _ClassVar[int]
    CONTEXT_JSON_FIELD_NUMBER: _ClassVar[int]
    AS_OF_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    api_version: str
    tenant: str
    rule_book_ref: str
    context_json: str
    as_of_unix_ms: int
    def __init__(self, api_version: _Optional[str] = ..., tenant: _Optional[str] = ..., rule_book_ref: _Optional[str] = ..., context_json: _Optional[str] = ..., as_of_unix_ms: _Optional[int] = ...) -> None: ...

class Fact(_message.Message):
    __slots__ = ("id", "name", "meaning", "type", "unit", "value_json", "source", "key_json", "age_secs", "provenance", "unsure", "unsure_reason", "derived")
    ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    MEANING_FIELD_NUMBER: _ClassVar[int]
    TYPE_FIELD_NUMBER: _ClassVar[int]
    UNIT_FIELD_NUMBER: _ClassVar[int]
    VALUE_JSON_FIELD_NUMBER: _ClassVar[int]
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    KEY_JSON_FIELD_NUMBER: _ClassVar[int]
    AGE_SECS_FIELD_NUMBER: _ClassVar[int]
    PROVENANCE_FIELD_NUMBER: _ClassVar[int]
    UNSURE_FIELD_NUMBER: _ClassVar[int]
    UNSURE_REASON_FIELD_NUMBER: _ClassVar[int]
    DERIVED_FIELD_NUMBER: _ClassVar[int]
    id: str
    name: str
    meaning: str
    type: str
    unit: str
    value_json: str
    source: str
    key_json: str
    age_secs: int
    provenance: Provenance
    unsure: bool
    unsure_reason: str
    derived: bool
    def __init__(self, id: _Optional[str] = ..., name: _Optional[str] = ..., meaning: _Optional[str] = ..., type: _Optional[str] = ..., unit: _Optional[str] = ..., value_json: _Optional[str] = ..., source: _Optional[str] = ..., key_json: _Optional[str] = ..., age_secs: _Optional[int] = ..., provenance: _Optional[_Union[Provenance, str]] = ..., unsure: _Optional[bool] = ..., unsure_reason: _Optional[str] = ..., derived: _Optional[bool] = ...) -> None: ...

class RuleSummary(_message.Message):
    __slots__ = ("id", "reason", "applies_to")
    ID_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    APPLIES_TO_FIELD_NUMBER: _ClassVar[int]
    id: str
    reason: str
    applies_to: str
    def __init__(self, id: _Optional[str] = ..., reason: _Optional[str] = ..., applies_to: _Optional[str] = ...) -> None: ...

class FactSheet(_message.Message):
    __slots__ = ("api_version", "case_id", "facts", "missing", "rules", "sufficient", "data_map_id", "data_map_version", "rule_book_id", "rule_book_version", "as_of_unix_ms", "seal", "rendered")
    API_VERSION_FIELD_NUMBER: _ClassVar[int]
    CASE_ID_FIELD_NUMBER: _ClassVar[int]
    FACTS_FIELD_NUMBER: _ClassVar[int]
    MISSING_FIELD_NUMBER: _ClassVar[int]
    RULES_FIELD_NUMBER: _ClassVar[int]
    SUFFICIENT_FIELD_NUMBER: _ClassVar[int]
    DATA_MAP_ID_FIELD_NUMBER: _ClassVar[int]
    DATA_MAP_VERSION_FIELD_NUMBER: _ClassVar[int]
    RULE_BOOK_ID_FIELD_NUMBER: _ClassVar[int]
    RULE_BOOK_VERSION_FIELD_NUMBER: _ClassVar[int]
    AS_OF_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    SEAL_FIELD_NUMBER: _ClassVar[int]
    RENDERED_FIELD_NUMBER: _ClassVar[int]
    api_version: str
    case_id: str
    facts: _containers.RepeatedCompositeFieldContainer[Fact]
    missing: _containers.RepeatedCompositeFieldContainer[MissingItem]
    rules: _containers.RepeatedCompositeFieldContainer[RuleSummary]
    sufficient: bool
    data_map_id: str
    data_map_version: str
    rule_book_id: str
    rule_book_version: str
    as_of_unix_ms: int
    seal: str
    rendered: str
    def __init__(self, api_version: _Optional[str] = ..., case_id: _Optional[str] = ..., facts: _Optional[_Iterable[_Union[Fact, _Mapping]]] = ..., missing: _Optional[_Iterable[_Union[MissingItem, _Mapping]]] = ..., rules: _Optional[_Iterable[_Union[RuleSummary, _Mapping]]] = ..., sufficient: _Optional[bool] = ..., data_map_id: _Optional[str] = ..., data_map_version: _Optional[str] = ..., rule_book_id: _Optional[str] = ..., rule_book_version: _Optional[str] = ..., as_of_unix_ms: _Optional[int] = ..., seal: _Optional[str] = ..., rendered: _Optional[str] = ...) -> None: ...

class Lookup(_message.Message):
    __slots__ = ("tool", "args_json", "result_json")
    TOOL_FIELD_NUMBER: _ClassVar[int]
    ARGS_JSON_FIELD_NUMBER: _ClassVar[int]
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    tool: str
    args_json: str
    result_json: str
    def __init__(self, tool: _Optional[str] = ..., args_json: _Optional[str] = ..., result_json: _Optional[str] = ...) -> None: ...

class Action(_message.Message):
    __slots__ = ("id", "tool", "args_json")
    ID_FIELD_NUMBER: _ClassVar[int]
    TOOL_FIELD_NUMBER: _ClassVar[int]
    ARGS_JSON_FIELD_NUMBER: _ClassVar[int]
    id: str
    tool: str
    args_json: str
    def __init__(self, id: _Optional[str] = ..., tool: _Optional[str] = ..., args_json: _Optional[str] = ...) -> None: ...

class Claim(_message.Message):
    __slots__ = ("type", "fact_id", "value_json")
    TYPE_FIELD_NUMBER: _ClassVar[int]
    FACT_ID_FIELD_NUMBER: _ClassVar[int]
    VALUE_JSON_FIELD_NUMBER: _ClassVar[int]
    type: str
    fact_id: str
    value_json: str
    def __init__(self, type: _Optional[str] = ..., fact_id: _Optional[str] = ..., value_json: _Optional[str] = ...) -> None: ...

class CaseCheckRequest(_message.Message):
    __slots__ = ("api_version", "tenant", "fact_sheet", "reply_text", "lookups", "actions", "claims", "attempt")
    API_VERSION_FIELD_NUMBER: _ClassVar[int]
    TENANT_FIELD_NUMBER: _ClassVar[int]
    FACT_SHEET_FIELD_NUMBER: _ClassVar[int]
    REPLY_TEXT_FIELD_NUMBER: _ClassVar[int]
    LOOKUPS_FIELD_NUMBER: _ClassVar[int]
    ACTIONS_FIELD_NUMBER: _ClassVar[int]
    CLAIMS_FIELD_NUMBER: _ClassVar[int]
    ATTEMPT_FIELD_NUMBER: _ClassVar[int]
    api_version: str
    tenant: str
    fact_sheet: FactSheet
    reply_text: str
    lookups: _containers.RepeatedCompositeFieldContainer[Lookup]
    actions: _containers.RepeatedCompositeFieldContainer[Action]
    claims: _containers.RepeatedCompositeFieldContainer[Claim]
    attempt: int
    def __init__(self, api_version: _Optional[str] = ..., tenant: _Optional[str] = ..., fact_sheet: _Optional[_Union[FactSheet, _Mapping]] = ..., reply_text: _Optional[str] = ..., lookups: _Optional[_Iterable[_Union[Lookup, _Mapping]]] = ..., actions: _Optional[_Iterable[_Union[Action, _Mapping]]] = ..., claims: _Optional[_Iterable[_Union[Claim, _Mapping]]] = ..., attempt: _Optional[int] = ...) -> None: ...

class ItemResult(_message.Message):
    __slots__ = ("kind", "text", "span_start", "span_end", "status", "fact_id", "rule_id", "expected_json", "found_json", "reason")
    KIND_FIELD_NUMBER: _ClassVar[int]
    TEXT_FIELD_NUMBER: _ClassVar[int]
    SPAN_START_FIELD_NUMBER: _ClassVar[int]
    SPAN_END_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    FACT_ID_FIELD_NUMBER: _ClassVar[int]
    RULE_ID_FIELD_NUMBER: _ClassVar[int]
    EXPECTED_JSON_FIELD_NUMBER: _ClassVar[int]
    FOUND_JSON_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    kind: ItemKind
    text: str
    span_start: int
    span_end: int
    status: ItemStatus
    fact_id: str
    rule_id: str
    expected_json: str
    found_json: str
    reason: str
    def __init__(self, kind: _Optional[_Union[ItemKind, str]] = ..., text: _Optional[str] = ..., span_start: _Optional[int] = ..., span_end: _Optional[int] = ..., status: _Optional[_Union[ItemStatus, str]] = ..., fact_id: _Optional[str] = ..., rule_id: _Optional[str] = ..., expected_json: _Optional[str] = ..., found_json: _Optional[str] = ..., reason: _Optional[str] = ...) -> None: ...

class CaseResult(_message.Message):
    __slots__ = ("api_version", "case_id", "items", "unchecked_share", "outcome", "would_outcome", "watch", "reason", "data_map_version", "rule_book_version", "as_of_unix_ms")
    API_VERSION_FIELD_NUMBER: _ClassVar[int]
    CASE_ID_FIELD_NUMBER: _ClassVar[int]
    ITEMS_FIELD_NUMBER: _ClassVar[int]
    UNCHECKED_SHARE_FIELD_NUMBER: _ClassVar[int]
    OUTCOME_FIELD_NUMBER: _ClassVar[int]
    WOULD_OUTCOME_FIELD_NUMBER: _ClassVar[int]
    WATCH_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    DATA_MAP_VERSION_FIELD_NUMBER: _ClassVar[int]
    RULE_BOOK_VERSION_FIELD_NUMBER: _ClassVar[int]
    AS_OF_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    api_version: str
    case_id: str
    items: _containers.RepeatedCompositeFieldContainer[ItemResult]
    unchecked_share: float
    outcome: Outcome
    would_outcome: Outcome
    watch: bool
    reason: str
    data_map_version: str
    rule_book_version: str
    as_of_unix_ms: int
    def __init__(self, api_version: _Optional[str] = ..., case_id: _Optional[str] = ..., items: _Optional[_Iterable[_Union[ItemResult, _Mapping]]] = ..., unchecked_share: _Optional[float] = ..., outcome: _Optional[_Union[Outcome, str]] = ..., would_outcome: _Optional[_Union[Outcome, str]] = ..., watch: _Optional[bool] = ..., reason: _Optional[str] = ..., data_map_version: _Optional[str] = ..., rule_book_version: _Optional[str] = ..., as_of_unix_ms: _Optional[int] = ...) -> None: ...
