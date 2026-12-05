"""Context bundle and citation check: the agent answers from numbered evidence, cites each fact as
{E<n>.field}, and the SDK fills in the values and flags anything it cannot trace to the evidence."""

from typing import Any

import pytest
from pydantic import BaseModel

from gatework import AgentRequest, Bundle, Workflow, check_citations
from gatework.adapters.functions import agent_from_function
from gatework.engines.memory import InMemoryEngine, Requirement
from gatework.evidence import EvidenceItem, MissingItem, Provenance, Verdict

CTX = {"order_id": "8812", "region": "US"}


def make_engine() -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.add_source(
        "postgres.orders",
        [{"id": "8812", "total": 42.5, "status": "shipped", "ship": {"carrier": "DHL"}}],
    )
    engine.add_source("mongo.policies", [{"region": "US", "window_days": 30}])
    engine.add_rubric(
        "refund@v1",
        requires=[
            Requirement("postgres.orders", {"id": "{order_id}"}),
            Requirement("mongo.policies", {"region": "{region}"}),
        ],
    )
    return engine


def bundle() -> Bundle:
    return Bundle.from_verdict(make_engine().check_sufficiency("refund@v1", CTX))


class Reply(BaseModel):
    answer: str


def workflow(*, warn_mode: bool = False, max_retries: int = 0) -> Workflow:
    wf = Workflow("support", engine=make_engine(), warn_mode=warn_mode)
    wf.step(
        "answer",
        output=Reply,
        sufficiency="refund@v1",
        cite="answer",
        max_retries=max_retries,
    )
    return wf


# --- bundle ------------------------------------------------------------------------


def test_bundle_numbers_records_in_verdict_order() -> None:
    b = bundle()
    assert [(r.id, r.source) for r in b.records] == [
        ("E1", "postgres.orders"),
        ("E2", "mongo.policies"),
    ]
    assert b.records[0].fields["total"] == 42.5
    assert bundle() == b  # same verdict, same ids


def test_render_lists_records_and_missing_items() -> None:
    b = Bundle.from_verdict(
        Verdict(
            "insufficient",
            "refund",
            "v1",
            missing=(MissingItem("mongo.policies", "no record for region=EU"),),
            evidence=(EvidenceItem("postgres.orders", {"id": "8812"}, {"total": 42.5}),),
        )
    )
    text = b.render()
    assert 'E1 postgres.orders {"id": "8812"}: {"total": 42.5}' in text
    assert "- mongo.policies: no record for region=EU" in text


# --- check_citations ---------------------------------------------------------------


def test_placeholders_are_filled_from_the_evidence() -> None:
    result = check_citations(
        "Order {E1.id} is {E1.status} via {E1.ship.carrier}; total {E1.total}.", bundle()
    )
    assert result.ok, result.problems
    assert result.text == "Order 8812 is shipped via DHL; total 42.5."
    assert [f"{c.record}.{c.path}" for c in result.citations] == [
        "E1.id",
        "E1.status",
        "E1.ship.carrier",
        "E1.total",
    ]


def test_typed_numbers_outside_placeholders_are_uncited() -> None:
    result = check_citations("Refunds close after 14 days; total {E1.total}.", bundle())
    assert not result.ok
    assert result.problems == ("uncited fact '14'",)


def test_values_the_caller_supplied_are_not_uncited() -> None:
    result = check_citations("Order 8812 totals {E1.total}.", bundle(), known=CTX.values())
    assert result.ok, result.problems


def test_cited_step_accepts_the_context_identifier() -> None:
    result = workflow().run(lambda r: {"answer": "Order 8812: {E1.status}."}, "t", context=CTX)
    assert result.status == "completed"
    assert result.outputs["answer"].answer == "Order 8812: shipped."  # type: ignore[attr-defined]


def test_unknown_record_and_field_are_problems_and_left_visible() -> None:
    result = check_citations("{E9.total} and {E1.discount}", bundle())
    assert result.text == "{E9.total} and {E1.discount}"
    assert result.problems == (
        "{E9.total} cites a record that is not in the evidence",
        "{E1.discount}: postgres.orders has no field 'discount'",
    )


def test_citing_inferred_evidence_is_a_problem() -> None:
    b = Bundle.from_verdict(
        Verdict(
            "sufficient",
            "r",
            "v1",
            evidence=(
                EvidenceItem("crm.notes", {"id": "1"}, {"tier": "gold"}, Provenance.INFERRED),
            ),
        )
    )
    result = check_citations("Tier {E1.tier}", b)
    assert result.text == "Tier gold"
    assert result.problems == ("{E1.tier} cites inferred evidence from crm.notes",)


def test_text_without_digits_needs_no_citation() -> None:
    # Known limit: a fact without digits is not detected when it is not cited.
    assert check_citations("Your parcel went with DHL.", bundle()).ok


# --- workflow ----------------------------------------------------------------------


def test_cited_answer_is_filled_and_traced() -> None:
    def agent(bundle: Bundle) -> dict[str, Any]:
        assert bundle.record("E1") is not None
        return {"answer": "Order {E1.id} totals {E1.total}."}

    result = workflow().run(agent_from_function(agent), "where is my order?", context=CTX)
    assert result.status == "completed"
    assert result.outputs["answer"].answer == "Order 8812 totals 42.5."  # type: ignore[attr-defined]
    attempt = result.trace.records[0]["attempts"][0]
    assert attempt["citations"] == {"citations": ["E1.id", "E1.total"], "problems": []}


def test_uncited_fact_retries_with_the_reason_then_passes() -> None:
    answers = iter([{"answer": "Total 40.00."}, {"answer": "Total {E1.total}."}])
    seen: list[str | None] = []

    def agent(request: AgentRequest) -> Any:
        seen.append(request.feedback)
        return next(answers)

    result = workflow(max_retries=1).run(agent, "total?", context=CTX)
    assert result.status == "completed"
    assert seen == [None, "citation check: uncited fact '40.00'"]


def test_uncited_fact_escalates_when_retries_run_out() -> None:
    result = workflow().run(lambda r: {"answer": "Total 40.00."}, "total?", context=CTX)
    assert result.status == "escalated"
    assert result.reason == "retries exhausted: citation check: uncited fact '40.00'"


def test_warn_mode_records_without_enforcing() -> None:
    result = workflow(warn_mode=True).run(lambda r: {"answer": "Total 40.00."}, "t", context=CTX)
    assert result.status == "completed"
    attempt = result.trace.records[0]["attempts"][0]
    assert attempt["would_block"] is True
    assert attempt["citations"]["problems"] == ["uncited fact '40.00'"]


def test_cite_needs_sufficiency_and_a_declared_field() -> None:
    wf = Workflow("w", engine=make_engine())
    with pytest.raises(ValueError, match="sufficiency"):
        wf.step("a", output=Reply, cite="answer")
    with pytest.raises(ValueError, match="does not declare"):
        wf.step("b", output=Reply, sufficiency="refund@v1", cite="text")
