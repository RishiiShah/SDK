"""LangGraph adapter. Duck-typed on ``.invoke(state)``, so importing this module does not import
LangGraph (install ``gatework[langgraph]`` to use real graphs)."""

from __future__ import annotations

from typing import Any, Protocol

from gatework.strict import Reply
from gatework.workflow import Agent, AgentRequest, Workflow


class _Runnable(Protocol):
    def invoke(self, state: Any, /) -> Any: ...


def agent_from_runnable(
    runnable: _Runnable,
    *,
    task_key: str = "task",
    context_key: str = "context",
    sheet_key: str = "sheet",
    attempt_key: str = "attempt",
    reasons_key: str = "reasons",
    tools_key: str = "tools",
    output_key: str = "reply",
) -> Agent:
    """Use a compiled LangGraph graph (anything with ``.invoke``) as a workflow agent.

    Each attempt invokes the graph with ``{task, context, sheet, attempt, reasons, tools}``; the
    reply is ``result[output_key]`` (text or a :class:`~gatework.strict.Reply`). ``reasons`` says
    why the engine sent the previous attempt back. Graph nodes call tools through ``tools`` (a
    :class:`~gatework.actions.ToolBox`) so lookups are recorded and actions are held.

    LangGraph silently drops state keys that are not declared on the graph's ``TypedDict``
    schema, so declare the ones the graph reads::

        class AgentState(TypedDict, total=False):
            sheet: Any
            reasons: Any
            tools: Any
    """

    def agent(request: AgentRequest) -> str | Reply:
        result = runnable.invoke(
            {
                task_key: request.task,
                context_key: request.context,
                sheet_key: request.sheet,
                attempt_key: request.attempt,
                reasons_key: request.reasons,
                tools_key: request.tools,
            }
        )
        if output_key not in result:
            raise KeyError(
                f"graph result has no {output_key!r} key (found: {', '.join(sorted(result))}); "
                "set output_key to the state field holding the reply"
            )
        reply: str | Reply = result[output_key]
        return reply

    return agent


class GateNode:
    """A LangGraph node that runs one checked case through a :class:`~gatework.Workflow`.

    Reads ``task`` (and optional ``context``) from graph state and writes a summary under
    ``result_key``: ``{case_id, outcome, would_outcome, reason, reply, record}``. Branch on
    ``outcome`` ("send", "block" or "person") with a conditional edge to route cases to a person.
    """

    def __init__(
        self,
        workflow: Workflow,
        agent: Agent,
        *,
        task_key: str = "task",
        context_key: str = "context",
        result_key: str = "gate",
    ) -> None:
        self._workflow = workflow
        self._agent = agent
        self._task_key = task_key
        self._context_key = context_key
        self._result_key = result_key

    def __call__(self, state: Any) -> dict[str, Any]:
        # `state` is the graph's own state type (a TypedDict, dict or model); we only read keys.
        if self._task_key not in state:
            raise KeyError(f"graph state has no {self._task_key!r} key to use as the task")
        result = self._workflow.run(
            agent=self._agent,
            task=state[self._task_key],
            context=dict(state.get(self._context_key) or {}),
        )
        return {
            self._result_key: {
                "case_id": result.case_id,
                "outcome": result.outcome.value,
                "would_outcome": result.would_outcome.value,
                "reason": result.reason,
                "reply": result.reply,
                "record": result.record,
            }
        }
