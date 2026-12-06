"""gRPC engine client. Implements :class:`gatework.evidence.EngineClient`.

Failure policy: the client never invents a pass. Unreachable engines raise
``EngineUnavailableError`` (callers fail closed), unknown verdict status raises ``EngineError``,
and evidence with unknown provenance is treated as ``inferred`` so it can never block.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

import grpc

from gatework._proto.gatework.v1 import engine_pb2 as pb
from gatework._proto.gatework.v1 import engine_pb2_grpc as pb_grpc
from gatework.case import Action, CaseResult, Claim, FactSheet, Lookup, Outcome
from gatework.evidence import (
    EngineError,
    EngineUnavailableError,
    EvidenceItem,
    MissingItem,
    OutputVerdict,
    Provenance,
    ReadMode,
    UnknownRubricError,
    UnknownSourceError,
    UnsupportedApiVersionError,
    UnsupportedCapabilityError,
    Verdict,
    Verification,
)

API_VERSION = "1"

_UNAVAILABLE = {grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED}
_READ_MODES = {
    ReadMode.CACHED: pb.READ_MODE_CACHED,
    ReadMode.AUTHORITATIVE: pb.READ_MODE_AUTHORITATIVE,
}
_VERIFICATIONS: dict[Verification, Any] = {
    "legacy": pb.VERIFICATION_LEGACY,
    "strict": pb.VERIFICATION_STRICT,
}


class GrpcEngine:
    def __init__(
        self,
        target: str,
        *,
        tenant: str = "default",
        timeout: float = 5.0,
        channel: grpc.Channel | None = None,
    ) -> None:
        self._target = target
        self._tenant = tenant
        self._timeout = timeout
        self._api_version = API_VERSION
        self._channel = channel or grpc.insecure_channel(target)
        self._stub = pb_grpc.EngineStub(self._channel)  # type: ignore[no-untyped-call]  # generated

    def close(self) -> None:
        self._channel.close()

    # --- EngineClient ---------------------------------------------------------------

    def check_sufficiency(self, rubric_ref: str, context: dict[str, Any]) -> Verdict:
        request = pb.CheckRequest(
            api_version=self._api_version,
            tenant=self._tenant,
            rubric_ref=rubric_ref,
            context_json=json.dumps(context),
        )
        reply = self._call(self._stub.CheckSufficiency, request, not_found=UnknownRubricError)
        return _verdict_from_pb(reply)

    def evaluate_output(
        self,
        rubric_ref: str,
        context: dict[str, Any],
        output: dict[str, Any],
        *,
        verification: Verification = "legacy",
    ) -> OutputVerdict:
        request = pb.EvaluateRequest(
            api_version=self._api_version,
            tenant=self._tenant,
            rubric_ref=rubric_ref,
            context_json=json.dumps(context),
            output_json=json.dumps(output),
            verification=_VERIFICATIONS[verification],
        )
        reply = self._call(self._stub.EvaluateOutput, request, not_found=UnknownRubricError)
        if verification == "strict":
            self._require_ack(reply.verification, pb.VERIFICATION_STRICT, "strict verification")
        decisions = {
            pb.DECISION_PASS: "pass",
            pb.DECISION_BLOCK: "block",
            pb.DECISION_ESCALATE: "escalate",
        }
        if reply.decision not in decisions:
            raise EngineError(f"engine returned an unspecified output decision ({reply.decision})")
        return OutputVerdict(
            decision=decisions[reply.decision],  # type: ignore[arg-type]
            rubric_id=reply.rubric_id,
            rubric_version=reply.rubric_version,
            reason=reply.reason,
            check=reply.check,
            blocking=reply.blocking,
            missing=tuple(MissingItem(m.source, m.reason) for m in reply.missing),
            warnings=tuple(MissingItem(m.source, m.reason) for m in reply.warnings),
            verification=verification,
            evidence=tuple(_evidence_from_pb(e) for e in reply.evidence),
        )

    def get(self, source: str, **key: Any) -> dict[str, Any] | None:
        reply = self._call(
            self._stub.GetEvidence,
            self._evidence_request(source, key),
            not_found=UnknownSourceError,
        )
        if not reply.found:
            return None
        value = json.loads(reply.evidence.value_json)
        if not isinstance(value, dict):
            raise EngineError(f"evidence for {source} is not an object")
        return value

    def exists(self, source: str, **key: Any) -> bool:
        reply = self._call(
            self._stub.Exists, self._evidence_request(source, key), not_found=UnknownSourceError
        )
        return bool(reply.exists)

    def read(self, source: str, key: dict[str, Any], *, mode: ReadMode) -> EvidenceItem | None:
        reply = self._call(
            self._stub.GetEvidence,
            self._evidence_request(source, key, mode),
            not_found=UnknownSourceError,
        )
        if mode is ReadMode.AUTHORITATIVE:
            # The reply acknowledges the read it served, so "not found" can be authoritative too.
            # Engines from before that field put the ack on the evidence only; a not-found from
            # them stays unconfirmed and fails closed.
            acked = reply.read_mode or (reply.evidence.read_mode if reply.found else 0)
            self._require_ack(acked, pb.READ_MODE_AUTHORITATIVE, "authoritative reads")
        if not reply.found:
            return None
        item = _evidence_from_pb(reply.evidence)
        if not isinstance(item.value, dict):
            raise EngineError(f"evidence for {source} is not an object")
        return item

    # --- CaseEngineClient -----------------------------------------------------------

    def build_fact_sheet(
        self,
        tenant: str,
        rule_book_ref: str,
        context: dict[str, Any],
        as_of_unix_ms: int = 0,
    ) -> FactSheet:
        request = pb.FactSheetRequest(
            api_version=self._api_version,
            tenant=tenant,
            rule_book_ref=rule_book_ref,
            context_json=json.dumps(context),
            as_of_unix_ms=as_of_unix_ms,
        )
        # The rule book replaces the rubric, so an unknown one gets the same error.
        reply = self._call(self._stub.BuildFactSheet, request, not_found=UnknownRubricError)
        return FactSheet.from_proto(reply)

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
        request = pb.CaseCheckRequest(
            api_version=self._api_version,
            tenant=tenant,
            fact_sheet=fact_sheet.to_proto(),
            reply_text=reply_text,
            lookups=[lookup.to_proto() for lookup in lookups],
            actions=[action.to_proto() for action in actions],
            claims=[claim.to_proto() for claim in claims],
            attempt=attempt,
        )
        result = CaseResult.from_proto(self._call(self._stub.CheckCase, request))
        if result.outcome is Outcome.UNSPECIFIED:
            # Never read a missing outcome as send.
            raise EngineError("engine returned an unspecified case outcome")
        return result

    # --- internals ------------------------------------------------------------------

    def _evidence_request(
        self, source: str, key: dict[str, Any], mode: ReadMode = ReadMode.CACHED
    ) -> Any:
        return pb.EvidenceRequest(
            api_version=self._api_version,
            tenant=self._tenant,
            source=source,
            key_json=json.dumps(key),
            read_mode=_READ_MODES[mode],
        )

    def _require_ack(self, acked: int, expected: int, what: str) -> None:
        # 0 means the engine predates the field and ignored the request: fail closed.
        if acked == expected:
            return
        if acked == 0:
            raise UnsupportedCapabilityError(
                f"engine at {self._target} does not support {what}; upgrade the engine"
            )
        # A wrong acknowledgment means the capability was not delivered: fail closed (escalate).
        raise UnsupportedCapabilityError(
            f"engine acknowledged {what} with {acked}, expected {expected}"
        )

    def _call(
        self,
        method: Callable[..., Any],
        request: Any,
        *,
        not_found: type[EngineError] = EngineError,
    ) -> Any:
        try:
            return method(request, timeout=self._timeout)
        except grpc.RpcError as exc:
            code = exc.code() if hasattr(exc, "code") else None
            details = exc.details() if hasattr(exc, "details") else str(exc)
            if code in _UNAVAILABLE:
                raise EngineUnavailableError(
                    f"engine at {self._target} unreachable: {details}"
                ) from exc
            if code == grpc.StatusCode.NOT_FOUND:
                raise not_found(details) from exc
            if code == grpc.StatusCode.FAILED_PRECONDITION:
                raise UnsupportedApiVersionError(details) from exc
            raise EngineError(
                f"engine error ({code.name if code else 'unknown'}): {details}"
            ) from exc


def _provenance(value: int) -> Provenance:
    # Unspecified or unknown provenance is never trusted enough to block.
    return Provenance.EXTRACTED if value == pb.PROVENANCE_EXTRACTED else Provenance.INFERRED


def _evidence_from_pb(e: Any) -> EvidenceItem:
    return EvidenceItem(
        source=e.source,
        key=json.loads(e.key_json) if e.key_json else {},
        value=json.loads(e.value_json) if e.value_json else {},
        provenance=_provenance(e.provenance),
        freshness_secs=e.freshness_secs,
        quality=e.quality,
        normalizations=tuple(f"{n.path}: {n.description}" for n in e.normalizations),
        # Unspecified means the engine did not confirm an authoritative read.
        read_mode=ReadMode.AUTHORITATIVE
        if e.read_mode == pb.READ_MODE_AUTHORITATIVE
        else ReadMode.CACHED,
        reference=e.reference,
    )


def _verdict_from_pb(reply: Any) -> Verdict:
    if reply.status == pb.VERDICT_STATUS_SUFFICIENT:
        status = "sufficient"
    elif reply.status == pb.VERDICT_STATUS_INSUFFICIENT:
        status = "insufficient"
    else:
        raise EngineError(f"engine returned an unspecified verdict status ({reply.status})")

    return Verdict(
        status=status,  # type: ignore[arg-type]
        rubric_id=reply.rubric_id,
        rubric_version=reply.rubric_version,
        missing=tuple(MissingItem(m.source, m.reason) for m in reply.missing),
        warnings=tuple(MissingItem(m.source, m.reason) for m in reply.warnings),
        blocking=reply.blocking,
        evidence=tuple(_evidence_from_pb(e) for e in reply.evidence),
    )
