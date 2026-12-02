"""Requirement 7.2: every engine client satisfies one contract.

The same assertions run against the in-memory engine and the gRPC client (talking to a fake
server over a real channel), so workflow code does not change between modes.
"""

from collections.abc import Iterator
from typing import Any

import pytest

from gatework.engines.grpc import GrpcEngine
from gatework.engines.memory import InMemoryEngine, Requirement
from gatework.evidence import (
    EngineClient,
    UnknownRubricError,
    UnknownSourceError,
)
from tests import fake_engine_server


def populate(engine: Any) -> Any:
    """Load the same data into any engine that has the add_source/add_rubric helpers."""
    engine.add_source("postgres.orders", [{"id": "8812", "days_since_delivery": 3}])
    engine.add_source("mongo.policies", [{"region": "US", "max_refund": 100}])
    engine.add_rubric(
        "refund-rubric@v3",
        requires=[
            Requirement("postgres.orders", {"id": "{order_id}"}),
            Requirement("mongo.policies", {"region": "{region}"}),
        ],
    )
    engine.add_rubric(
        "draft-rubric@v1",
        requires=[Requirement("mongo.policies", {"region": "{region}"})],
        certified=False,
    )
    return engine


def make_inner() -> InMemoryEngine:
    return populate(InMemoryEngine())  # type: ignore[no-any-return]


@pytest.fixture(params=["memory", "grpc", "inprocess"])
def engine(request: pytest.FixtureRequest) -> Iterator[EngineClient]:
    if request.param == "inprocess":
        # The compiled engine is a separate, licensed wheel; skip when it is not installed.
        pytest.importorskip("gatework_engine")
        from gatework.engines.inprocess import InProcessEngine

        yield populate(InProcessEngine(clock=lambda: 1_000_000))
        return
    inner = make_inner()
    if request.param == "memory":
        yield inner
        return
    with fake_engine_server.serve(inner) as (target, _servicer):
        client = GrpcEngine(target)
        try:
            yield client
        finally:
            client.close()


def test_satisfies_the_engine_protocol(engine: EngineClient) -> None:
    assert isinstance(engine, EngineClient)


def test_get_returns_the_record_or_none(engine: EngineClient) -> None:
    assert engine.get("postgres.orders", id="8812") == {"id": "8812", "days_since_delivery": 3}
    assert engine.get("postgres.orders", id="nope") is None


def test_exists(engine: EngineClient) -> None:
    assert engine.exists("postgres.orders", id="8812") is True
    assert engine.exists("postgres.orders", id="nope") is False


def test_unknown_source_raises(engine: EngineClient) -> None:
    with pytest.raises(UnknownSourceError, match="postgres.nothing"):
        engine.exists("postgres.nothing", id="1")
    with pytest.raises(UnknownSourceError):
        engine.get("postgres.nothing", id="1")


def test_sufficient_verdict(engine: EngineClient) -> None:
    verdict = engine.check_sufficiency("refund-rubric@v3", {"order_id": "8812", "region": "US"})
    assert verdict.status == "sufficient"
    assert verdict.missing == ()
    assert (verdict.rubric_id, verdict.rubric_version) == ("refund-rubric", "v3")
    assert verdict.blocking is True
    assert {(e.source, tuple(e.key.items())) for e in verdict.evidence} == {
        ("postgres.orders", (("id", "8812"),)),
        ("mongo.policies", (("region", "US"),)),
    }
    orders = next(e for e in verdict.evidence if e.source == "postgres.orders")
    assert orders.value == {"id": "8812", "days_since_delivery": 3}


def test_insufficient_verdict_lists_missing(engine: EngineClient) -> None:
    verdict = engine.check_sufficiency("refund-rubric@v3", {"order_id": "8812", "region": "EU"})
    assert verdict.status == "insufficient"
    assert [(m.source, m.reason) for m in verdict.missing] == [
        ("mongo.policies", "no record for region=EU")
    ]


def test_uncertified_rubric_verdict_is_not_blocking(engine: EngineClient) -> None:
    verdict = engine.check_sufficiency("draft-rubric@v1", {"region": "EU"})
    assert verdict.status == "insufficient"
    assert verdict.blocking is False


def test_unknown_rubric_raises(engine: EngineClient) -> None:
    with pytest.raises(UnknownRubricError, match="nope@v1"):
        engine.check_sufficiency("nope@v1", {})


def test_verdicts_are_deterministic(engine: EngineClient) -> None:
    ctx: dict[str, Any] = {"order_id": "8812", "region": "EU"}
    first = engine.check_sufficiency("refund-rubric@v3", ctx)
    second = engine.check_sufficiency("refund-rubric@v3", ctx)
    assert first == second
