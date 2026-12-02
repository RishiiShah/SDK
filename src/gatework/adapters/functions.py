"""Plain-function adapter: any callable can be an agent, and any tool can be guarded."""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable
from typing import Any

from gatework.workflow import Agent, AgentRequest

_FIELDS = ("task", "context", "feedback", "attempt", "step", "verdict", "request")
_NAMEABLE = (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)


def agent_from_function(fn: Callable[..., Any]) -> Agent:
    """Wrap ``fn`` as an agent. It receives only the fields it names, chosen from
    ``task, context, feedback, attempt, step, verdict, request`` (``**kwargs`` gets all of them).

    Mistakes surface here, when you wire the workflow, not in the middle of a run.
    """
    if inspect.iscoroutinefunction(fn):
        raise TypeError(
            "async functions are not supported by the synchronous workflow; wrap it, for example "
            "with asyncio.run, and pass the wrapper"
        )
    parameters = list(inspect.signature(fn).parameters.values())
    takes_everything = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters)
    accepted = {p.name for p in parameters if p.kind in _NAMEABLE}

    for p in parameters:
        required = p.default is inspect.Parameter.empty
        positional_only = p.kind is inspect.Parameter.POSITIONAL_ONLY
        if (
            required
            and p.kind in (*_NAMEABLE, inspect.Parameter.POSITIONAL_ONLY)
            and (positional_only or p.name not in _FIELDS)
        ):
            raise TypeError(
                f"parameter {p.name!r} of {getattr(fn, '__name__', 'the function')} is not "
                f"something the workflow provides; use any of: {', '.join(_FIELDS)}"
            )

    def agent(request: AgentRequest) -> Any:
        values: dict[str, Any] = {
            "task": request.task,
            "context": request.context,
            "feedback": request.feedback,
            "attempt": request.attempt,
            "step": request.step,
            "verdict": request.verdict,
            "request": request,
        }
        kwargs = values if takes_everything else {k: v for k, v in values.items() if k in accepted}
        return fn(**kwargs)

    return agent


class ToolCallRefused(Exception):  # noqa: N818  (reads better at call sites than ...Error)
    """A pre-call rule refused the tool call, so the tool did not run."""

    def __init__(self, reason: str, action: str) -> None:
        super().__init__(reason)
        self.reason = reason
        self.action = action  # "block" or "escalate"


def guard_tool(
    request: AgentRequest, fn: Callable[..., Any], *, name: str | None = None
) -> Callable[..., Any]:
    """Wrap a tool so the step's pre-call rules run before it executes.

    Refused calls raise :class:`ToolCallRefused` and the tool does not run; an ``escalate``
    refusal also escalates the step. In warn mode calls proceed and the trace records what would
    have been refused. Argument errors raise ``TypeError`` before any rule runs.
    """
    signature = inspect.signature(fn)
    tool_name: str = name or str(getattr(fn, "__name__", "tool"))

    @functools.wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> Any:
        bound = signature.bind(*args, **kwargs)
        decision = request.check_tool_call(tool_name, dict(bound.arguments))
        if not decision.allowed:
            raise ToolCallRefused(decision.reason or "tool call refused", decision.action)
        return fn(*args, **kwargs)

    return guarded
