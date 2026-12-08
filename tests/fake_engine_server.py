"""A Python implementation of the engine gRPC case calls, backed by the scripted InMemoryEngine.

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

from gatework._proto.gatework.v1 import engine_pb2_grpc as pb_grpc
from gatework.case import Action, Claim, FactSheet, Lookup
from gatework.engines.memory import InMemoryEngine
from gatework.evidence import EngineError, UnknownRubricError

API_VERSION = "2"


class FakeEngineServicer(pb_grpc.EngineServicer):
    def __init__(self, engine: InMemoryEngine) -> None:
        self.engine = engine
        self.seen_tenants: list[str] = []
        self.override_outcome: Any = None
        #: True makes CheckCase answer UNAVAILABLE, as an engine that went down mid-case.
        self.unavailable = False
        #: The last CaseCheckRequest received, to check what the client sent on the wire.
        self.last_case_request: Any = None

    def _check_version(self, request: Any, context: grpc.ServicerContext) -> None:
        if request.api_version != API_VERSION:
            context.abort(
                grpc.StatusCode.FAILED_PRECONDITION,
                f"unsupported api_version {request.api_version!r}; this engine supports '2'",
            )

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
        if self.unavailable:
            context.abort(grpc.StatusCode.UNAVAILABLE, "engine went away")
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
