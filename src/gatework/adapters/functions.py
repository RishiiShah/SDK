"""Plain-function adapter: any callable can be an agent."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any

from gatework.strict import Reply
from gatework.workflow import Agent, AgentRequest

_FIELDS = ("task", "context", "sheet", "attempt", "reasons", "tools", "case_id", "request")
_NAMEABLE = (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)


def agent_from_function(fn: Callable[..., str | Reply]) -> Agent:
    """Wrap ``fn`` as an agent. It receives only the fields it names, chosen from
    ``task, context, sheet, attempt, reasons, tools, case_id, request`` (``**kwargs`` gets all
    of them), and returns the reply text or a :class:`~gatework.strict.Reply`.

    Call tools through ``tools`` (``tools.call("get_order", order_id=...)`` or
    ``tools["get_order"](...)``): lookups run and are recorded, actions are held until checked.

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

    def agent(request: AgentRequest) -> str | Reply:
        values: dict[str, Any] = {
            "task": request.task,
            "context": request.context,
            "sheet": request.sheet,
            "attempt": request.attempt,
            "reasons": request.reasons,
            "tools": request.tools,
            "case_id": request.case_id,
            "request": request,
        }
        kwargs = values if takes_everything else {k: v for k, v in values.items() if k in accepted}
        return fn(**kwargs)

    return agent
