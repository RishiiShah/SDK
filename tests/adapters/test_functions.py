"""Plain-function adapter: any callable becomes an agent and calls tools through the wrapper."""

from typing import Any

import pytest

from gatework import ToolBox, Workflow, action, lookup
from gatework.adapters.functions import agent_from_function
from gatework.case import CaseResult, FactSheet, Outcome
from gatework.engines.memory import InMemoryEngine

SHEET = FactSheet("c", sufficient=True, rule_book_id="r", rendered="F1 x = 1")


def engine(*outcomes: Outcome) -> InMemoryEngine:
    e = InMemoryEngine()
    e.queue_fact_sheet("r", SHEET)
    for o in outcomes:
        e.queue_case_result("r", CaseResult("c", o, o))
    return e


def test_the_function_gets_only_the_fields_it_names() -> None:
    seen: dict[str, Any] = {}

    def answer(task: str, sheet: FactSheet, attempt: int, reasons: tuple[str, ...]) -> str:
        seen.update(task=task, sheet=sheet, attempt=attempt, reasons=reasons)
        return "hi"

    out = Workflow("w", engine=engine(Outcome.SEND), rule_book="r").run(
        agent_from_function(answer), "t"
    )
    assert out.reply == "hi"
    assert seen == {"task": "t", "sheet": SHEET, "attempt": 1, "reasons": ()}


def test_tools_reach_the_function_and_actions_run_after_send() -> None:
    done: list[int] = []

    def read() -> int:
        return 7

    def write(n: int) -> None:
        done.append(n)

    def answer(tools: ToolBox) -> str:
        tools.call("write", tools["read"]())
        assert done == []  # held while the agent runs
        return "ok"

    wf = Workflow(
        "w", engine=engine(Outcome.SEND), rule_book="r", tools=[lookup(read), action(write)]
    )
    out = wf.run(agent_from_function(answer), "t")
    assert out.outcome is Outcome.SEND and done == [7]


def test_kwargs_gets_everything() -> None:
    keys: list[str] = []

    def answer(**kwargs: Any) -> str:
        keys.extend(sorted(kwargs))
        return "ok"

    Workflow("w", engine=engine(Outcome.SEND), rule_book="r").run(agent_from_function(answer), "t")
    assert keys == sorted(
        ["task", "context", "sheet", "attempt", "reasons", "tools", "case_id", "request"]
    )


def test_unknown_required_parameters_fail_when_wiring() -> None:
    def answer(task: str, prompt: str) -> str:
        return task

    with pytest.raises(TypeError, match="prompt"):
        agent_from_function(answer)


def test_async_functions_are_rejected() -> None:
    async def answer(task: str) -> str:
        return task

    with pytest.raises(TypeError, match="async"):
        agent_from_function(answer)  # type: ignore[arg-type]
