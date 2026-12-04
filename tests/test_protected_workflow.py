"""Protected steps (F02, F04, F05): setup rules, strict post-check, commit gating, trace."""

from dataclasses import replace
from typing import Any

import pytest
from pydantic import BaseModel

from gatework import AgentRequest, Block, Workflow, rule
from gatework.engines.memory import InMemoryEngine, OutputRule, Requirement
from gatework.evidence import UnsupportedCapabilityError
from gatework.workflow import Release


class OrderAnswer(BaseModel):
    order_id: str
    amount: float


def make_engine(*, with_checks: bool = True) -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "A"}])
    engine.add_rubric(
        "orders@v1",
        requires=[Requirement("postgres.orders", {"id": "{order_id}"})],
        outputs=[OutputRule("output.amount <= 10", "block", "over limit")] if with_checks else (),
    )
    return engine


@rule
def order_exists(out: OrderAnswer, ev: Any = None) -> Block | None:
    if not ev.exists("postgres.orders", id=out.order_id):
        return Block(f"order not found: {out.order_id}")
    return None


def protected_workflow(
    engine: Any,
    *,
    commit: Any = None,
    rules: tuple[Any, ...] = (),
    max_retries: int = 0,
) -> Workflow:
    wf = Workflow("orders", engine=engine)
    wf.step(
        "answer",
        output=OrderAnswer,
        sufficiency="orders@v1",
        output_rubric="orders@v1",
        rules=rules,
        max_retries=max_retries,
        protected=True,
        commit=commit,
    )
    return wf


class LegacyEngine:
    """Predates strict reads: no read(), so it is not a StrictEngineClient."""

    def __init__(self, inner: InMemoryEngine) -> None:
        self._inner = inner

    def check_sufficiency(self, rubric_ref: str, context: dict[str, Any]) -> Any:
        return self._inner.check_sufficiency(rubric_ref, context)

    def evaluate_output(
        self, rubric_ref: str, context: dict[str, Any], output: dict[str, Any], **_: Any
    ) -> Any:
        return self._inner.evaluate_output(rubric_ref, context, output)

    def get(self, source: str, **key: Any) -> Any:
        return self._inner.get(source, **key)

    def exists(self, source: str, **key: Any) -> bool:
        return self._inner.exists(source, **key)


class LegacyVerdicts(InMemoryEngine):
    """Strict reads work, but the output verdict says it ran legacy."""

    def evaluate_output(
        self, rubric_ref: str, context: dict[str, Any], output: dict[str, Any], **kwargs: Any
    ) -> Any:
        verdict = super().evaluate_output(rubric_ref, context, output, **kwargs)
        return replace(verdict, verification="legacy")


class RaisingVerdicts(InMemoryEngine):
    def evaluate_output(
        self, rubric_ref: str, context: dict[str, Any], output: dict[str, Any], **kwargs: Any
    ) -> Any:
        raise UnsupportedCapabilityError("no strict verification")


def answer(amount: float = 5.0) -> dict[str, Any]:
    return {"order_id": "A", "amount": amount}


CTX = {"order_id": "A"}


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (
            lambda e: Workflow("w", engine=e).step(
                "s", output=OrderAnswer, output_rubric="orders@v1", protected=True
            ),
            "needs sufficiency",
        ),
        (
            lambda e: Workflow("w", engine=e).step(
                "s", output=OrderAnswer, sufficiency="orders@v1", protected=True
            ),
            "needs sufficiency",
        ),
        (
            lambda e: Workflow("w", engine=e).step(
                "s", sufficiency="orders@v1", output_rubric="orders@v1", protected=True
            ),
            "output_rubric needs",
        ),
        (
            lambda e: Workflow("w", engine=e).step(
                "s",
                output=OrderAnswer,
                sufficiency="orders",
                output_rubric="orders@v1",
                protected=True,
            ),
            "pinned as id@version",
        ),
        (
            lambda e: Workflow("w", engine=e).step(
                "s",
                output=OrderAnswer,
                sufficiency="orders@v1",
                output_rubric="@v1",
                protected=True,
            ),
            "pinned as id@version",
        ),
        (
            lambda e: Workflow("w", engine=e, warn_mode=True).step(
                "s",
                output=OrderAnswer,
                sufficiency="orders@v1",
                output_rubric="orders@v1",
                protected=True,
            ),
            "warn mode",
        ),
        (
            lambda e: Workflow("w", engine=LegacyEngine(e)).step(
                "s",
                output=OrderAnswer,
                sufficiency="orders@v1",
                output_rubric="orders@v1",
                protected=True,
            ),
            "strict reads",
        ),
        (
            lambda e: Workflow("w", engine=None).step(
                "s",
                output=OrderAnswer,
                sufficiency="orders@v1",
                output_rubric="orders@v1",
                protected=True,
            ),
            "strict reads",
        ),
        (
            lambda e: Workflow("w", engine=e).step("s", output=OrderAnswer, commit=lambda r: None),
            "protected=True",
        ),
    ],
)
def test_protected_setup_rejects_unverifiable_configuration(build: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        build(make_engine())


def test_protected_setup_accepts_a_complete_strict_configuration() -> None:
    protected_workflow(make_engine(), commit=lambda r: None)


def test_deletion_after_precheck_withholds_answer_and_skips_commit() -> None:
    engine = make_engine()
    commits: list[Release] = []

    def agent(request: AgentRequest) -> dict[str, Any]:
        engine.add_source("postgres.orders", [])  # record deleted between precheck and post-check
        return answer()

    result = protected_workflow(engine, commit=commits.append, rules=(order_exists,)).run(
        agent=agent, task="t", context=CTX
    )
    assert result.status == "escalated"
    assert "answer" not in result.outputs
    assert commits == []
    assert result.released == {}


def test_deletion_is_caught_by_the_strict_output_check_alone() -> None:
    engine = make_engine()

    def agent(request: AgentRequest) -> dict[str, Any]:
        engine.add_source("postgres.orders", [])
        return answer()

    result = protected_workflow(engine).run(agent=agent, task="t", context=CTX)
    assert result.status == "escalated"
    (record,) = result.trace.records
    missing = record["attempts"][0]["output_check"]["missing"]
    assert any("postgres.orders" in m for m in missing)


def test_protected_rules_read_authoritatively() -> None:
    result = protected_workflow(make_engine(), rules=(order_exists,)).run(
        agent=lambda r: answer(), task="t", context=CTX
    )
    assert result.status == "completed"
    (record,) = result.trace.records
    reads = record["attempts"][0]["evidence_reads"]
    assert reads and all(read["read_mode"] == "authoritative" for read in reads)


def test_empty_output_checks_escalate_a_protected_step() -> None:
    engine = make_engine(with_checks=False)
    commits: list[Release] = []
    result = protected_workflow(engine, commit=commits.append).run(
        agent=lambda r: answer(), task="t", context=CTX
    )
    assert result.status == "escalated"
    assert commits == []


def test_non_strict_verdict_escalates_with_unsupported_capability() -> None:
    engine = LegacyVerdicts()
    engine.add_source("postgres.orders", [{"id": "A"}])
    engine.add_rubric(
        "orders@v1",
        requires=[Requirement("postgres.orders", {"id": "{order_id}"})],
        outputs=[OutputRule("output.amount <= 10", "block", "over limit")],
    )
    commits: list[Release] = []
    result = protected_workflow(engine, commit=commits.append).run(
        agent=lambda r: answer(), task="t", context=CTX
    )
    assert result.status == "escalated"
    assert result.reason is not None and "unsupported capability" in result.reason
    assert commits == []
    assert result.trace.records[0]["attempts"][0]["output_check"]["verification"] == "legacy"


def test_engine_raising_unsupported_capability_escalates() -> None:
    engine = RaisingVerdicts()
    engine.add_source("postgres.orders", [{"id": "A"}])
    engine.add_rubric(
        "orders@v1",
        requires=[Requirement("postgres.orders", {"id": "{order_id}"})],
        outputs=[OutputRule("output.amount <= 10", "block", "over limit")],
    )
    result = protected_workflow(engine).run(agent=lambda r: answer(), task="t", context=CTX)
    assert result.status == "escalated"
    assert result.reason is not None and "unsupported capability" in result.reason


def test_commit_runs_once_on_pass_with_the_verified_release() -> None:
    commits: list[Release] = []

    def commit(release: Release) -> dict[str, Any]:
        commits.append(release)
        return {"id": "r1"}

    result = protected_workflow(make_engine(), commit=commit).run(
        agent=lambda r: answer(), task="t", context=CTX, run_id="run1"
    )
    assert result.status == "completed"
    (release,) = commits
    assert release.value == OrderAnswer(order_id="A", amount=5.0)
    assert release.operation_id == "run1:answer"
    assert release.rubric_ref == "orders@v1"
    assert dict(release.scope) == CTX
    assert result.released == {"answer": release}
    attempt = result.trace.records[0]["attempts"][0]
    assert attempt["execution"] == {"status": "committed", "receipt": {"id": "r1"}}


def test_rejected_proposal_never_commits_even_after_retry() -> None:
    commits: list[Release] = []
    agent_calls: list[int] = []

    def agent(request: AgentRequest) -> dict[str, Any]:
        agent_calls.append(request.attempt)
        return answer(amount=50.0)

    result = protected_workflow(make_engine(), commit=commits.append, max_retries=1).run(
        agent=agent, task="t", context=CTX
    )
    assert result.status == "escalated"
    assert agent_calls == [0, 1]
    assert commits == []


def test_retry_then_pass_commits_exactly_once() -> None:
    commits: list[Release] = []
    outputs = [answer(amount=50.0), answer(amount=5.0)]
    result = protected_workflow(make_engine(), commit=commits.append, max_retries=1).run(
        agent=lambda r: outputs.pop(0), task="t", context=CTX
    )
    assert result.status == "completed"
    assert len(commits) == 1 and commits[0].value == OrderAnswer(order_id="A", amount=5.0)


def test_commit_exception_escalates_and_is_never_retried() -> None:
    calls: list[Release] = []

    def commit(release: Release) -> None:
        calls.append(release)
        raise RuntimeError("store unavailable")

    agent_calls: list[int] = []

    def agent(request: AgentRequest) -> dict[str, Any]:
        agent_calls.append(request.attempt)
        return answer()

    result = protected_workflow(make_engine(), commit=commit, max_retries=2).run(
        agent=agent, task="t", context=CTX
    )
    assert result.status == "escalated"
    assert result.reason == "commit failed: store unavailable"
    assert len(calls) == 1 and agent_calls == [0]
    assert result.released == {}
    attempt = result.trace.records[0]["attempts"][0]
    assert attempt["execution"] == {"status": "failed", "error": "RuntimeError: store unavailable"}


def test_protected_trace_records_post_check_evidence() -> None:
    result = protected_workflow(make_engine(), commit=lambda r: None).run(
        agent=lambda r: answer(), task="t", context=CTX
    )
    check = result.trace.records[0]["attempts"][0]["output_check"]
    assert check["verification"] == "strict"
    assert [e["source"] for e in check["evidence"]] == ["postgres.orders"]
    assert check["missing"] == []
