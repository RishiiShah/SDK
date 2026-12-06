"""Contract tests for the protobuf API (Requirement 7.4)."""

import os
from pathlib import Path

from gatework._proto.gatework.v1 import engine_pb2 as pb


def test_verdict_round_trips_through_bytes() -> None:
    verdict = pb.Verdict(
        api_version="1",
        status=pb.VERDICT_STATUS_INSUFFICIENT,
        missing=[pb.MissingItem(source="mongo.policies", reason="no active policy for region EU")],
        rubric_id="refund-rubric",
        rubric_version="v3",
        blocking=True,
        evidence=[
            pb.Evidence(
                source="postgres.orders",
                key="id=8812",
                value_json='{"id": "8812"}',
                provenance=pb.PROVENANCE_EXTRACTED,
                freshness_secs=12,
                quality=0.98,
                normalizations=[
                    pb.Normalization(
                        source="postgres.orders", path="total", description="cast text to float"
                    )
                ],
            )
        ],
    )

    decoded = pb.Verdict.FromString(verdict.SerializeToString())

    assert decoded == verdict
    assert decoded.missing[0].reason == "no active policy for region EU"
    assert decoded.evidence[0].provenance == pb.PROVENANCE_EXTRACTED


def test_unset_provenance_is_unspecified_not_extracted() -> None:
    """A missing provenance must never default to a value that can block."""
    assert pb.Evidence().provenance == pb.PROVENANCE_UNSPECIFIED


def test_service_exposes_the_v1_rpcs() -> None:
    service = pb.DESCRIPTOR.services_by_name["Engine"]
    assert {m.name for m in service.methods} == {
        "CheckSufficiency",
        "GetEvidence",
        "Exists",
        "EvaluateOutput",
        "BuildFactSheet",
        "CheckCase",
    }


def test_unset_decision_is_unspecified_never_pass() -> None:
    assert pb.OutputVerdict().decision == pb.DECISION_UNSPECIFIED


FIXTURE = Path(__file__).parent / "fixtures" / "verdict.bin"


def _canonical_verdict() -> pb.Verdict:
    """Must match `sample()` in engine/crates/engine-proto/src/lib.rs."""
    return pb.Verdict(
        api_version="1",
        status=pb.VERDICT_STATUS_INSUFFICIENT,
        missing=[pb.MissingItem(source="mongo.policies", reason="no active policy for region EU")],
        rubric_id="refund-rubric",
        rubric_version="v3",
        blocking=True,
        evidence=[
            pb.Evidence(
                source="postgres.orders",
                key="id=8812",
                value_json='{"id":"8812"}',
                provenance=pb.PROVENANCE_EXTRACTED,
                freshness_secs=12,
                quality=0.98,
                normalizations=[
                    pb.Normalization(
                        source="postgres.orders", path="total", description="cast text to float"
                    )
                ],
            )
        ],
    )


def test_cross_language_fixture_matches_python_encoding() -> None:
    """The Rust engine decodes this exact file; see engine-proto tests."""
    encoded = _canonical_verdict().SerializeToString(deterministic=True)
    if os.environ.get("UPDATE_FIXTURES"):
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_bytes(encoded)
    assert FIXTURE.read_bytes() == encoded


def test_fact_sheet_round_trips_through_bytes() -> None:
    sheet = pb.FactSheet(
        api_version="1",
        case_id="case-1",
        facts=[
            pb.Fact(
                id="F1",
                name="order.delivered_at",
                meaning="parcel reached the customer",
                type="datetime",
                value_json='"2026-12-01T10:00:00Z"',
                source="postgres.orders",
                key_json='{"order_id":"8812"}',
                age_secs=30,
                provenance=pb.PROVENANCE_EXTRACTED,
            ),
            pb.Fact(id="F2", name="derived.paid_total", type="money", unit="USD", derived=True),
        ],
        missing=[pb.MissingItem(source="policy.window_days", reason="no policy for region EU")],
        rules=[
            pb.RuleSummary(id="no-eu-refunds", reason="No EU refunds.", applies_to="issue_refund")
        ],
        sufficient=False,
        data_map_id="shop",
        data_map_version="sha256:aa",
        rule_book_id="refund",
        rule_book_version="sha256:bb",
        as_of_unix_ms=1_765_000_000_000,
        seal="00ff",
        rendered="F1 order.delivered_at = 2026-12-01T10:00:00Z",
    )

    decoded = pb.FactSheet.FromString(sheet.SerializeToString())

    assert decoded == sheet
    assert decoded.facts[1].derived
    assert decoded.rules[0].applies_to == "issue_refund"


def test_case_check_round_trips_through_bytes() -> None:
    request = pb.CaseCheckRequest(
        api_version="1",
        tenant="acme",
        fact_sheet=pb.FactSheet(case_id="case-1", seal="00ff"),
        reply_text="Your refund of $40 is on its way.",
        lookups=[pb.Lookup(tool="get_order", args_json="{}", result_json="{}")],
        actions=[pb.Action(id="a1", tool="issue_refund", args_json='{"amount_cents":4000}')],
        claims=[pb.Claim(type="amount", fact_id="F2", value_json="4000")],
        attempt=1,
    )
    result = pb.CaseResult(
        api_version="1",
        case_id="case-1",
        items=[
            pb.ItemResult(
                kind=pb.ITEM_KIND_FACT,
                text="$40",
                span_start=14,
                span_end=17,
                status=pb.ITEM_STATUS_WRONG_VALUE,
                fact_id="F2",
                expected_json="5000",
                found_json="4000",
                reason="amount differs from the record",
            )
        ],
        unchecked_share=0.25,
        outcome=pb.OUTCOME_SEND,
        would_outcome=pb.OUTCOME_RETRY,
        watch=True,
    )

    assert pb.CaseCheckRequest.FromString(request.SerializeToString()) == request
    assert pb.CaseResult.FromString(result.SerializeToString()) == result


def test_unset_case_enums_are_unspecified_never_ok_or_send() -> None:
    """A missing status or outcome must never default to a value that lets work through."""
    assert pb.ItemResult().status == pb.ITEM_STATUS_UNSPECIFIED
    assert pb.ItemResult().kind == pb.ITEM_KIND_UNSPECIFIED
    assert pb.CaseResult().outcome == pb.OUTCOME_UNSPECIFIED
    assert pb.CaseResult().would_outcome == pb.OUTCOME_UNSPECIFIED
