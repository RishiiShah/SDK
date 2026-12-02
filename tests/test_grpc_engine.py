"""gRPC client specifics: errors, safety defaults, tenant, factory (Requirements 7.2, 7.3, 7.5)."""

import pytest

from gatework._proto.gatework.v1 import engine_pb2 as pb
from gatework.engines.grpc import GrpcEngine
from gatework.engines.memory import InMemoryEngine, Requirement
from gatework.evidence import (
    Engine,
    EngineError,
    EngineUnavailableError,
    UnsupportedApiVersionError,
)
from tests import fake_engine_server


def inner() -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "1"}])
    engine.add_rubric("r@v1", requires=[Requirement("postgres.orders", {"id": "1"})])
    return engine


def test_unreachable_engine_raises_unavailable_not_a_pass() -> None:
    # Nothing listens on this port.
    client = GrpcEngine("127.0.0.1:1", timeout=0.5)
    with pytest.raises(EngineUnavailableError, match="127.0.0.1:1"):
        client.check_sufficiency("r@v1", {})
    with pytest.raises(EngineUnavailableError):
        client.exists("postgres.orders", id="1")
    client.close()


def test_unsupported_api_version_is_a_clear_error() -> None:
    with fake_engine_server.serve(inner()) as (target, _):
        client = GrpcEngine(target)
        client._api_version = "9"  # simulate a client newer than the engine
        with pytest.raises(UnsupportedApiVersionError, match="api_version"):
            client.exists("postgres.orders", id="1")
        client.close()


def test_tenant_is_sent_with_every_check() -> None:
    with fake_engine_server.serve(inner()) as (target, servicer):
        client = GrpcEngine(target, tenant="acme")
        client.check_sufficiency("r@v1", {})
        assert servicer.seen_tenants == ["acme"]
        client.close()


def test_unspecified_verdict_status_is_an_error_never_sufficient() -> None:
    with fake_engine_server.serve(inner()) as (target, servicer):
        servicer.override_verdict_status = pb.VERDICT_STATUS_UNSPECIFIED
        client = GrpcEngine(target)
        with pytest.raises(EngineError, match="status"):
            client.check_sufficiency("r@v1", {})
        client.close()


def test_unspecified_provenance_is_treated_as_inferred() -> None:
    """Unknown provenance must never be trusted enough to block."""
    with fake_engine_server.serve(inner()) as (target, servicer):
        servicer.override_provenance = pb.PROVENANCE_UNSPECIFIED
        client = GrpcEngine(target)
        verdict = client.check_sufficiency("r@v1", {})
        assert verdict.evidence[0].provenance.value == "inferred"
        client.close()


def test_provenance_and_quality_are_mapped() -> None:
    with fake_engine_server.serve(inner()) as (target, _):
        client = GrpcEngine(target)
        evidence = client.check_sufficiency("r@v1", {}).evidence[0]
        assert evidence.provenance.value == "extracted"
        assert evidence.quality == 1.0
        client.close()


def test_engine_factory_builds_a_grpc_client_from_a_url() -> None:
    with fake_engine_server.serve(inner()) as (target, _):
        client = Engine(url=f"grpc://{target}")
        assert isinstance(client, GrpcEngine)
        assert client.exists("postgres.orders", id="1") is True
        client.close()


@pytest.mark.parametrize(
    "url", ["http://localhost:7400", "localhost:7400", "grpc://", "grpc://host"]
)
def test_engine_factory_rejects_bad_urls(url: str) -> None:
    with pytest.raises(ValueError, match="grpc://"):
        Engine(url=url)


def test_unexpected_rpc_failures_surface_as_engine_error() -> None:
    """A server-side failure (here: the fake chokes on malformed key JSON) must raise, not pass."""
    with fake_engine_server.serve(inner()) as (target, _):
        client = GrpcEngine(target)
        bad = pb.EvidenceRequest(api_version="1", source="x", key_json="{")
        with pytest.raises(EngineError):
            client._call(client._stub.Exists, bad)
        client.close()
