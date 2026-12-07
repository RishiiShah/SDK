"""gRPC client specifics: errors, safety defaults, tenant, factory (Requirements 7.2, 7.3, 7.5)."""

import pytest

from gatework.case import FactSheet
from gatework.engines.grpc import GrpcEngine
from gatework.engines.memory import InMemoryEngine
from gatework.evidence import (
    CaseEngineClient,
    Engine,
    EngineError,
    EngineUnavailableError,
    UnsupportedApiVersionError,
)
from tests import fake_engine_server

SHEET = FactSheet("c", sufficient=True, rule_book_id="r")


def inner() -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.queue_fact_sheet("r", SHEET)
    return engine


def test_unreachable_engine_raises_unavailable_not_a_pass() -> None:
    client = GrpcEngine("127.0.0.1:1", timeout=0.5)  # nothing listens on this port
    with pytest.raises(EngineUnavailableError, match="127.0.0.1:1"):
        client.build_fact_sheet("t", "r", {})
    client.close()


def test_unsupported_api_version_is_a_clear_error() -> None:
    with fake_engine_server.serve(inner()) as (target, _):
        client = GrpcEngine(target)
        client._api_version = "9"  # simulate a client newer than the engine
        with pytest.raises(UnsupportedApiVersionError, match="api_version"):
            client.build_fact_sheet("t", "r", {})
        client.close()


def test_tenant_is_sent_with_every_call() -> None:
    with fake_engine_server.serve(inner()) as (target, servicer):
        client = GrpcEngine(target)
        client.build_fact_sheet("acme", "r", {})
        assert servicer.seen_tenants == ["acme"]
        client.close()


def test_server_failures_surface_as_engine_error() -> None:
    with fake_engine_server.serve(InMemoryEngine()) as (target, _):
        client = GrpcEngine(target)
        with pytest.raises(EngineError):
            client.check_case("t", SHEET, "hi", [], [])  # nothing scripted: INTERNAL
        client.close()


def test_engine_factory_builds_a_grpc_client_from_a_url() -> None:
    with fake_engine_server.serve(inner()) as (target, _):
        client = Engine(url=f"grpc://{target}")
        assert isinstance(client, GrpcEngine) and isinstance(client, CaseEngineClient)
        assert client.build_fact_sheet("t", "r", {}) == SHEET
        client.close()


@pytest.mark.parametrize(
    "url", ["http://localhost:7400", "localhost:7400", "grpc://", "grpc://host"]
)
def test_engine_factory_rejects_bad_urls(url: str) -> None:
    with pytest.raises(ValueError, match="grpc://"):
        Engine(url=url)
