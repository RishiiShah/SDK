"""Acceptance for the protected path: F04 trusted writer, F02 lifecycle, F05 audit, F06 fields."""

import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest

from gatework import AgentRequest, Release, Workflow
from gatework.engines.memory import InMemoryEngine, OutputRule, Requirement
from gatework.evidence import (
    EngineUnavailableError,
    UnknownRubricError,
    value_digest,
)

sys.path.insert(0, str(Path(__file__).parent.parent / "examples"))

import protected_refund as pr  # noqa: E402

CTX = {"order_id": "A"}


def refunds(db: sqlite3.Connection) -> list[tuple[Any, ...]]:
    return db.execute("SELECT operation_id, order_id, amount FROM refunds").fetchall()


def propose(amount: float, order_id: str = "A") -> Any:
    return lambda request: {"order_id": order_id, "amount": amount}


# --- F04 -----------------------------------------------------------------------------------


def test_f04_a01_rejected_proposal_invokes_the_writer_zero_times() -> None:
    db = pr.open_store({"A": 10.0})
    writer = pr.RefundWriter(db)
    result = pr.run(pr.build(pr.engine_for(db), writer, max_retries=1), propose(99), "A")
    assert result.status == "escalated"
    assert writer.calls == [] and refunds(db) == []


def test_f04_a01_r04_agent_cannot_write_during_the_proposal_phase() -> None:
    # R04: the effect happened inside the agent. Here the agent only proposes; the single write
    # path is the commit callback, which a rejected proposal never reaches.
    db = pr.open_store({"A": 10.0})
    writer = pr.RefundWriter(db)

    def agent(request: AgentRequest) -> dict[str, Any]:
        assert not hasattr(request, "commit")
        return {"order_id": "A", "amount": 99}

    pr.run(pr.build(pr.engine_for(db), writer), agent, "A")
    assert refunds(db) == []


def test_f04_a02_writer_gets_only_the_verified_entity_amount_scope_and_policy() -> None:
    db = pr.open_store({"A": 10.0, "B": 100.0})
    writer = pr.RefundWriter(db)
    result = pr.run(pr.build(pr.engine_for(db), writer), propose(7), "A", run_id="r1")
    assert result.status == "completed"
    (release,) = writer.calls
    assert release.value == pr.RefundProposal(order_id="A", amount=7)
    assert dict(release.scope) == CTX
    assert release.rubric_ref == pr.RUBRIC
    assert release.operation_id == "r1:refund"
    assert refunds(db) == [("r1:refund", "A", 7.0)]


def test_f04_a02_agent_cannot_redirect_the_write_to_another_order() -> None:
    db = pr.open_store({"A": 10.0, "B": 100.0})
    writer = pr.RefundWriter(db)

    def agent(request: AgentRequest) -> dict[str, Any]:
        request.context["order_id"] = "B"  # F01: does not reach checks or the release scope
        return {"order_id": "B", "amount": 50}

    result = pr.run(pr.build(pr.engine_for(db), writer), agent, "A")
    assert result.status == "escalated"
    assert writer.calls == [] and refunds(db) == []


def test_f04_a03_source_change_between_verification_and_commit_writes_nothing() -> None:
    db = pr.open_store({"A": 10.0})

    def limit_drops() -> None:  # the controlled race: after verification, inside the commit
        db.execute("UPDATE orders SET refund_limit = 5 WHERE id = 'A'")

    writer = pr.RefundWriter(db, before_write=limit_drops)
    result = pr.run(pr.build(pr.engine_for(db), writer), propose(7), "A")
    assert result.status == "escalated"
    assert result.reason is not None and "no longer within its limit" in result.reason
    assert refunds(db) == []
    assert result.released == {}
    # The rollback also undid the hook's change: nothing in the transaction survived.
    assert db.execute("SELECT refund_limit FROM orders").fetchone() == (10.0,)


def test_f04_a04_repeated_run_does_not_duplicate_the_refund() -> None:
    db = pr.open_store({"A": 10.0})
    writer = pr.RefundWriter(db)
    wf = pr.build(pr.engine_for(db), writer)
    first = pr.run(wf, propose(7), "A", run_id="r1")
    again = pr.run(wf, propose(7), "A", run_id="r1")
    assert first.status == again.status == "completed"
    receipts = [r.trace.records[0]["attempts"][-1]["execution"]["receipt"] for r in (first, again)]
    assert [r["replayed"] for r in receipts] == [False, True]
    assert refunds(db) == [("r1:refund", "A", 7.0)]


def test_f04_a04_ambiguous_timeout_escalates_and_a_retry_cannot_pay_twice() -> None:
    db = pr.open_store({"A": 10.0})

    class TimesOutAfterWriting(pr.RefundWriter):
        def commit(self, release: Release) -> dict[str, Any]:
            super().commit(release)
            raise TimeoutError("no reply from the store")

    flaky = TimesOutAfterWriting(db)
    first = pr.run(pr.build(pr.engine_for(db), flaky, max_retries=2), propose(7), "A", run_id="r1")
    assert first.status == "escalated"
    assert len(flaky.calls) == 1  # never retried by the SDK
    assert first.trace.records[0]["attempts"][-1]["execution"]["status"] == "failed"

    retry = pr.run(pr.build(pr.engine_for(db), pr.RefundWriter(db)), propose(7), "A", run_id="r1")
    assert retry.status == "completed"
    assert refunds(db) == [("r1:refund", "A", 7.0)]


def test_f04_a04_operation_id_reused_for_other_arguments_is_refused() -> None:
    db = pr.open_store({"A": 10.0})
    wf = pr.build(pr.engine_for(db), pr.RefundWriter(db))
    pr.run(wf, propose(7), "A", run_id="r1")
    second = pr.run(wf, propose(3), "A", run_id="r1")
    assert second.status == "escalated"
    assert refunds(db) == [("r1:refund", "A", 7.0)]


def test_f04_a05_read_only_tools_stay_usable_during_the_proposal() -> None:
    db = pr.open_store({"A": 10.0})
    writer = pr.RefundWriter(db)

    def agent(request: AgentRequest) -> dict[str, Any]:
        decision = request.check_tool_call("lookup_order", {"id": "A"})
        assert decision.action == "allow"
        (limit,) = db.execute("SELECT refund_limit FROM orders WHERE id = 'A'").fetchone()
        return {"order_id": "A", "amount": limit - 3}

    result = pr.run(pr.build(pr.engine_for(db), writer), agent, "A")
    assert result.status == "completed"
    assert result.trace.records[0]["tool_calls"][0]["tool"] == "lookup_order"
    assert refunds(db) != []


def test_f04_a06_trace_separates_validation_from_execution() -> None:
    db = pr.open_store({"A": 10.0})
    ok = pr.run(pr.build(pr.engine_for(db), pr.RefundWriter(db)), propose(7), "A")
    attempt = ok.trace.records[0]["attempts"][-1]
    assert attempt["output_check"]["decision"] == "pass"
    assert attempt["execution"]["status"] == "committed"

    def drop() -> None:
        db.execute("UPDATE orders SET refund_limit = 1 WHERE id = 'A'")

    failed = pr.run(
        pr.build(pr.engine_for(db), pr.RefundWriter(db, before_write=drop)), propose(7), "A"
    )
    attempt = failed.trace.records[0]["attempts"][-1]
    assert attempt["output_check"]["decision"] == "pass"  # validation passed...
    assert attempt["execution"]["status"] == "failed"  # ...execution did not
    assert "PreconditionFailed" in attempt["execution"]["error"]


# --- F02 -----------------------------------------------------------------------------------


class Answer(pr.RefundProposal):
    pass


def orders_engine(*, certified: bool = True) -> InMemoryEngine:
    engine = InMemoryEngine()
    engine.add_source("db.orders", [{"id": "A", "limit": 10}])
    engine.add_rubric(
        "orders@v1",
        requires=[Requirement("db.orders", {"id": "{order_id}"})],
        certified=certified,
        outputs=[OutputRule("output.amount <= evidence['db.orders'].limit", "block", "over")],
    )
    return engine


def test_f02_a07_advisory_completion_releases_nothing() -> None:
    wf = Workflow("w", engine=orders_engine(certified=False))
    wf.step("s", output=Answer, sufficiency="orders@v1", output_rubric="orders@v1")
    result = wf.run(propose(99), "t", context=CTX)
    assert result.status == "completed"  # advisory: reported, not enforced...
    assert result.released == {}  # ...and never a release a writer could act on
    with pytest.raises(ValueError, match="protected=True"):
        Workflow("w", engine=orders_engine()).step("s", output=Answer, commit=lambda r: None)


def test_f02_a07_uncertified_policy_cannot_release_a_protected_step() -> None:
    commits: list[Release] = []
    wf = Workflow("w", engine=orders_engine(certified=False))
    wf.step(
        "s",
        output=Answer,
        sufficiency="orders@v1",
        output_rubric="orders@v1",
        protected=True,
        commit=commits.append,
    )
    result = wf.run(propose(5), "t", context=CTX)
    assert result.status == "escalated" and commits == []


def test_f02_a08_revocation_during_the_run_withholds_release_and_is_traced() -> None:
    engine = orders_engine()
    commits: list[Release] = []

    def agent(request: AgentRequest) -> dict[str, Any]:
        # The policy is revoked while the agent works (re-registered as not certified).
        engine.add_rubric(
            "orders@v1",
            requires=[Requirement("db.orders", {"id": "{order_id}"})],
            certified=False,
            outputs=[OutputRule("output.amount <= evidence['db.orders'].limit", "block", "over")],
        )
        return {"order_id": "A", "amount": 5}

    wf = Workflow("w", engine=engine)
    wf.step(
        "s",
        output=Answer,
        sufficiency="orders@v1",
        output_rubric="orders@v1",
        protected=True,
        commit=commits.append,
    )
    result = wf.run(agent, "t", context=CTX)
    assert result.status == "escalated" and commits == []
    record = result.trace.records[0]
    assert record["blocking"] is True  # precheck ran under the certified policy
    check = record["attempts"][0]["output_check"]
    assert check["blocking"] is False and check["rubric"] == "orders@v1"


def protected(engine: Any, output_rubric: str = "orders@v1", commit: Any = None) -> Workflow:
    wf = Workflow("w", engine=engine)
    wf.step(
        "s",
        output=Answer,
        sufficiency="orders@v1",
        output_rubric=output_rubric,
        protected=True,
        commit=commit,
    )
    return wf


def test_f02_a05_unknown_post_check_rubric_is_a_configuration_error_not_a_verdict() -> None:
    commits: list[Release] = []
    with pytest.raises(UnknownRubricError):
        protected(orders_engine(), "missing@v1", commits.append).run(propose(5), "t", context=CTX)
    assert commits == []


def test_f02_a05_engine_outage_at_post_check_escalates_as_unavailable() -> None:
    class DownAtPostCheck(InMemoryEngine):
        def evaluate_output(self, *args: Any, **kwargs: Any) -> Any:
            raise EngineUnavailableError("connection refused")

    engine = DownAtPostCheck()
    engine.add_source("db.orders", [{"id": "A", "limit": 10}])
    engine.add_rubric(
        "orders@v1",
        requires=[Requirement("db.orders", {"id": "{order_id}"})],
        outputs=[OutputRule("output.amount <= evidence['db.orders'].limit", "block", "over")],
    )
    commits: list[Release] = []
    result = protected(engine, commit=commits.append).run(propose(5), "t", context=CTX)
    assert result.status == "escalated" and commits == []
    assert result.reason is not None and result.reason.startswith("engine unavailable")


# --- F05 -----------------------------------------------------------------------------------


def test_f05_a01_r05_trace_keeps_precheck_and_post_check_evidence_apart() -> None:
    engine = orders_engine()

    def agent(request: AgentRequest) -> dict[str, Any]:
        engine.add_source("db.orders", [{"id": "A", "limit": 20}])
        return {"order_id": "A", "amount": 15}

    result = protected(engine).run(agent, "t", context=CTX)
    assert result.status == "completed"  # valid under the latest limit 20
    record = result.trace.records[0]
    assert record["evidence"][0]["value"]["limit"] == 10
    post = record["attempts"][0]["output_check"]["evidence"][0]
    assert post["value"]["limit"] == 20
    assert post["read_mode"] == "authoritative"
    assert post["digest"] == value_digest({"id": "A", "limit": 20})

    # F05-A02: later source changes cannot rewrite what the trace recorded.
    engine.add_source("db.orders", [{"id": "A", "limit": 1}])
    assert post["value"]["limit"] == 20
    assert post["digest"] == value_digest(post["value"])


def test_f05_a05_engine_without_post_check_digests_fails_closed() -> None:
    from dataclasses import replace

    class NoDigests(InMemoryEngine):
        def evaluate_output(self, *args: Any, **kwargs: Any) -> Any:
            verdict = super().evaluate_output(*args, **kwargs)
            return replace(
                verdict, evidence=tuple(replace(e, reference="") for e in verdict.evidence)
            )

    engine = NoDigests()
    engine.add_source("db.orders", [{"id": "A", "limit": 10}])
    engine.add_rubric(
        "orders@v1",
        requires=[Requirement("db.orders", {"id": "{order_id}"})],
        outputs=[OutputRule("output.amount <= evidence['db.orders'].limit", "block", "over")],
    )
    commits: list[Release] = []
    result = protected(engine, commit=commits.append).run(propose(5), "t", context=CTX)
    assert result.status == "escalated" and commits == []
    assert result.reason is not None and "has no digest" in result.reason


def test_f05_legacy_trace_shape_is_unchanged() -> None:
    wf = Workflow("w", engine=orders_engine())
    wf.step("s", output=Answer, sufficiency="orders@v1", output_rubric="orders@v1")
    record = wf.run(propose(5), "t", context=CTX).trace.records[0]
    assert "read_mode" not in record["evidence"][0] and "digest" not in record["evidence"][0]
    assert "evidence" not in record["attempts"][0]["output_check"]


# --- F06 -----------------------------------------------------------------------------------


def test_f06_a01_declared_fields_keep_the_note_out_of_agent_and_trace() -> None:
    engine = InMemoryEngine()
    engine.add_source("db.orders", [{"id": "A", "limit": 10, "internal_note": "do not share"}])
    requirement = Requirement("db.orders", {"id": "{order_id}"}, fields=("limit",))
    engine.add_rubric(
        "orders@v1",
        requires=[requirement],
        outputs=[OutputRule("output.amount <= evidence['db.orders'].limit", "block", "over")],
    )
    seen: list[Any] = []

    def agent(request: AgentRequest) -> dict[str, Any]:
        seen.append(request.verdict)
        return {"order_id": "A", "amount": 5}

    result = protected(engine).run(agent, "t", context=CTX)
    assert result.status == "completed"
    assert seen[0].evidence[0].value == {"id": "A", "limit": 10}
    assert "do not share" not in str(result.trace.records)


# --- V00 defects -----------------------------------------------------------------------------


def test_v00_d1_authoritative_not_found_over_grpc_is_an_answer_not_a_crash() -> None:
    from gatework.engines.grpc import GrpcEngine
    from gatework.evidence import ReadMode
    from tests import fake_engine_server

    engine = orders_engine()
    with fake_engine_server.serve(engine) as (target, _):
        client = GrpcEngine(target)
        assert client.read("db.orders", {"id": "Z"}, mode=ReadMode.AUTHORITATIVE) is None

        from gatework import Block, rule

        @rule
        def order_exists(out: Answer, ev: Any = None) -> Block | None:
            if not ev.exists("db.orders", id="Z"):
                return Block("no such order")
            return None

        wf = Workflow("w", engine=client)
        wf.step(
            "s",
            output=Answer,
            sufficiency="orders@v1",
            output_rubric="orders@v1",
            rules=[order_exists],
            protected=True,
        )
        result = wf.run(propose(5), "t", context=CTX)
        assert result.status == "escalated"
        assert result.trace.records[0]["attempts"][0]["reason"].endswith("no such order")
        client.close()


def test_v00_d1_old_engine_not_found_stays_unconfirmed_and_fails_closed() -> None:
    from gatework._proto.gatework.v1 import engine_pb2 as pb
    from gatework.engines.grpc import GrpcEngine
    from gatework.evidence import ReadMode, UnsupportedCapabilityError
    from tests import fake_engine_server

    with fake_engine_server.serve(orders_engine()) as (target, servicer):
        servicer.ack_read_mode = pb.READ_MODE_UNSPECIFIED
        client = GrpcEngine(target)
        with pytest.raises(UnsupportedCapabilityError):
            client.read("db.orders", {"id": "Z"}, mode=ReadMode.AUTHORITATIVE)
        client.close()


def test_v00_d2_commit_callback_cannot_rewrite_the_scope_of_later_steps() -> None:
    engine = orders_engine()
    seen: list[Any] = []

    def commit(release: Release) -> None:
        release.scope["meta"]["order"] = "B"

    def agent(request: AgentRequest) -> dict[str, Any]:
        seen.append(request.context["meta"]["order"])
        return {"order_id": "A", "amount": 5}

    wf = Workflow("w", engine=engine)
    wf.step(
        "s",
        output=Answer,
        sufficiency="orders@v1",
        output_rubric="orders@v1",
        protected=True,
        commit=commit,
    )
    wf.step("t", output=Answer)
    result = wf.run(agent, "t", context={"order_id": "A", "meta": {"order": "A"}})
    assert result.status == "completed"
    assert seen == ["A", "A"]
    assert result.trace.records[0]["input_hash"] == result.trace.records[1]["input_hash"]


def test_v00_d3_generated_run_ids_are_full_uuids() -> None:
    wf = Workflow("w")
    wf.step("s")
    run_id = wf.run(lambda r: None, "t").run_id
    assert run_id.startswith("r_") and len(run_id) == 2 + 32


def test_v00_d4_policy_swapped_between_pre_and_post_check_escalates() -> None:
    from dataclasses import replace

    class Recertified(InMemoryEngine):
        def evaluate_output(self, *args: Any, **kwargs: Any) -> Any:
            return replace(super().evaluate_output(*args, **kwargs), rubric_version="other")

    engine = Recertified()
    engine.add_source("db.orders", [{"id": "A", "limit": 10}])
    engine.add_rubric(
        "orders@v1",
        requires=[Requirement("db.orders", {"id": "{order_id}"})],
        outputs=[OutputRule("output.amount <= evidence['db.orders'].limit", "block", "over")],
    )
    commits: list[Release] = []
    result = protected(engine, commit=commits.append).run(propose(5), "t", context=CTX)
    assert result.status == "escalated" and commits == []
    assert result.reason is not None and "policy changed during the run" in result.reason


def test_f03_a07_digest_and_fresh_timestamp_without_authoritative_ack_cannot_release() -> None:
    from dataclasses import replace

    from gatework.evidence import ReadMode

    class CachedButFresh(InMemoryEngine):
        def evaluate_output(self, *args: Any, **kwargs: Any) -> Any:
            verdict = super().evaluate_output(*args, **kwargs)
            evidence = tuple(
                replace(e, read_mode=ReadMode.CACHED, freshness_secs=0) for e in verdict.evidence
            )
            return replace(verdict, evidence=evidence)

    engine = CachedButFresh()
    engine.add_source("db.orders", [{"id": "A", "limit": 10}])
    engine.add_rubric(
        "orders@v1",
        requires=[Requirement("db.orders", {"id": "{order_id}"})],
        outputs=[OutputRule("output.amount <= evidence['db.orders'].limit", "block", "over")],
    )
    commits: list[Release] = []
    result = protected(engine, commit=commits.append).run(propose(5), "t", context=CTX)
    assert result.status == "escalated" and commits == []
    assert result.reason is not None and "not read authoritatively" in result.reason
