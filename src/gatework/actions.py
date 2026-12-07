"""Tool wrapper: watch the agent's lookups and hold its actions until the engine has checked them.

Each tool is declared once as a lookup (a read, which runs and is recorded) or an action (a
change, which is held and runs only after the engine's check says send). The agent calls tools
through the :class:`ToolBox` it gets with each attempt.

A held action gives the agent a structured result instead of the tool's own (see
:func:`held_result`), so tool-calling agents (OpenAI-style message loops, LangGraph tool nodes)
can put it in a tool message and carry on to their reply.
"""

from __future__ import annotations

import copy
import inspect
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from gatework.case import Action, Lookup
from gatework.trace import dumps

__all__ = ["HELD", "Release", "Tool", "ToolBox", "action", "held_result", "lookup", "run_held"]

ToolKind = Literal["lookup", "action"]

#: The note in a held action's result.
HELD = "runs only after the check passes"


@dataclass(frozen=True)
class Tool:
    name: str
    fn: Callable[..., Any]
    kind: ToolKind


def lookup(fn: Callable[..., Any], *, name: str | None = None) -> Tool:
    """Declare a read. It runs when the agent calls it; the call and its result are recorded."""
    return Tool(name or str(getattr(fn, "__name__", "tool")), fn, "lookup")


def action(fn: Callable[..., Any], *, name: str | None = None) -> Tool:
    """Declare a change (refund, booking). It is held until the engine's check says send."""
    return Tool(name or str(getattr(fn, "__name__", "tool")), fn, "action")


def held_result(held: Action) -> dict[str, Any]:
    """What the agent gets back from an action call instead of the tool's result."""
    return {
        "status": "held",
        "action_id": held.id,
        "tool": held.tool,
        "args": copy.deepcopy(held.args),
        "note": HELD,
    }


def tool_table(tools: Sequence[Tool]) -> dict[str, Tool]:
    table: dict[str, Tool] = {}
    for tool in tools:
        if tool.name in table:
            raise ValueError(f"duplicate tool name: {tool.name}")
        table[tool.name] = tool
    return table


class ToolBox:
    """The tools of one attempt. Records every lookup and holds every action."""

    def __init__(self, tools: Mapping[str, Tool]) -> None:
        self._tools = tools
        self.lookups: list[Lookup] = []
        self.held: list[Action] = []

    def call(self, name: str, /, *args: Any, **kwargs: Any) -> Any:
        tool = self._tools.get(name)
        if tool is None:
            known = ", ".join(sorted(self._tools)) or "none"
            raise KeyError(f"unknown tool {name!r}; declared tools: {known}")
        # Bind to the tool's signature so argument errors surface here, before anything is held.
        arguments = dict(inspect.signature(tool.fn).bind(*args, **kwargs).arguments)
        if tool.kind == "lookup":
            result = tool.fn(*args, **kwargs)
            self.lookups.append(Lookup(name, copy.deepcopy(arguments), copy.deepcopy(result)))
            return result
        held = Action(f"A{len(self.held) + 1}", name, copy.deepcopy(arguments))
        self.held.append(held)
        return held_result(held)

    def run_tool_call(self, name: str, arguments: str | Mapping[str, Any] | None = None) -> str:
        """Run one tool call a model asked for and return the result as JSON text for the tool
        message.

        ``arguments`` is JSON text (OpenAI ``function.arguments``) or a mapping (LangChain
        ``tool_calls[i]["args"]``). A lookup returns the tool's result; an action returns
        :func:`held_result`. Errors (unknown tool, bad arguments, a failing lookup) raise, so
        the case goes to a person instead of the model guessing around them.
        """
        args = json.loads(arguments) if isinstance(arguments, str) else dict(arguments or {})
        if not isinstance(args, dict):
            raise TypeError(f"arguments for tool {name!r} must be a JSON object, got {args!r}")
        return dumps(self.call(name, **args))

    def __getitem__(self, name: str) -> Callable[..., Any]:
        if name not in self._tools:
            self.call(name)  # raises the unknown-tool error
        return lambda *args, **kwargs: self.call(name, *args, **kwargs)


@dataclass(frozen=True)
class Release:
    """A held action that ran after the engine said send.

    ``operation_id`` (``"<case_id>:<action id>"``) is stable for a case, so a tool can use it as
    an idempotency key when the caller reuses the case id.
    """

    case_id: str
    action: Action
    operation_id: str
    receipt: Any = None


@dataclass
class ActionRun:
    released: list[Release] = field(default_factory=list)
    log: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None


def run_held(case_id: str, held: Sequence[Action], tools: Mapping[str, Tool]) -> ActionRun:
    """Run cleared actions in the order the agent asked for them.

    A failure stops the run: the failed action is never retried, since it may already have
    changed something, and the actions after it do not run.
    """
    out = ActionRun()
    for item in held:
        operation_id = f"{case_id}:{item.id}"
        try:
            receipt = tools[item.tool].fn(**copy.deepcopy(item.args))
        except Exception as exc:
            out.error = f"action {item.id} ({item.tool}) failed: {type(exc).__name__}: {exc}"
            out.log.append(
                {"id": item.id, "tool": item.tool, "status": "failed", "error": out.error}
            )
            return out
        out.released.append(Release(case_id, item, operation_id, receipt))
        out.log.append(
            {
                "id": item.id,
                "tool": item.tool,
                "status": "ran",
                "operation_id": operation_id,
                "receipt": receipt,
            }
        )
    return out
