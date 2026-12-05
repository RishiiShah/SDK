"""LangGraph adapter. Duck-typed on ``.invoke(state)``, so importing this module does not import
LangGraph (install ``gatework[langgraph]`` to use real graphs)."""

from __future__ import annotations

from typing import Any, Protocol

from gatework.workflow import Agent, AgentRequest, Workflow


class _Runnable(Protocol):
    def invoke(self, state: Any, /) -> Any: ...


def agent_from_runnable(
    runnable: _Runnable,
    *,
    task_key: str = "task",
    context_key: str = "context",
    feedback_key: str = "feedback",
    attempt_key: str = "attempt",
    step_key: str = "step",
    verdict_key: str = "verdict",
    bundle_key: str = "bundle",
    output_key: str = "output",
) -> Agent:
    """Use a compiled LangGraph graph (anything with ``.invoke``) as a workflow agent.

    Each attempt invokes the graph with
    ``{task, context, feedback, attempt, step, verdict, bundle}`` and the step's output is
    ``result[output_key]``. ``feedback`` carries the reason the previous attempt was rejected, so
    the graph can correct itself on retry, and ``verdict`` holds the sufficiency check result
    (including its evidence records) when the step declares ``sufficiency=``. ``bundle`` is the
    same evidence numbered for citation (see :mod:`gatework.citations`).

    LangGraph silently drops state keys that are not declared on the graph's ``TypedDict``
    schema, so a graph receives ``step``, ``verdict`` and ``bundle`` only when its state schema
    declares them::

        class AgentState(TypedDict, total=False):
            step: str
            verdict: Any
            bundle: Any
    """

    def agent(request: AgentRequest) -> Any:
        result = runnable.invoke(
            {
                task_key: request.task,
                context_key: request.context,
                feedback_key: request.feedback,
                attempt_key: request.attempt,
                step_key: request.step,
                verdict_key: request.verdict,
                bundle_key: request.bundle,
            }
        )
        if output_key not in result:
            raise KeyError(
                f"graph result has no {output_key!r} key (found: {', '.join(sorted(result))}); "
                "set output_key to the state field holding the step output"
            )
        return result[output_key]

    return agent


class GateNode:
    """A LangGraph node that runs a whole gated :class:`~gatework.Workflow`.

    Reads ``task`` (and optional ``context``) from graph state and writes a summary under
    ``result_key``: ``{run_id, status, reason, outputs, trace}``. ``trace`` holds the per-step
    records written by ``trace.save`` (sufficiency, missing, evidence, and attempts). Branch on
    ``status`` with a conditional edge to route escalations to a human.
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
                "run_id": result.run_id,
                "status": result.status,
                "reason": result.reason,
                "outputs": {
                    name: out.model_dump(mode="json") for name, out in result.outputs.items()
                },
                "trace": result.trace.records,
            }
        }
