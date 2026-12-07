"""gRPC engine client. Implements :class:`gatework.evidence.CaseEngineClient`.

Failure policy: the client never invents a pass. Unreachable engines raise
``EngineUnavailableError`` (callers fail closed), and an unspecified case outcome raises
``EngineError``. The proto still carries the old rubric calls until phase 4; this client no
longer uses them.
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
    UnknownRubricError,
    UnsupportedApiVersionError,
)

API_VERSION = "1"

_UNAVAILABLE = {grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED}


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

    @property
    def tenant(self) -> str:
        """The tenant a :class:`~gatework.Workflow` uses when it is not given one."""
        return self._tenant

    def close(self) -> None:
        self._channel.close()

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
