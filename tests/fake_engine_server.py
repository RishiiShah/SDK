"""A Python implementation of the engine gRPC contract, backed by InMemoryEngine.

Used only in tests so the public SDK never needs the private Rust engine. It exercises the
client's request building, response mapping, and error handling over a real gRPC channel.
Real-engine behaviour is checked by the end-to-end script in the engine repo.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from concurrent import futures
from contextlib import contextmanager
from typing import Any

import grpc

from gatework._proto.gatework.v1 import engine_pb2 as pb
from gatework._proto.gatework.v1 import engine_pb2_grpc as pb_grpc
from gatework.case import Action, Claim, FactSheet, Lookup
from gatework.engines.memory import InMemoryEngine
from gatework.evidence import EngineError, UnknownRubricError, UnknownSourceError

API_VERSION = "1"


class FakeEngineServicer(pb_grpc.EngineServicer):
    def __init__(self, engine: InMemoryEngine) -> None:
        self.engine = engine
        self.seen_tenants: list[str] = []
        self.override_verdict_status: Any = None
        self.override_provenance: Any = None
        self.override_warnings: list[Any] = []
        # 0 simulates an engine that predates the field; another value forces a mismatch.
        self.ack_read_mode: Any = None
        self.ack_verification: Any = None
        self.override_outcome: Any = None
        #: The last CaseCheckRequest received, to check what the client sent on the wire.
        self.last_case_request: Any = None

    def _check_version(self, request: Any, context: grpc.ServicerContext) -> None:
        if request.api_version != API_VERSION:
            context.abort(
                grpc.StatusCode.FAILED_PRECONDITION,
                f"unsupported api_version {request.api_version!r}; this engine supports '1'",
            )

    def CheckSufficiency(self, request: Any, context: grpc.ServicerContext) -> Any:  # noqa: N802
        self._check_version(request, context)
        self.seen_tenants.append(request.tenant)
        ctx = json.loads(request.context_json or "{}")
        try:
            verdict = self.engine.check_sufficiency(request.rubric_ref, ctx)
        except UnknownRubricError as exc:
            context.abort(grpc.StatusCode.NOT_FOUND, str(exc))
        status: Any = (
            pb.VERDICT_STATUS_SUFFICIENT
            if verdict.status == "sufficient"
            else pb.VERDICT_STATUS_INSUFFICIENT
        )
        provenance: Any = (
            self.override_provenance
            if self.override_provenance is not None
            else pb.PROVENANCE_EXTRACTED
        )
        return pb.Verdict(
            api_version=API_VERSION,
            status=self.override_verdict_status
            if self.override_verdict_status is not None
            else status,
            missing=[pb.MissingItem(source=m.source, reason=m.reason) for m in verdict.missing],
            warnings=[
                pb.MissingItem(source=m.source, reason=m.reason) for m in self.override_warnings
            ],
            rubric_id=verdict.rubric_id,
            rubric_version=verdict.rubric_version,
            blocking=verdict.blocking,
            evidence=[
                pb.Evidence(
                    source=e.source,
                    key=", ".join(f"{k}={v}" for k, v in sorted(e.key.items())),
                    key_json=json.dumps(e.key),
                    value_json=json.dumps(e.value),
                    provenance=provenance,
                    freshness_secs=e.freshness_secs,
                    quality=e.quality,
                    normalizations=[
                        pb.Normalization(source=e.source, path="total", description=n)
                        for n in e.normalizations
                    ],
                )
                for e in verdict.evidence
            ],
        )

    def EvaluateOutput(self, request: Any, context: grpc.ServicerContext) -> Any:  # noqa: N802
        self._check_version(request, context)
        strict = request.verification == pb.VERIFICATION_STRICT
        try:
            v = self.engine.evaluate_output(
                request.rubric_ref,
                json.loads(request.context_json or "{}"),
                json.loads(request.output_json),
                verification="strict" if strict else "legacy",
            )
        except UnknownRubricError as exc:
            context.abort(grpc.StatusCode.NOT_FOUND, str(exc))
        decision = {
            "pass": pb.DECISION_PASS,
            "block": pb.DECISION_BLOCK,
            "escalate": pb.DECISION_ESCALATE,
        }[v.decision]
        return pb.OutputVerdict(
            api_version=API_VERSION,
            decision=decision,
            reason=v.reason,
            check=v.check,
            rubric_id=v.rubric_id,
            rubric_version=v.rubric_version,
            blocking=v.blocking,
            missing=[pb.MissingItem(source=m.source, reason=m.reason) for m in v.missing],
            verification=self.ack_verification
            if self.ack_verification is not None
            else request.verification,
        )

    def GetEvidence(self, request: Any, context: grpc.ServicerContext) -> Any:  # noqa: N802
        self._check_version(request, context)
        key = json.loads(request.key_json)
        try:
            found = self.engine.get(request.source, **key)
        except UnknownSourceError as exc:
            context.abort(grpc.StatusCode.NOT_FOUND, str(exc))
        ack = self.ack_read_mode if self.ack_read_mode is not None else request.read_mode
        if found is None:
            return pb.EvidenceReply(api_version=API_VERSION, found=False, read_mode=ack)
        return pb.EvidenceReply(
            api_version=API_VERSION,
            found=True,
            read_mode=ack,
            evidence=pb.Evidence(
                source=request.source,
                key_json=json.dumps(key),
                value_json=json.dumps(found),
                provenance=pb.PROVENANCE_EXTRACTED,
                read_mode=ack,
            ),
        )

    def Exists(self, request: Any, context: grpc.ServicerContext) -> Any:  # noqa: N802
        self._check_version(request, context)
        try:
            exists = self.engine.exists(request.source, **json.loads(request.key_json))
        except UnknownSourceError as exc:
            context.abort(grpc.StatusCode.NOT_FOUND, str(exc))
        return pb.ExistsReply(api_version=API_VERSION, exists=exists)

    def BuildFactSheet(self, request: Any, context: grpc.ServicerContext) -> Any:  # noqa: N802
        self._check_version(request, context)
        self.seen_tenants.append(request.tenant)
        try:
            sheet = self.engine.build_fact_sheet(
                request.tenant,
                request.rule_book_ref,
                json.loads(request.context_json or "{}"),
                request.as_of_unix_ms,
            )
        except UnknownRubricError as exc:
            context.abort(grpc.StatusCode.NOT_FOUND, str(exc))
        return sheet.to_proto()

    def CheckCase(self, request: Any, context: grpc.ServicerContext) -> Any:  # noqa: N802
        self._check_version(request, context)
        self.seen_tenants.append(request.tenant)
        self.last_case_request = request
        try:
            result = self.engine.check_case(
                request.tenant,
                FactSheet.from_proto(request.fact_sheet),
                request.reply_text,
                [
                    Lookup(lk.tool, json.loads(lk.args_json), json.loads(lk.result_json))
                    for lk in request.lookups
                ],
                [Action(a.id, a.tool, json.loads(a.args_json)) for a in request.actions],
                [Claim(c.type, c.fact_id, json.loads(c.value_json)) for c in request.claims],
                request.attempt,
            )
        except EngineError as exc:
            context.abort(grpc.StatusCode.INTERNAL, str(exc))
        reply = result.to_proto()
        if self.override_outcome is not None:
            reply.outcome = self.override_outcome
        return reply


@contextmanager
def serve(engine: InMemoryEngine) -> Iterator[tuple[str, FakeEngineServicer]]:
    """Run the fake engine on an ephemeral port. Yields (target, servicer)."""
    servicer = FakeEngineServicer(engine)
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    pb_grpc.add_EngineServicer_to_server(servicer, server)  # type: ignore[no-untyped-call]
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    try:
        yield f"127.0.0.1:{port}", servicer
    finally:
        server.stop(grace=0).wait()
