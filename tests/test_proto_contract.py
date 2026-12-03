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
