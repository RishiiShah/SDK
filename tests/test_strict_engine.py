"""Strict reads and verification: acknowledgment, fail-closed on old engines, error mapping."""

from typing import Any

import pytest

from gatework._proto.gatework.v1 import engine_pb2 as pb
from gatework.engines.grpc import GrpcEngine
from gatework.engines.inprocess import InProcessEngine
from gatework.engines.memory import InMemoryEngine, OutputRule, Requirement
from gatework.evidence import (
    EngineError,
    ReadMode,
    RecordingEngine,
    StrictEngineClient,
    UnsupportedCapabilityError,
)
from tests import fake_engine_server


def inner() -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "1"}])
    engine.add_rubric(
        "r@v1",
        requires=[Requirement("postgres.orders", {"id": "1"})],
        outputs=[OutputRule("output.amount <= 10", "block", "too high")],
    )
    return engine


def test_memory_engine_serves_strict_reads_and_verification() -> None:
    engine = inner()
    assert isinstance(engine, StrictEngineClient)
    item = engine.read("postgres.orders", {"id": "1"}, mode=ReadMode.AUTHORITATIVE)
    assert item is not None
    assert item.read_mode is ReadMode.AUTHORITATIVE
    assert engine.read("postgres.orders", {"id": "9"}, mode=ReadMode.AUTHORITATIVE) is None
    verdict = engine.evaluate_output("r@v1", {}, {"amount": 5}, verification="strict")
    assert (verdict.decision, verdict.verification) == ("pass", "strict")
    assert [e.source for e in verdict.evidence] == ["postgres.orders"]


def test_strict_output_without_output_checks_escalates() -> None:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "1"}])
    engine.add_rubric("r@v1", requires=[Requirement("postgres.orders", {"id": "1"})])
    verdict = engine.evaluate_output("r@v1", {}, {}, verification="strict")
    assert verdict.decision == "escalate"
    assert engine.evaluate_output("r@v1", {}, {}).decision == "pass"  # legacy unchanged


def test_recording_engine_routes_authoritative_reads_and_records_mode() -> None:
    recorder = RecordingEngine(inner(), read_mode=ReadMode.AUTHORITATIVE)
    assert recorder.get("postgres.orders", id="1") == {"id": "1"}
    assert recorder.exists("postgres.orders", id="9") is False
    assert [r["read_mode"] for r in recorder.reads] == ["authoritative", "authoritative"]


def test_recording_engine_rejects_authoritative_reads_on_a_cache_only_client() -> None:
    class CacheOnly:
        def get(self, source: str, **key: Any) -> None:
            return None

    recorder = RecordingEngine(CacheOnly(), read_mode=ReadMode.AUTHORITATIVE)  # type: ignore[arg-type]
    with pytest.raises(UnsupportedCapabilityError):
        recorder.get("postgres.orders", id="1")


def test_strict_read_acknowledged_by_grpc_engine() -> None:
    with fake_engine_server.serve(inner()) as (target, _):
        client = GrpcEngine(target)
        item = client.read("postgres.orders", {"id": "1"}, mode=ReadMode.AUTHORITATIVE)
        assert item is not None and item.read_mode is ReadMode.AUTHORITATIVE
        client.close()


def test_strict_read_with_mismatched_acknowledgment_is_an_error() -> None:
    with fake_engine_server.serve(inner()) as (target, servicer):
        servicer.ack_read_mode = pb.READ_MODE_CACHED  # engine answered with the cached mode
        client = GrpcEngine(target)
        with pytest.raises(EngineError, match="acknowledged"):
            client.read("postgres.orders", {"id": "1"}, mode=ReadMode.AUTHORITATIVE)
        client.close()


def test_old_engine_that_ignores_read_mode_fails_closed() -> None:
    with fake_engine_server.serve(inner()) as (target, servicer):
        servicer.ack_read_mode = pb.READ_MODE_UNSPECIFIED  # field unknown to the old engine
        client = GrpcEngine(target)
        with pytest.raises(UnsupportedCapabilityError, match="upgrade the engine"):
            client.read("postgres.orders", {"id": "1"}, mode=ReadMode.AUTHORITATIVE)
        # Cached reads still work against an old engine.
        assert client.get("postgres.orders", id="1") == {"id": "1"}
        client.close()


def test_old_engine_that_ignores_verification_fails_closed() -> None:
    with fake_engine_server.serve(inner()) as (target, servicer):
        servicer.ack_verification = pb.VERIFICATION_UNSPECIFIED
        client = GrpcEngine(target)
        with pytest.raises(UnsupportedCapabilityError):
            client.evaluate_output("r@v1", {}, {"amount": 5}, verification="strict")
        client.close()


def test_native_engine_without_verification_argument_maps_to_unsupported() -> None:
    class OldNative:  # same signature as the compiled wheel today: no verification keyword
        def evaluate(self, rubric_ref: str, context: str, output: str, now: int) -> str:
            return "{}"

    class Errors:
        UnknownRubric = type("UnknownRubric", (Exception,), {})

    engine = InProcessEngine.__new__(InProcessEngine)
    engine._native = OldNative()
    engine._errors = Errors
    engine._aliases = {}
    engine._clock = lambda: 1
    with pytest.raises(UnsupportedCapabilityError):
        engine.evaluate_output("r@v1", {}, {}, verification="strict")
