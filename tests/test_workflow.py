"""One case per request: the SDK acts on the engine's decision and never re-decides."""

from typing import Any

import pytest

from gatework import AgentRequest, Reply, Workflow, action, claim, lookup
from gatework.case import CaseResult, Fact, FactSheet, ItemKind, ItemResult, ItemStatus, Outcome
from gatework.engines.grpc import GrpcEngine
from gatework.engines.memory import InMemoryEngine
from gatework.evidence import EngineError, EngineUnavailableError, MissingItem
from gatework.queue import EscalationQueue
from gatework.trace import Trace
from tests import fake_engine_server

BOOK = "refund"
SHEET = FactSheet(
    "case-1",
    (Fact("F1", "order.total", "amount paid", "money", "USD", "5299"),),
    sufficient=True,
    rule_book_id=BOOK,
    seal="ab" * 32,
    rendered="F1 order.total = 52.99 USD",
)
SHORT = FactSheet(
    "case-1", missing=(MissingItem("policy.window_days", "no record"),), rule_book_id=BOOK
)


def result(outcome: Outcome, would: Outcome | None = None, **kw: Any) -> CaseResult:
    return CaseResult("case-1", outcome, would or outcome, **kw)


class Shop:
    """Tools that count how often they really ran."""

    def __init__(self) -> None:
        self.refunds: list[tuple[str, int]] = []
        self.reads = 0

    def get_order(self, order_id: str) -> dict[str, Any]:
        self.reads += 1
        return {"order_id": order_id, "total_cents": 5299}

    def issue_refund(self, order_id: str, amount_cents: int) -> dict[str, Any]:
        self.refunds.append((order_id, amount_cents))
        return {"refund_id": "rf-1"}


class Agent:
    def __init__(self, replies: list[Any] | None = None) -> None:
        self.requests: list[AgentRequest] = []
        self.replies = replies
        self.seen: list[Any] = []

    def __call__(self, request: AgentRequest) -> Any:
        self.requests.append(request)
        order = request.tools.call("get_order", order_id="8812")
        self.seen.append(request.tools.call("issue_refund", "8812", amount_cents=5299))
        if self.replies:
            return self.replies.pop(0)
        return f"Refunded ${order['total_cents'] / 100:.2f}."


def make(
    engine: Any, shop: Shop, tmp_path: Any = None, **kw: Any
) -> tuple[Workflow, EscalationQueue | None]:
    queue = EscalationQueue(tmp_path / "q.jsonl") if tmp_path is not None else None
    wf = Workflow(
        "refund-bot",
        engine=engine,
        rule_book=BOOK,
        tools=[lookup(shop.get_order), action(shop.issue_refund)],
        escalation_queue=queue,
        **kw,
    )
    return wf, queue


def scripted(sheet: FactSheet, *results: CaseResult | Exception) -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.queue_fact_sheet(BOOK, sheet)
    for r in results:
        engine.queue_case_result(BOOK, r)
    return engine


def checks(engine: InMemoryEngine) -> list[dict[str, Any]]:
    return [args for name, args in engine.case_calls if name == "check_case"]


def test_send_runs_held_actions_once_and_returns_the_reply() -> None:
    shop, agent = Shop(), Agent()
    engine = scripted(SHEET, result(Outcome.SEND))
    wf, _ = make(engine, shop)
    out = wf.run(agent, "refund", context={"order_id": "8812"}, case_id="c1")

    assert out.outcome is Outcome.SEND
    assert out.reply == "Refunded $52.99."
    assert shop.refunds == [("8812", 5299)]
    [release] = out.released
    assert release.operation_id == "c1:A1"
    assert release.receipt == {"refund_id": "rf-1"}
    # While the agent ran, the action was held, not run.
    assert agent.seen[0]["status"] == "held" and agent.seen[0]["tool"] == "issue_refund"
    [sent] = checks(engine)
    assert [(a.id, a.tool, a.args) for a in sent["actions"]] == [
        ("A1", "issue_refund", {"order_id": "8812", "amount_cents": 5299})
    ]
    assert [(lk.tool, lk.args, lk.result) for lk in sent["lookups"]] == [
        ("get_order", {"order_id": "8812"}, {"order_id": "8812", "total_cents": 5299})
    ]
    assert out.record["actions_run"][0]["status"] == "ran"


def test_retry_reruns_the_agent_with_the_reasons_then_sends() -> None:
    wrong = ItemResult(ItemKind.FACT, ItemStatus.WRONG_VALUE, fact_id="F1", reason="says $50")
    shop, agent = Shop(), Agent(["Refunded $50.00.", "Refunded $52.99."])
    engine = scripted(SHEET, result(Outcome.RETRY, items=(wrong,)), result(Outcome.SEND))
    wf, _ = make(engine, shop)
    out = wf.run(agent, "refund")

    assert out.outcome is Outcome.SEND and out.reply == "Refunded $52.99."
    assert [r.attempt for r in agent.requests] == [1, 2]
    assert agent.requests[0].reasons == () and agent.requests[1].reasons == ("says $50",)
    assert [c["attempt"] for c in checks(engine)] == [1, 2]
    # Only the final attempt's held action ran, once.
    assert shop.refunds == [("8812", 5299)]
    assert len(out.record["attempts"]) == 2


def test_block_never_runs_actions_and_never_retries(tmp_path: Any) -> None:
    broken = ItemResult(ItemKind.ACTION, ItemStatus.BREAKS_RULE, rule_id="no-eu", reason="EU")
    shop, agent = Shop(), Agent()
    engine = scripted(SHEET, result(Outcome.BLOCK, items=(broken,), reason="breaks a rule"))
    wf, queue = make(engine, shop, tmp_path)
    out = wf.run(agent, "refund")

    assert out.outcome is Outcome.BLOCK and out.reply is None
    assert shop.refunds == [] and len(agent.requests) == 1
    assert queue is not None
    [item] = queue.items()
    assert (item.outcome, item.reason) == ("block", "breaks a rule")
    assert item.items[0]["rule_id"] == "no-eu"


def test_insufficient_sheet_goes_to_a_person_and_the_agent_never_runs(tmp_path: Any) -> None:
    shop, agent = Shop(), Agent()
    engine = scripted(SHORT, result(Outcome.PERSON, reason="key facts missing"))
    wf, queue = make(engine, shop, tmp_path)
    out = wf.run(agent, "refund")

    assert out.outcome is Outcome.PERSON
    assert agent.requests == [] and shop.reads == 0 and shop.refunds == []
    assert out.record["precheck"]["reply"] == ""
    assert queue is not None and queue.items()[0].outcome == "person"


def test_watch_mode_lets_an_insufficient_case_run_and_records_would_person() -> None:
    shop, agent = Shop(), Agent()
    engine = scripted(
        SHORT, result(Outcome.SEND, Outcome.PERSON), result(Outcome.SEND, Outcome.SEND)
    )
    wf, _ = make(engine, shop)
    out = wf.run(agent, "refund")

    assert out.outcome is Outcome.SEND and out.would_outcome is Outcome.PERSON
    assert len(agent.requests) == 1 and shop.refunds == [("8812", 5299)]
    assert out.record["would_outcome"] == "person"


def test_watch_mode_flags_go_to_the_queue_and_can_be_overruled(tmp_path: Any) -> None:
    wrong = ItemResult(ItemKind.FACT, ItemStatus.WRONG_VALUE, fact_id="F1", reason="says $50")
    engine = scripted(SHEET, result(Outcome.SEND, Outcome.RETRY, items=(wrong,), reason="wrong"))
    wf, queue = make(engine, Shop(), tmp_path)
    out = wf.run(Agent(), "refund", case_id="c1")

    assert out.outcome is Outcome.SEND
    assert queue is not None
    [item] = queue.items()
    assert (item.case, item.outcome, item.would_outcome) == ("c1", "watch", "retry")
    assert item.reason == "wrong" and item.items[0]["fact_id"] == "F1"
    queue.resolve("c1", "overrule", by="ana")
    counts = queue.counts()
    assert (counts.flags, counts.watch, counts.false_alarms, counts.watch_false_alarms) == (
        1,
        1,
        1,
        1,
    )


def test_watch_mode_flag_from_the_precheck_keeps_its_reason(tmp_path: Any) -> None:
    engine = scripted(
        SHORT,
        result(Outcome.SEND, Outcome.PERSON, reason="key facts missing"),
        result(Outcome.SEND, Outcome.SEND),
    )
    wf, queue = make(engine, Shop(), tmp_path)
    wf.run(Agent(), "refund")
    assert queue is not None
    [item] = queue.items()
    assert (item.outcome, item.would_outcome, item.reason) == (
        "watch",
        "person",
        "key facts missing",
    )


def test_a_clean_send_is_not_queued(tmp_path: Any) -> None:
    wf, queue = make(scripted(SHEET, result(Outcome.SEND)), Shop(), tmp_path)
    wf.run(Agent(), "refund")
    assert queue is not None and queue.items() == []


def test_watch_mode_records_the_would_outcome() -> None:
    engine = scripted(SHEET, result(Outcome.SEND, Outcome.RETRY))
    out = make(engine, Shop())[0].run(Agent(), "refund")
    assert (out.outcome, out.would_outcome) == (Outcome.SEND, Outcome.RETRY)
    assert out.record["would_outcome"] == "retry"


@pytest.mark.parametrize(
    "error", [EngineUnavailableError("down"), EngineError("boom"), RuntimeError("bug")]
)
def test_engine_down_mid_case_runs_no_actions_and_goes_to_a_person(
    error: Exception, tmp_path: Any
) -> None:
    shop = Shop()
    engine = scripted(SHEET, error)
    wf, queue = make(engine, shop, tmp_path)
    out = wf.run(Agent(), "refund")

    assert out.outcome is Outcome.PERSON and shop.refunds == []
    assert "engine error" in out.reason
    assert "error" in out.record["attempts"][0]
    assert queue is not None and len(queue.items()) == 1


def test_engine_down_before_the_sheet_goes_to_a_person() -> None:
    engine = InMemoryEngine()
    engine.queue_fact_sheet(BOOK, EngineUnavailableError("down"))
    agent = Agent()
    out = make(engine, Shop())[0].run(agent, "refund")
    assert out.outcome is Outcome.PERSON and agent.requests == []
    assert out.record["sheet"] is None and "down" in out.record["sheet_error"]


def test_grpc_engine_down_mid_case_runs_no_actions() -> None:
    shop = Shop()
    with fake_engine_server.serve(scripted(SHEET, result(Outcome.SEND))) as (target, servicer):
        servicer.unavailable = True
        client = GrpcEngine(target)
        out = make(client, shop)[0].run(Agent(), "refund")
        client.close()
    assert out.outcome is Outcome.PERSON and shop.refunds == []
    assert "EngineUnavailableError" in out.record["attempts"][0]["error"]


def test_grpc_send_runs_the_action_once() -> None:
    shop = Shop()
    with fake_engine_server.serve(scripted(SHEET, result(Outcome.SEND))) as (target, servicer):
        client = GrpcEngine(target)
        out = make(client, shop, tenant="acme")[0].run(Agent(), "refund")
        client.close()
        sent = servicer.last_case_request
    assert out.outcome is Outcome.SEND and shop.refunds == [("8812", 5299)]
    assert sent.fact_sheet.seal == SHEET.seal and sent.actions[0].tool == "issue_refund"
    assert servicer.seen_tenants == ["acme", "acme"]


def test_strict_claims_reach_the_engine() -> None:
    engine = scripted(SHEET, result(Outcome.SEND))

    def agent(request: AgentRequest) -> Reply:
        return Reply(
            "You paid $52.99.", (claim(request.sheet, "F1"), claim(request.sheet, "F9", 1))
        )

    out = make(engine, Shop())[0].run(agent, "refund")
    [sent] = checks(engine)
    assert [(c.type, c.fact_id, c.value) for c in sent["claims"]] == [
        ("money", "F1", 5299),
        ("", "F9", 1),
    ]
    assert out.reply == "You paid $52.99."


def test_a_failing_action_is_not_retried_and_later_actions_do_not_run(tmp_path: Any) -> None:
    calls: list[str] = []

    def first() -> None:
        calls.append("first")
        raise RuntimeError("payment API down")

    def second() -> None:
        calls.append("second")

    def agent(request: AgentRequest) -> str:
        request.tools.call("first")
        request.tools.call("second")
        return "done"

    engine = scripted(SHEET, result(Outcome.SEND))
    queue = EscalationQueue(tmp_path / "q.jsonl")
    wf = Workflow(
        "w",
        engine=engine,
        rule_book=BOOK,
        tools=[action(first), action(second)],
        escalation_queue=queue,
    )
    out = wf.run(agent, "t")
    assert calls == ["first"]
    assert out.outcome is Outcome.PERSON and out.reply is None
    assert "payment API down" in out.reason and len(queue.items()) == 1


def test_an_agent_error_goes_to_a_person() -> None:
    def agent(request: AgentRequest) -> str:
        raise ValueError("model timed out")

    engine = scripted(SHEET)
    out = make(engine, Shop())[0].run(agent, "t")
    assert out.outcome is Outcome.PERSON and "model timed out" in out.reason
    assert checks(engine) == []


def test_unexpected_reply_type_goes_to_a_person() -> None:
    out = make(scripted(SHEET), Shop())[0].run(lambda r: 42, "t")  # type: ignore[arg-type,return-value]
    assert out.outcome is Outcome.PERSON and "int" in out.reason


def test_an_engine_that_keeps_asking_for_retries_is_stopped() -> None:
    engine = scripted(SHEET, *[result(Outcome.RETRY)] * 20)
    out = make(engine, Shop())[0].run(Agent(), "t")
    assert out.outcome is Outcome.PERSON and len(checks(engine)) == 10


def test_agent_edits_to_the_context_do_not_reach_the_record() -> None:
    def agent(request: AgentRequest) -> str:
        request.context["order_id"] = "0000"
        return "ok"

    engine = scripted(SHEET, result(Outcome.SEND))
    out = make(engine, Shop())[0].run(agent, "t", context={"order_id": "8812"})
    assert out.record["request"]["context"] == {"order_id": "8812"}


def test_record_holds_the_exact_sheet_timings_and_goes_to_the_trace() -> None:
    trace = Trace()
    engine = scripted(SHEET, result(Outcome.SEND))
    out = make(engine, Shop(), trace=trace)[0].run(Agent(), "t", case_id="c9")
    [record] = trace.records
    assert record["case"] == "c9" and record["outcome"] == "send"
    assert FactSheet.from_record(record["sheet"]) == SHEET
    assert CaseResult.from_record(record["attempts"][0]["result"]) == result(Outcome.SEND)
    assert set(record["timings"]) == {
        "sheet_ms",
        "check_ms",
        "agent_ms",
        "actions_ms",
        "total_ms",
        "added_ms",
    }
    assert out.record == record


def test_duplicate_tool_names_and_empty_rule_book_are_rejected() -> None:
    shop = Shop()
    with pytest.raises(ValueError, match="duplicate"):
        Workflow(
            "w",
            engine=InMemoryEngine(),
            rule_book=BOOK,
            tools=[lookup(shop.get_order), action(shop.get_order)],
        )
    with pytest.raises(ValueError, match="rule_book"):
        Workflow("w", engine=InMemoryEngine(), rule_book=" ")
