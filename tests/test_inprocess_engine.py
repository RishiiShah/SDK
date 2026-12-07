"""In-process engine specifics. The shared rubric-call behaviour is in test_engine_contract.py."""

import sys

import pytest

from gatework.engines.inprocess import Requirement


def test_without_the_compiled_wheel_the_error_says_how_to_get_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "gatework_engine", None)
    from gatework.engines.inprocess import InProcessEngine

    with pytest.raises(ImportError, match="gatework-engine"):
        InProcessEngine()


def test_age_grows_with_the_clock_so_old_evidence_goes_stale() -> None:
    pytest.importorskip("gatework_engine")
    from gatework.engines.inprocess import InProcessEngine

    now = [1_000_000]
    engine = InProcessEngine(clock=lambda: now[0])
    engine.add_source("postgres.orders", [{"id": "1"}])
    engine.add_rubric(
        "r@v1", requires=[Requirement("postgres.orders", {"id": "1"}, max_age_secs=60)]
    )

    assert engine.check_sufficiency("r@v1", {}).status == "sufficient"
    now[0] += 61
    verdict = engine.check_sufficiency("r@v1", {})
    assert verdict.status == "insufficient"
    assert "stale" in verdict.missing[0].reason


def test_normalizations_and_quality_survive_the_round_trip() -> None:
    pytest.importorskip("gatework_engine")
    from gatework.engines.inprocess import InProcessEngine

    engine = InProcessEngine(clock=lambda: 1_000_000)
    engine.add_source(
        "postgres.orders",
        [{"id": "1", "total": "12.5"}],
        quality=0.75,
        normalizations=[("total", "cast text '12.5' to number")],
    )
    engine.add_rubric("r@v1", requires=[Requirement("postgres.orders", {"id": "1"})])
    [item] = engine.check_sufficiency("r@v1", {}).evidence
    assert item.quality == 0.75
    assert item.normalizations == ("total: cast text '12.5' to number",)


def test_inferred_only_evidence_never_blocks() -> None:
    pytest.importorskip("gatework_engine")
    from gatework.engines.inprocess import InProcessEngine

    engine = InProcessEngine(clock=lambda: 1_000_000)
    engine.add_source("postgres.orders", [{"id": "1"}], provenance="inferred")
    engine.add_rubric("r@v1", requires=[Requirement("postgres.orders", {"id": "1"})])
    verdict = engine.check_sufficiency("r@v1", {})
    assert verdict.status == "insufficient"
    assert verdict.blocking is False
