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
