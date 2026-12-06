"""Fact sheet and case check: proto round trip, gRPC client, in-memory script (phase 1 contract)."""

from typing import Any

import pytest

from gatework._proto.gatework.v1 import engine_pb2 as pb
from gatework.case import (
    Action,
    CaseResult,
    Claim,
    Fact,
    FactSheet,
    ItemKind,
    ItemResult,
    ItemStatus,
    Lookup,
    MissingItem,
    Outcome,
    RuleNote,
)
from gatework.engines.grpc import GrpcEngine
from gatework.engines.memory import InMemoryEngine
from gatework.evidence import (
    CaseEngineClient,
    EngineError,
    EngineUnavailableError,
    Provenance,
    UnknownRubricError,
)
from tests import fake_engine_server

# Spacing and key order as an engine might send them; they must survive untouched.
SHEET = FactSheet(
    case_id="case-1",
    facts=(
        Fact(
            id="F1",
            name="order.subtotal",
            meaning="price before promo",
            type="money",
            unit="USD",
            value_json="5299",
            source="postgres.orders",
            key_json='{"order_id": "8812"}',
            age_secs=12,
        ),
        Fact(
            id="F2",
            name="payments",
            type="many-link",
            value_json='[{"status":"captured","amount_cents":5299}]',
            provenance=Provenance.INFERRED,
            unsure=True,
            unsure_reason="two sources disagree",
        ),
        Fact(id="F3", name="derived.paid_total", value_json="5299", derived=True),
    ),
    missing=(MissingItem("customer.email", "no record"),),
    rules=(RuleNote("no-eu-refunds", "Refunds are not allowed in the EU.", "issue_refund"),),
    sufficient=True,
    data_map_id="shop",
    data_map_version="dm1",
    rule_book_id="refund",
    rule_book_version="rb1",
    as_of_unix_ms=1_765_000_000_000,
    seal="ab" * 32,
    rendered="F1 order.subtotal = $52.99",
)

RESULT = CaseResult(
    case_id="case-1",
    outcome=Outcome.SEND,
    would_outcome=Outcome.RETRY,
    items=(
        ItemResult(
            kind=ItemKind.FACT,
            status=ItemStatus.WRONG_VALUE,
            text="$50.00",
            span_start=10,
            span_end=16,
            fact_id="F1",
            expected_json="5299",
            found_json='{"minor":5000,"currency":"USD"}',
            reason="price differs",
        ),
        ItemResult(kind=ItemKind.ACTION, status=ItemStatus.OK, rule_id="no-eu-refunds"),
    ),
    unchecked_share=0.25,
    watch=True,
    reason="wrong value",
    data_map_version="dm1",
    rule_book_version="rb1",
    as_of_unix_ms=1_765_000_000_000,
)


def scripted() -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.queue_fact_sheet("refund", SHEET)
    engine.queue_case_result("refund", RESULT)
    return engine


def test_fact_sheet_round_trips_through_proto_unchanged() -> None:
    wire = SHEET.to_proto().SerializeToString()
    back = FactSheet.from_proto(pb.FactSheet.FromString(wire))
    assert back == SHEET
    assert back.seal == SHEET.seal
    assert back.to_proto().SerializeToString() == wire
    assert back.facts[0].value == 5299
    assert back.facts[0].key == {"order_id": "8812"}
    assert back.facts[1].value == [{"status": "captured", "amount_cents": 5299}]


def test_case_result_round_trips_through_proto() -> None:
    wire = RESULT.to_proto().SerializeToString()
    back = CaseResult.from_proto(pb.CaseResult.FromString(wire))
    assert back == RESULT
    assert back.items[0].found == {"minor": 5000, "currency": "USD"}
    assert back.items[1].expected is None


def test_unknown_enum_values_read_as_unspecified() -> None:
    unknown: Any = 99  # a value from a newer engine
    item = ItemResult.from_proto(pb.ItemResult(kind=unknown, status=unknown))
    assert (item.kind, item.status) == (ItemKind.UNSPECIFIED, ItemStatus.UNSPECIFIED)


def test_grpc_client_builds_and_checks_a_case() -> None:
    engine = scripted()
    with fake_engine_server.serve(engine) as (target, servicer):
        client = GrpcEngine(target)
        assert isinstance(client, CaseEngineClient)
        sheet = client.build_fact_sheet("acme", "refund", {"order_id": "8812"}, 42)
        assert sheet == SHEET
        result = client.check_case(
            "acme",
            sheet,
            "We refunded $50.00.",
            [Lookup("get_order", {"id": "8812"}, {"total": 5299})],
            [Action("a1", "issue_refund", {"order_id": "8812", "amount_cents": 5000})],
            [Claim("money", "F1", 5000)],
            attempt=2,
        )
        assert result == RESULT
        # The sheet reached the engine byte for byte, so its seal still holds.
        sent = servicer.last_case_request
        assert sent.fact_sheet.SerializeToString() == SHEET.to_proto().SerializeToString()
        assert sent.attempt == 2
        assert servicer.seen_tenants == ["acme", "acme"]
        client.close()
    name, args = engine.case_calls[0]
    assert name == "build_fact_sheet"
    assert args["context"] == {"order_id": "8812"}
    assert args["as_of_unix_ms"] == 42
    check = engine.case_calls[1][1]
    assert check["actions"][0].args == {"order_id": "8812", "amount_cents": 5000}
    assert check["claims"][0].value == 5000


def test_grpc_unknown_rule_book_is_an_error() -> None:
    with fake_engine_server.serve(InMemoryEngine()) as (target, _):
        client = GrpcEngine(target)
        with pytest.raises(UnknownRubricError, match="nope"):
            client.build_fact_sheet("acme", "nope", {})
        client.close()


def test_grpc_unspecified_outcome_is_an_error_never_send() -> None:
    with fake_engine_server.serve(scripted()) as (target, servicer):
        servicer.override_outcome = pb.OUTCOME_UNSPECIFIED
        client = GrpcEngine(target)
        with pytest.raises(EngineError, match="outcome"):
            client.check_case("acme", SHEET, "hi", [], [])
        client.close()


def test_grpc_engine_down_raises_unavailable() -> None:
    client = GrpcEngine("127.0.0.1:1", timeout=0.5)
    with pytest.raises(EngineUnavailableError, match="127.0.0.1:1"):
        client.build_fact_sheet("acme", "refund", {})
    with pytest.raises(EngineUnavailableError):
        client.check_case("acme", SHEET, "hi", [], [])
    client.close()


def test_memory_engine_returns_scripted_replies_in_order() -> None:
    engine = scripted()
    retry = CaseResult(case_id="case-1", outcome=Outcome.PERSON)
    engine.queue_case_result("refund", retry)
    assert isinstance(engine, CaseEngineClient)
    sheet = engine.build_fact_sheet("acme", "refund", {"order_id": "8812"})
    assert sheet is SHEET
    assert engine.check_case("acme", sheet, "one", [], []) is RESULT
    assert engine.check_case("acme", sheet, "two", [], [], attempt=2) is retry
    assert [c[0] for c in engine.case_calls] == ["build_fact_sheet", "check_case", "check_case"]
    assert engine.case_calls[2][1]["attempt"] == 2


def test_memory_engine_without_a_script_fails_loudly() -> None:
    engine = InMemoryEngine()
    with pytest.raises(UnknownRubricError):
        engine.build_fact_sheet("acme", "refund", {})
    with pytest.raises(EngineError, match="refund"):
        engine.check_case("acme", SHEET, "hi", [], [])
