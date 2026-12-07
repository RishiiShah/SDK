"""LangGraph adapter. Duck-typed on ``.invoke(state)`` and on message shapes, so importing this
module does not import LangGraph or LangChain (install ``gatework[langgraph]`` to use real graphs).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from gatework.actions import ToolBox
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
    messages_key: str | None = None,
) -> Agent:
    """Use a compiled LangGraph graph (anything with ``.invoke``) as a workflow agent.

    Each attempt invokes the graph with ``{task, context, sheet, attempt, reasons, tools}``; the
    reply is ``result[output_key]`` (text or a :class:`~gatework.strict.Reply`). ``sheet`` is the
    fact sheet (``sheet.rendered``, ``sheet.facts``); ``reasons`` says why the engine sent the
    previous attempt back. Graph nodes call tools through ``tools`` (a
    :class:`~gatework.actions.ToolBox`) so lookups are recorded and actions are held; a
    tool-calling graph uses :class:`ToolCallNode` in place of LangGraph's ``ToolNode``.

    With ``messages_key`` set, that key also starts with :meth:`~gatework.AgentRequest.messages`
    (fact sheet as the system message, the task, the retry reasons), for chat-model graphs.

    LangGraph silently drops state keys that are not declared on the graph's ``TypedDict``
    schema, so declare the ones the graph reads::

        class AgentState(TypedDict, total=False):
            sheet: Any
            reasons: Any
            tools: Any
    """

    def agent(request: AgentRequest) -> str | Reply:
        state: dict[str, Any] = {
            task_key: request.task,
            context_key: request.context,
            sheet_key: request.sheet,
            attempt_key: request.attempt,
            reasons_key: request.reasons,
            tools_key: request.tools,
        }
        if messages_key is not None:
            state[messages_key] = request.messages()
        result = runnable.invoke(state)
        if output_key not in result:
            raise KeyError(
                f"graph result has no {output_key!r} key (found: {', '.join(sorted(result))}); "
                "set output_key to the state field holding the reply"
            )
        reply: str | Reply = result[output_key]
        return reply

    return agent


def _get(value: Any, name: str) -> Any:
    return value.get(name) if isinstance(value, Mapping) else getattr(value, name, None)


def _call_parts(call: Any) -> tuple[str, Any, str]:
    # LangChain tool calls are {"name", "args", "id"}; OpenAI ones are
    # {"id", "function": {"name", "arguments"}} with the arguments as JSON text.
    function = _get(call, "function")
    if function is not None:
        return _get(function, "name"), _get(function, "arguments"), _get(call, "id") or ""
    return _get(call, "name"), _get(call, "args"), _get(call, "id") or ""


class ToolCallNode:
    """A graph node that runs the tool calls of the last message through the case's tools.

    Use it where a LangGraph graph would use ``ToolNode``: it reads the
    :class:`~gatework.actions.ToolBox` from ``state[tools_key]``, so lookups run and are recorded
    and actions are held, and answers each call with a tool message (the lookup's result, or the
    held result for an action). Messages are plain dicts, which ``add_messages`` converts.

    A failing call raises instead of becoming an error message, so the case goes to a person
    instead of the model working around a failed read.
    """

    def __init__(self, *, tools_key: str = "tools", messages_key: str = "messages") -> None:
        self._tools_key = tools_key
        self._messages_key = messages_key

    def __call__(self, state: Any) -> dict[str, Any]:
        tools = state[self._tools_key]
        if not isinstance(tools, ToolBox):
            raise TypeError(
                f"state[{self._tools_key!r}] is {type(tools).__name__}, not the case's ToolBox; "
                "declare it on the graph state so LangGraph keeps it"
            )
        messages = state[self._messages_key]
        calls = _get(messages[-1], "tool_calls") if messages else None
        out = []
        for call in calls or ():
            name, arguments, call_id = _call_parts(call)
            out.append(
                {
                    "role": "tool",
                    "content": tools.run_tool_call(name, arguments),
                    "tool_call_id": call_id,
                    "name": name,
                }
            )
        return {self._messages_key: out}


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
