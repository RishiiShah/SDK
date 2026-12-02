"""Requirement 3: the in-memory engine mirrors engine semantics (missing, stale, conflicting)."""

import pytest

from gatework.engines.memory import InMemoryEngine, Requirement, UnknownRubricError
from gatework.evidence import RecordingEngine, UnknownSourceError


def make_engine(*, certified: bool = True) -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "8812", "days_since_delivery": 3}])
    engine.add_source("mongo.policies", [{"region": "US", "max_refund": 100, "window_days": 30}])
    engine.add_rubric(
        "refund-rubric@v3",
        requires=[
            Requirement("postgres.orders", {"id": "{order_id}"}),
            Requirement("mongo.policies", {"region": "{region}"}),
        ],
        certified=certified,
    )
    return engine


def test_get_and_exists_match_on_all_key_fields() -> None:
    engine = make_engine()
    assert engine.get("postgres.orders", id="8812") == {"id": "8812", "days_since_delivery": 3}
    assert engine.get("postgres.orders", id="nope") is None
    assert engine.exists("postgres.orders", id="8812") is True
    assert engine.exists("postgres.orders", id="nope") is False


def test_unknown_source_is_an_error_not_silently_absent() -> None:
    """A typo in a source name must not look like 'record not found'."""
    with pytest.raises(UnknownSourceError, match="postgres.nothing"):
        make_engine().exists("postgres.nothing", id="1")
    with pytest.raises(UnknownSourceError):
        make_engine().get("postgres.nothing", id="1")


def test_unregistered_source_in_a_rubric_is_reported_as_unavailable() -> None:
    engine = InMemoryEngine()
    engine.add_rubric("r@v1", requires=[Requirement("postgres.orders", {"id": "1"})])
    verdict = engine.check_sufficiency("r@v1", {})
    assert verdict.status == "insufficient"
    assert (
        verdict.missing[0].reason == "source unavailable: source 'postgres.orders' not registered"
    )


def test_sufficient_when_all_required_evidence_present() -> None:
    verdict = make_engine().check_sufficiency(
        "refund-rubric@v3", {"order_id": "8812", "region": "US"}
    )
    assert verdict.status == "sufficient"
    assert verdict.missing == ()
    assert (verdict.rubric_id, verdict.rubric_version) == ("refund-rubric", "v3")
    assert {e.source for e in verdict.evidence} == {"postgres.orders", "mongo.policies"}


def test_insufficient_lists_each_missing_item() -> None:
    verdict = make_engine().check_sufficiency(
        "refund-rubric@v3", {"order_id": "8812", "region": "EU"}
    )
    assert verdict.status == "insufficient"
    assert [m.source for m in verdict.missing] == ["mongo.policies"]
    assert "region" in verdict.missing[0].reason


def test_missing_context_variable_is_reported_not_raised() -> None:
    verdict = make_engine().check_sufficiency("refund-rubric@v3", {"region": "US"})
    assert verdict.status == "insufficient"
    assert "order_id" in verdict.missing[0].reason


def test_stale_evidence_counts_as_missing() -> None:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "1"}], freshness_secs=7200)
    engine.add_rubric(
        "r@v1", requires=[Requirement("postgres.orders", {"id": "1"}, max_age_secs=3600)]
    )
    verdict = engine.check_sufficiency("r@v1", {})
    assert verdict.status == "insufficient"
    assert "stale" in verdict.missing[0].reason


def test_conflicting_records_are_insufficient_not_a_guess() -> None:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "1", "total": 10}, {"id": "1", "total": 99}])
    engine.add_rubric("r@v1", requires=[Requirement("postgres.orders", {"id": "1"})])
    verdict = engine.check_sufficiency("r@v1", {})
    assert verdict.status == "insufficient"
    assert "conflict" in verdict.missing[0].reason


def test_identical_duplicate_records_are_not_a_conflict() -> None:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "1", "total": 10}, {"id": "1", "total": 10}])
    engine.add_rubric("r@v1", requires=[Requirement("postgres.orders", {"id": "1"})])
    assert engine.check_sufficiency("r@v1", {}).status == "sufficient"


def test_only_certified_rubrics_are_blocking() -> None:
    ctx = {"order_id": "8812", "region": "EU"}
    assert make_engine(certified=True).check_sufficiency("refund-rubric@v3", ctx).blocking
    assert not make_engine(certified=False).check_sufficiency("refund-rubric@v3", ctx).blocking


def test_unknown_rubric_is_an_error_not_insufficient() -> None:
    with pytest.raises(UnknownRubricError, match="nope@v1"):
        make_engine().check_sufficiency("nope@v1", {})


def test_verdicts_are_deterministic() -> None:
    engine = make_engine()
    ctx = {"order_id": "8812", "region": "EU"}
    assert engine.check_sufficiency("refund-rubric@v3", ctx) == engine.check_sufficiency(
        "refund-rubric@v3", ctx
    )


def test_recording_engine_captures_evidence_reads() -> None:
    recorder = RecordingEngine(make_engine())
    recorder.get("postgres.orders", id="8812")
    recorder.exists("postgres.orders", id="nope")
    assert [(e["op"], e["source"], e["found"]) for e in recorder.reads] == [
        ("get", "postgres.orders", True),
        ("exists", "postgres.orders", False),
    ]
    recorder.reset()
    assert recorder.reads == []
