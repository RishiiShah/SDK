"""Requirements 1, 2, 3, 4: workflow orchestration end to end with the in-memory engine."""

import copy
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import BaseModel

from gatework import AgentRequest, Block, Escalate, Workflow, rule
from gatework.engines.memory import InMemoryEngine, Requirement
from gatework.evidence import EngineUnavailableError, OutputVerdict, UnknownRubricError, Verdict
from gatework.trace import input_hash
from gatework.workflow import TransitionError


class RefundAnswer(BaseModel):
    order_id: str
    refund_amount: float
    policy_id: str


def make_engine(*, certified: bool = True) -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "8812", "days_since_delivery": 3}])
    engine.add_source(
        "mongo.policies", [{"id": "p-us", "region": "US", "max_refund": 100, "window_days": 30}]
    )
    engine.add_rubric(
        "refund-rubric@v3",
        requires=[
            Requirement("postgres.orders", {"id": "{order_id}"}),
            Requirement("mongo.policies", {"region": "{region}"}),
        ],
        certified=certified,
    )
    return engine


def build(engine: InMemoryEngine, **kwargs: Any) -> Workflow:
    @rule
    def order_exists(out: RefundAnswer, ev: Any = None) -> Block | None:
        if not ev.exists("postgres.orders", id=out.order_id):
            return Block(f"Order not found: {out.order_id}")
        return None

    @rule
    def within_policy(out: RefundAnswer, ev: Any = None) -> Escalate | None:
        order = ev.get("postgres.orders", id=out.order_id)
        policy = ev.get("mongo.policies", id=out.policy_id)
        if out.refund_amount > policy["max_refund"]:
            return Escalate("Refund outside policy", evidence=[order, policy])
        return None

    wf = Workflow("refund-bot", engine=engine, **kwargs)
    wf.step("lookup", sufficiency="refund-rubric@v3")
    wf.step("answer", output=RefundAnswer, rules=[order_exists, within_policy], max_retries=1)
    return wf


class ScriptedAgent:
    def __init__(self, *outputs: Any) -> None:
        self.outputs = list(outputs)
        self.requests: list[AgentRequest] = []

    def __call__(self, request: AgentRequest) -> Any:
        self.requests.append(request)
        return self.outputs.pop(0)


GOOD = {"order_id": "8812", "refund_amount": 50.0, "policy_id": "p-us"}
CTX_US = {"order_id": "8812", "region": "US"}
CTX_EU = {"order_id": "8812", "region": "EU"}


def test_happy_path_completes_and_traces_each_step() -> None:
    agent = ScriptedAgent(GOOD)
    result = build(make_engine()).run(agent=agent, task="refund 8812", context=CTX_US)

    assert result.status == "completed"
    assert result.outputs["answer"] == RefundAnswer(**GOOD)
    steps = [r["step"] for r in result.trace.records]
    assert steps == ["lookup", "answer"]
    lookup, answer = result.trace.records
    assert lookup["sufficiency"] == "sufficient"
    assert lookup["rubric"] == "refund-rubric@v3"
    assert answer["outcome"] == "allow"
    assert [r["rule"] for r in answer["attempts"][0]["rule_results"]] == [
        "order_exists",
        "within_policy",
    ]


def test_insufficient_context_abstains_before_the_model_acts() -> None:
    agent = ScriptedAgent(GOOD)
    result = build(make_engine()).run(agent=agent, task="refund 8812", context=CTX_EU)

    assert result.status == "escalated"
    assert agent.requests == []  # Requirement 3.2: the model never ran
    line = result.trace.records[0]
    assert line["step"] == "lookup"
    assert line["sufficiency"] == "insufficient"
    assert line["missing"] == ["mongo.policies: no record for region=EU"]
    assert line["next"] == "escalate"
    assert result.reason is not None
    assert "mongo.policies" in result.reason


def test_on_insufficient_abstain_ends_run_as_abstained() -> None:
    wf = Workflow("w", engine=make_engine())
    wf.step("lookup", sufficiency="refund-rubric@v3", on_insufficient="abstain")
    result = wf.run(agent=ScriptedAgent(), task="t", context=CTX_EU)
    assert result.status == "abstained"
    assert result.trace.records[0]["next"] == "abstain"


def test_advisory_verdict_from_uncertified_rubric_does_not_stop_the_run() -> None:
    agent = ScriptedAgent(GOOD)
    result = build(make_engine(certified=False)).run(agent=agent, task="t", context=CTX_EU)
    assert result.status == "completed"
    line = result.trace.records[0]
    assert line["sufficiency"] == "insufficient"
    assert line["blocking"] is False
    assert line["advisory"] is True
    assert line["next"] == "answer"


def test_block_retries_with_rule_reason_then_passes() -> None:
    bad = {**GOOD, "order_id": "0000"}
    agent = ScriptedAgent(bad, GOOD)
    result = build(make_engine()).run(agent=agent, task="t", context=CTX_US)

    assert result.status == "completed"
    assert agent.requests[0].feedback is None
    assert agent.requests[1].feedback == "Order not found: 0000"
    assert agent.requests[1].attempt == 1
    attempts = result.trace.records[1]["attempts"]
    assert [a["action"] for a in attempts] == ["retry", "allow"]


def test_retries_exhausted_escalates() -> None:
    bad = {**GOOD, "order_id": "0000"}
    result = build(make_engine()).run(agent=ScriptedAgent(bad, bad), task="t", context=CTX_US)
    assert result.status == "escalated"
    assert result.reason is not None
    assert "retries exhausted" in result.reason
    assert result.trace.records[1]["outcome"] == "escalate"


def test_escalate_rule_stops_without_retry() -> None:
    big = {**GOOD, "refund_amount": 5000.0}
    agent = ScriptedAgent(big, GOOD)
    result = build(make_engine()).run(agent=agent, task="t", context=CTX_US)
    assert result.status == "escalated"
    assert len(agent.requests) == 1
    assert result.reason == "Refund outside policy"


def test_contract_violation_is_retried_with_error_as_feedback() -> None:
    agent = ScriptedAgent({"order_id": "8812", "extra": 1}, GOOD)
    result = build(make_engine()).run(agent=agent, task="t", context=CTX_US)
    assert result.status == "completed"
    feedback = agent.requests[1].feedback
    assert feedback is not None
    assert "extra" in feedback


def test_evidence_read_by_rules_is_recorded_in_the_trace() -> None:
    result = build(make_engine()).run(agent=ScriptedAgent(GOOD), task="t", context=CTX_US)
    reads = result.trace.records[1]["attempts"][0]["evidence_reads"]
    assert {(r["op"], r["source"]) for r in reads} == {
        ("exists", "postgres.orders"),
        ("get", "postgres.orders"),
        ("get", "mongo.policies"),
    }


def test_warn_mode_allows_and_records_would_be_block() -> None:
    @rule
    def never_ok(out: RefundAnswer) -> Block:
        return Block("always wrong")

    wf = Workflow("w", engine=make_engine(), warn_mode=True)
    wf.step("answer", output=RefundAnswer, rules=[never_ok])
    result = wf.run(agent=ScriptedAgent(GOOD), task="t")
    assert result.status == "completed"
    attempt = result.trace.records[0]["attempts"][0]
    assert attempt["would_block"] is True
    assert attempt["rule_results"][0]["outcome"] == "block"


def test_same_inputs_give_the_same_trace_apart_from_timing() -> None:
    def run() -> list[dict[str, Any]]:
        res = build(make_engine()).run(
            agent=ScriptedAgent(GOOD), task="t", context=CTX_US, run_id="r_fixed"
        )
        return [
            {k: v for k, v in r.items() if k not in {"timing_ms", "sufficiency_ms"}}
            for r in res.trace.records
        ]

    assert run() == run()


def test_engine_unavailable_fails_closed_with_escalation() -> None:
    class Down(InMemoryEngine):
        def check_sufficiency(self, rubric_ref: str, context: dict[str, Any]) -> Verdict:
            raise EngineUnavailableError("connection refused")

    agent = ScriptedAgent(GOOD)
    result = build(Down()).run(agent=agent, task="t", context=CTX_US)
    assert result.status == "escalated"
    assert agent.requests == []
    assert result.reason is not None
    assert "engine unavailable" in result.reason


def test_unknown_rubric_raises() -> None:
    wf = Workflow("w", engine=make_engine())
    wf.step("lookup", sufficiency="nope@v1")
    with pytest.raises(UnknownRubricError):
        wf.run(agent=ScriptedAgent(), task="t")


def test_sufficiency_without_engine_is_a_configuration_error() -> None:
    wf = Workflow("w")
    wf.step("lookup", sufficiency="refund-rubric@v3")
    with pytest.raises(ValueError, match="engine"):
        wf.run(agent=ScriptedAgent(), task="t")


# --- transitions (Requirement 1.1, 1.2) -------------------------------------------


def test_steps_run_in_declaration_order_by_default() -> None:
    wf = Workflow("w")
    wf.step("a")
    wf.step("b")
    wf.step("c")
    assert [r["step"] for r in wf.run(agent=ScriptedAgent(), task="t").trace.records] == [
        "a",
        "b",
        "c",
    ]


def test_undeclared_transition_is_rejected_naming_the_pair() -> None:
    wf = Workflow("w")
    wf.step("a", next=lambda result: "c")
    wf.step("b")
    wf.step("c")
    with pytest.raises(TransitionError, match="a -> c"):
        wf.run(agent=ScriptedAgent(), task="t")


def test_declared_extra_transition_is_allowed() -> None:
    wf = Workflow("w")
    wf.step("a", next=lambda result: "c")
    wf.step("b")
    wf.step("c")
    wf.allow("a", "c")
    steps = [r["step"] for r in wf.run(agent=ScriptedAgent(), task="t").trace.records]
    assert steps == ["a", "c"]


def test_transition_to_unknown_step_is_rejected() -> None:
    wf = Workflow("w")
    wf.step("a")
    with pytest.raises(TransitionError, match="unknown step"):
        wf.allow("a", "zzz")


def test_duplicate_step_names_are_rejected() -> None:
    wf = Workflow("w")
    wf.step("a")
    with pytest.raises(ValueError, match="duplicate"):
        wf.step("a")


def test_empty_workflow_cannot_run() -> None:
    with pytest.raises(ValueError, match="no steps"):
        Workflow("w").run(agent=ScriptedAgent(), task="t")


def test_transition_loops_are_stopped() -> None:
    wf = Workflow("w")
    wf.step("a", next=lambda result: "a")
    wf.allow("a", "a")
    with pytest.raises(TransitionError, match="loop"):
        wf.run(agent=ScriptedAgent(), task="t")


def test_negative_max_retries_is_rejected() -> None:
    with pytest.raises(ValueError, match="max_retries"):
        Workflow("w").step("a", max_retries=-1)


def test_sufficiency_call_latency_is_recorded_in_the_trace() -> None:
    ticks = iter(float(i) / 1000 for i in range(100))
    wf = Workflow("w", engine=make_engine(), clock=lambda: next(ticks))
    wf.step("lookup", sufficiency="refund-rubric@v3")
    result = wf.run(agent=ScriptedAgent(), task="t", context=CTX_US)
    line = result.trace.records[0]
    assert isinstance(line["sufficiency_ms"], float)
    assert line["sufficiency_ms"] > 0


def test_warn_mode_records_a_blocking_insufficient_verdict_and_keeps_going() -> None:
    agent = ScriptedAgent(GOOD)
    result = build(make_engine(), warn_mode=True).run(agent=agent, task="t", context=CTX_EU)

    assert result.status == "completed"
    assert len(agent.requests) == 1  # the model ran despite the insufficient verdict
    line = result.trace.records[0]
    assert line["sufficiency"] == "insufficient"
    assert line["blocking"] is True
    assert line["would_block"] is True
    assert line["advisory"] is False  # advisory means "uncertified"; this rubric is certified
    assert line["next"] == "answer"


def test_enforcing_mode_still_stops_and_does_not_flag_would_block() -> None:
    result = build(make_engine()).run(agent=ScriptedAgent(GOOD), task="t", context=CTX_EU)
    assert result.status == "escalated"
    assert result.trace.records[0]["would_block"] is False


def test_sufficient_verdicts_never_set_would_block() -> None:
    result = build(make_engine(), warn_mode=True).run(
        agent=ScriptedAgent(GOOD), task="t", context=CTX_US
    )
    assert result.trace.records[0]["would_block"] is False


# --- F01: agent edits to request.context never change the verified scope ---------------------


class OrderAnswer(BaseModel):
    order_id: str
    amount: float


class OrderEngine:
    """Sufficient for any context. Judges an answer against the order the output check receives."""

    def __init__(self, key: Callable[[dict[str, Any]], str] = lambda ctx: ctx["order_id"]) -> None:
        self.key = key
        self.judged: list[dict[str, Any]] = []

    def check_sufficiency(self, rubric_ref: str, context: dict[str, Any]) -> Verdict:
        return Verdict("sufficient", "orders", "v1", blocking=True)

    def evaluate_output(
        self,
        rubric_ref: str,
        context: dict[str, Any],
        output: dict[str, Any],
        *,
        verification: str = "legacy",
    ) -> OutputVerdict:
        self.judged.append(copy.deepcopy(context))
        ok = output["order_id"] == self.key(context)
        return OutputVerdict("pass" if ok else "block", "orders", "v1", blocking=True)

    def get(self, source: str, **key: Any) -> dict[str, Any] | None:
        return None

    def exists(self, source: str, **key: Any) -> bool:
        return False


def order_workflow(engine: OrderEngine, *, max_retries: int = 0) -> Workflow:
    wf = Workflow("orders", engine=engine)
    wf.step("lookup", sufficiency="orders")
    wf.step("answer", output=OrderAnswer, output_rubric="orders", max_retries=max_retries)
    return wf


def test_agent_edits_to_its_request_do_not_change_the_verified_order() -> None:
    engine = OrderEngine()
    caller_context = {"order_id": "A"}

    def agent(request: AgentRequest) -> dict[str, Any]:
        request.context["order_id"] = "B"
        return {"order_id": "B", "amount": 99.0}

    result = order_workflow(engine).run(agent=agent, task="t", context=caller_context)
    assert result.status == "escalated"
    assert "answer" not in result.outputs
    assert engine.judged == [{"order_id": "A"}]
    assert caller_context == {"order_id": "A"}


def test_nested_edits_to_request_context_do_not_change_the_verified_scope() -> None:
    engine = OrderEngine(key=lambda ctx: ctx["order"]["id"])

    def agent(request: AgentRequest) -> dict[str, Any]:
        request.context["order"]["id"] = "B"
        return {"order_id": "B", "amount": 99.0}

    result = order_workflow(engine).run(agent=agent, task="t", context={"order": {"id": "A"}})
    assert result.status == "escalated"
    assert engine.judged == [{"order": {"id": "A"}}]


def test_a_retry_starts_from_the_original_scope_not_the_failed_attempt() -> None:
    seen: list[dict[str, Any]] = []

    def agent(request: AgentRequest) -> dict[str, Any]:
        seen.append(copy.deepcopy(request.context))
        if request.attempt == 0:
            request.context["order_id"] = "B"
            return {"order_id": "B", "amount": 99.0}
        return {"order_id": "A", "amount": 5.0}

    result = order_workflow(OrderEngine(), max_retries=1).run(
        agent=agent, task="t", context={"order_id": "A"}
    )
    assert result.status == "completed"
    assert seen == [{"order_id": "A"}, {"order_id": "A"}]
    assert result.outputs["answer"] == OrderAnswer(order_id="A", amount=5.0)


def test_a_later_step_keeps_the_original_identity() -> None:
    engine = OrderEngine()
    wf = Workflow("orders", engine=engine)
    wf.step("draft", output=OrderAnswer)
    wf.step("answer", output=OrderAnswer, output_rubric="orders")
    seen: dict[str, dict[str, Any]] = {}

    def agent(request: AgentRequest) -> dict[str, Any]:
        seen[request.step] = copy.deepcopy(request.context)
        if request.step == "draft":
            request.context["order_id"] = "B"
            return {"order_id": "A", "amount": 1.0}
        return {"order_id": "A", "amount": 1.0}

    result = wf.run(agent=agent, task="t", context={"order_id": "A"})
    assert result.status == "completed"
    assert seen["answer"] == {"order_id": "A"}
    assert engine.judged == [{"order_id": "A"}]


def test_trace_keeps_the_original_binding_and_records_the_proposal() -> None:
    def agent(request: AgentRequest) -> dict[str, Any]:
        request.context["order_id"] = "B"
        return {"order_id": "B", "amount": 99.0}

    result = order_workflow(OrderEngine()).run(agent=agent, task="t", context={"order_id": "A"})
    _, answer = result.trace.records
    assert answer["input_hash"] == input_hash({"task": "t", "context": {"order_id": "A"}})
    assert answer["attempts"][0]["output"] == {"order_id": "B", "amount": 99.0}
