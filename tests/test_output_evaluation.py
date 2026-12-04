"""Requirement B4: the rubric can define what a correct answer looks like (`outputs`), and every
engine client evaluates it the same way; the workflow gate enforces it."""

from collections.abc import Iterator
from typing import Any

import pytest
from pydantic import BaseModel

from gatework import AgentRequest, Workflow
from gatework.engines.grpc import GrpcEngine
from gatework.engines.memory import InMemoryEngine, OutputRule, Requirement
from gatework.evidence import EngineClient, UnknownRubricError
from tests import fake_engine_server

CTX = {"order_id": "8812", "region": "US"}


def populate(engine: Any) -> Any:
    engine.add_source("postgres.orders", [{"id": "8812", "days": 3}])
    engine.add_source("mongo.policies", [{"region": "US", "max_refund": 100}])
    engine.add_rubric(
        "refund-rubric@v3",
        requires=[
            Requirement("postgres.orders", {"id": "{order_id}"}),
            Requirement("mongo.policies", {"region": "{region}"}),
        ],
        outputs=[
            OutputRule(
                "output.order_id == evidence['postgres.orders'].id",
                "block",
                "the answer names a different order",
            ),
            OutputRule(
                "output.refund_amount <= evidence['mongo.policies'].max_refund",
                "escalate",
                "refund above the policy maximum",
            ),
        ],
    )
    return engine


@pytest.fixture(params=["memory", "grpc", "inprocess"])
def engine(request: pytest.FixtureRequest) -> Iterator[EngineClient]:
    if request.param == "inprocess":
        pytest.importorskip("gatework_engine")
        from gatework.engines.inprocess import InProcessEngine

        yield populate(InProcessEngine(clock=lambda: 1_000_000))
        return
    inner = populate(InMemoryEngine())
    if request.param == "memory":
        yield inner
        return
    with fake_engine_server.serve(inner) as (target, _):
        client = GrpcEngine(target)
        yield client
        client.close()


def test_a_correct_answer_passes(engine: EngineClient) -> None:
    v = engine.evaluate_output("refund-rubric@v3", CTX, {"order_id": "8812", "refund_amount": 50})
    assert v.decision == "pass"
    assert v.reason == ""
    assert v.blocking is True


def test_the_first_failing_check_decides(engine: EngineClient) -> None:
    v = engine.evaluate_output("refund-rubric@v3", CTX, {"order_id": "0000", "refund_amount": 50})
    assert (v.decision, v.reason) == ("block", "the answer names a different order")
    v = engine.evaluate_output("refund-rubric@v3", CTX, {"order_id": "8812", "refund_amount": 500})
    assert (v.decision, v.reason) == ("escalate", "refund above the policy maximum")


def test_an_output_that_cannot_be_judged_escalates(engine: EngineClient) -> None:
    v = engine.evaluate_output("refund-rubric@v3", CTX, {"refund_amount": 1})
    assert v.decision == "escalate"
    assert "could not run" in v.reason


def test_missing_evidence_escalates_with_the_missing_items(engine: EngineClient) -> None:
    v = engine.evaluate_output(
        "refund-rubric@v3", {"order_id": "8812", "region": "EU"}, {"order_id": "8812"}
    )
    assert v.decision == "escalate"
    assert [m.reason for m in v.missing] == ["no record for region=EU"]


def test_unknown_rubric_raises(engine: EngineClient) -> None:
    with pytest.raises(UnknownRubricError):
        engine.evaluate_output("nope@v1", CTX, {})


# --- the gate uses it ----------------------------------------------------------------------------


class Answer(BaseModel):
    order_id: str
    refund_amount: float


def workflow(engine: EngineClient, **kwargs: Any) -> Workflow:
    wf = Workflow("refund-bot", engine=engine, **kwargs)
    wf.step("lookup", sufficiency="refund-rubric@v3")
    wf.step("answer", output=Answer, output_rubric="refund-rubric@v3", max_retries=1)
    return wf


def agent(*answers: dict[str, Any]) -> Any:
    it = iter(answers)
    return lambda request: next(it)


def test_a_wrong_answer_is_retried_with_the_rubrics_reason_then_passes() -> None:
    seen: list[str | None] = []

    def scripted(request: AgentRequest) -> Any:
        seen.append(request.feedback)
        return {"order_id": "0000" if request.attempt == 0 else "8812", "refund_amount": 50}

    result = workflow(populate(InMemoryEngine())).run(agent=scripted, task="t", context=CTX)
    assert result.status == "completed"
    assert seen == [None, "the answer names a different order"]
    attempt = result.trace.records[1]["attempts"][0]
    assert attempt["output_check"] == {
        "decision": "block",
        "reason": "the answer names a different order",
        "check": "output.order_id == evidence['postgres.orders'].id",
        "rubric": "refund-rubric@v3",
        "blocking": True,
    }


def test_an_escalating_output_check_escalates_without_retry() -> None:
    result = workflow(populate(InMemoryEngine())).run(
        agent=agent({"order_id": "8812", "refund_amount": 500}), task="t", context=CTX
    )
    assert result.status == "escalated"
    assert result.reason == "refund above the policy maximum"


def test_python_rules_still_run_and_run_first() -> None:
    from gatework import Block, rule

    @rule
    def never(out: Answer) -> Block:
        return Block("python says no")

    wf = Workflow("w", engine=populate(InMemoryEngine()))
    wf.step("answer", output=Answer, rules=[never], output_rubric="refund-rubric@v3")
    result = wf.run(agent=agent({"order_id": "0000", "refund_amount": 1}), task="t", context=CTX)
    assert result.reason is not None and "python says no" in result.reason


def test_an_uncertified_output_rubric_is_advisory() -> None:
    engine = populate(InMemoryEngine())
    engine.add_rubric(
        "draft@v1",
        requires=[Requirement("postgres.orders", {"id": "{order_id}"})],
        outputs=[OutputRule("output.order_id == 'never'", "block", "draft says no")],
        certified=False,
    )
    wf = Workflow("w", engine=engine)
    wf.step("answer", output=Answer, output_rubric="draft@v1")
    result = wf.run(agent=agent({"order_id": "8812", "refund_amount": 1}), task="t", context=CTX)
    assert result.status == "completed"
    check = result.trace.records[0]["attempts"][0]["output_check"]
    assert check["decision"] == "block" and check["blocking"] is False


def test_warn_mode_records_but_does_not_enforce_output_checks() -> None:
    result = workflow(populate(InMemoryEngine()), warn_mode=True).run(
        agent=agent({"order_id": "0000", "refund_amount": 50}), task="t", context=CTX
    )
    assert result.status == "completed"
    attempt = result.trace.records[1]["attempts"][0]
    assert attempt["would_block"] is True and attempt["output_check"]["decision"] == "block"


def test_engine_outage_during_output_evaluation_fails_closed() -> None:
    from gatework.evidence import EngineUnavailableError, OutputVerdict

    class Down(InMemoryEngine):
        def evaluate_output(
            self,
            rubric_ref: str,
            context: dict[str, Any],
            output: dict[str, Any],
            *,
            verification: str = "legacy",
        ) -> OutputVerdict:
            raise EngineUnavailableError("connection refused")

    wf = Workflow("w", engine=populate(Down()))
    wf.step("answer", output=Answer, output_rubric="refund-rubric@v3")
    result = wf.run(agent=agent({"order_id": "8812", "refund_amount": 1}), task="t", context=CTX)
    assert result.status == "escalated"
    assert result.reason is not None and "engine unavailable" in result.reason


def test_output_rubric_without_an_engine_is_a_configuration_error() -> None:
    wf = Workflow("w")
    wf.step("answer", output=Answer, output_rubric="refund-rubric@v3")
    with pytest.raises(ValueError, match="engine"):
        wf.run(agent=agent({}), task="t")


def test_output_rubric_needs_an_output_contract() -> None:
    with pytest.raises(ValueError, match="output"):
        Workflow("w").step("answer", output_rubric="refund-rubric@v3")
