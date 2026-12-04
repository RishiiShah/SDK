"""Phase 5: verdict warnings reach the SDK and the trace, and never change the outcome."""

from typing import Any

from pydantic import BaseModel

from gatework import Workflow
from gatework.engines.grpc import GrpcEngine
from gatework.engines.memory import InMemoryEngine, Requirement
from gatework.evidence import MissingItem, OutputVerdict, Verdict
from tests import fake_engine_server

WARN = MissingItem("redis.customers", "no record for id=c-1")


class Answer(BaseModel):
    tier: str


class WarningEngine:
    """Sufficient with a warning; outputs pass with the same warning."""

    def check_sufficiency(self, rubric_ref: str, context: dict[str, Any]) -> Verdict:
        return Verdict("sufficient", "acct", "v1", blocking=True, warnings=(WARN,))

    def evaluate_output(
        self,
        rubric_ref: str,
        context: dict[str, Any],
        output: dict[str, Any],
        *,
        verification: str = "legacy",
    ) -> OutputVerdict:
        return OutputVerdict("pass", "acct", "v1", blocking=True, warnings=(WARN,))

    def get(self, source: str, **key: Any) -> dict[str, Any] | None:
        return None

    def exists(self, source: str, **key: Any) -> bool:
        return False


def test_verdicts_default_to_no_warnings() -> None:
    assert Verdict("sufficient", "r", "v").warnings == ()
    assert OutputVerdict("pass", "r", "v").warnings == ()


def test_warnings_are_traced_and_do_not_change_the_outcome() -> None:
    wf = Workflow("acct", engine=WarningEngine())
    wf.step("lookup", sufficiency="acct")
    wf.step("answer", output=Answer, output_rubric="acct")
    result = wf.run(agent=lambda request: {"tier": "pro"}, task="t", context={"customer": "c-1"})
    assert result.status == "completed"
    lookup, answer = result.trace.records
    assert lookup["warnings"] == [str(WARN)]
    assert answer["attempts"][0]["output_check"]["warnings"] == [str(WARN)]


def test_warnings_cross_the_grpc_contract() -> None:
    engine = InMemoryEngine()
    engine.add_source("postgres.orders", [{"id": "1"}])
    engine.add_rubric("r@v1", requires=[Requirement("postgres.orders", {"id": "1"})])
    with fake_engine_server.serve(engine) as (target, servicer):
        servicer.override_warnings = [WARN]
        client = GrpcEngine(target)
        assert client.check_sufficiency("r@v1", {}).warnings == (WARN,)
        client.close()
