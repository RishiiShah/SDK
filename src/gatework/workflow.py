"""Workflow: named steps, declared transitions, and the run loop.

Per step: sufficiency check (before the model acts), then agent call, then gate. Every step
appends one record to the trace.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

from gatework.evidence import (
    EngineClient,
    EngineUnavailableError,
    RecordingEngine,
    Verdict,
)
from gatework.gate import Gate, GateDecision, ToolCallDecision
from gatework.queue import EscalationItem, EscalationQueue
from gatework.rules import Rule, ToolCall
from gatework.trace import Trace, input_hash

OnInsufficient = Literal["escalate", "abstain"]
RunStatus = Literal["completed", "escalated", "abstained"]

_MAX_STEP_VISITS = 1000  # guard against transition loops


class TransitionError(Exception):
    """A step tried to move somewhere the workflow did not declare."""


@dataclass(frozen=True)
class AgentRequest:
    step: str
    task: str
    context: dict[str, Any]
    attempt: int
    feedback: str | None  # reason the previous attempt was rejected
    verdict: Verdict | None  # sufficiency verdict for this step, if any
    # Call before executing a tool. Runs the step's pre-call rules (Requirement 2.8).
    check_tool_call: Callable[[str, dict[str, Any]], ToolCallDecision] = field(
        default=lambda name, args: ToolCallDecision(True, "allow")
    )


Agent = Callable[[AgentRequest], Any]


@dataclass
class Step:
    name: str
    output: type[BaseModel] | None = None
    rules: tuple[Rule, ...] = ()
    pre_rules: tuple[Rule, ...] = ()
    sufficiency: str | None = None
    #: Rubric whose `outputs` checks judge this step's output (engine-side).
    output_rubric: str | None = None
    max_retries: int = 0
    on_insufficient: OnInsufficient = "escalate"
    next: Callable[[BaseModel | None], str | None] | None = None


@dataclass
class RunResult:
    run_id: str
    status: RunStatus
    outputs: dict[str, BaseModel] = field(default_factory=dict)
    reason: str | None = None
    trace: Trace = field(default_factory=Trace)


def _apply_output_check(
    decision: GateDecision,
    judged: str,
    reason: str,
    blocking: bool,
    *,
    warn: bool,
    attempt: int,
    max_retries: int,
) -> GateDecision:
    """Fold the engine's output judgement into the gate decision. Uncertified rubrics and warn mode
    record without enforcing."""
    if judged == "pass":
        return decision
    if not blocking or warn:
        return GateDecision(
            "allow", decision.reason, decision.value, decision.rule_results, would_block=True
        )
    if judged == "escalate":
        return GateDecision("escalate", reason, decision.value, decision.rule_results)
    if attempt < max_retries:
        return GateDecision("retry", reason, decision.value, decision.rule_results)
    return GateDecision(
        "escalate", f"retries exhausted: {reason}", decision.value, decision.rule_results
    )


def _escalation_evidence(record: dict[str, Any]) -> list[Any]:
    """What a human needs to see: the missing items, or the evidence the escalating rule cited."""
    if record["sufficiency"] == "insufficient" and record["missing"]:
        return list(record["missing"])
    evidence: list[Any] = []
    if record["attempts"]:
        for result in record["attempts"][-1]["rule_results"]:
            if result["outcome"] != "pass":
                evidence.extend(result["evidence"])
    return evidence


class Workflow:
    def __init__(
        self,
        name: str,
        *,
        engine: EngineClient | None = None,
        warn_mode: bool = False,
        escalation_queue: EscalationQueue | None = None,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.name = name
        self._engine = engine
        self._queue = escalation_queue
        self._warn_mode = warn_mode
        self._clock = clock
        self._steps: dict[str, Step] = {}
        self._allowed: dict[str, set[str]] = {}

    # --- definition -----------------------------------------------------------------

    def step(
        self,
        name: str,
        *,
        output: type[BaseModel] | None = None,
        rules: Sequence[Rule] = (),
        pre_rules: Sequence[Rule] = (),
        sufficiency: str | None = None,
        output_rubric: str | None = None,
        max_retries: int = 0,
        on_insufficient: OnInsufficient = "escalate",
        next: Callable[[BaseModel | None], str | None] | None = None,  # noqa: A002
    ) -> None:
        if name in self._steps:
            raise ValueError(f"duplicate step name: {name}")
        if max_retries < 0:
            raise ValueError("max_retries must be >= 0")
        if output_rubric is not None and output is None:
            raise ValueError("output_rubric needs an output contract to judge")
        previous = list(self._steps)[-1] if self._steps else None
        self._steps[name] = Step(
            name,
            output,
            tuple(rules),
            tuple(pre_rules),
            sufficiency,
            output_rubric,
            max_retries,
            on_insufficient,
            next,
        )
        if previous is not None:
            self._allowed.setdefault(previous, set()).add(name)

    def allow(self, source: str, target: str) -> None:
        """Declare an extra allowed transition."""
        for name in (source, target):
            if name not in self._steps:
                raise TransitionError(f"unknown step: {name}")
        self._allowed.setdefault(source, set()).add(target)

    # --- execution ------------------------------------------------------------------

    def run(
        self,
        agent: Agent,
        task: str,
        *,
        context: dict[str, Any] | None = None,
        run_id: str | None = None,
        trace: Trace | None = None,
    ) -> RunResult:
        if not self._steps:
            raise ValueError("workflow has no steps")
        if self._engine is None and any(
            s.sufficiency or s.output_rubric for s in self._steps.values()
        ):
            raise ValueError(
                "a step declares sufficiency or output_rubric but the workflow has no engine"
            )

        ctx = dict(context or {})
        result = RunResult(
            run_id=run_id or f"r_{uuid.uuid4().hex[:8]}", status="completed", trace=trace or Trace()
        )
        recorder = RecordingEngine(self._engine) if self._engine is not None else None
        gate = Gate(recorder, warn_mode=self._warn_mode)

        current: str | None = next(iter(self._steps))
        visits = 0
        while current is not None:
            visits += 1
            if visits > _MAX_STEP_VISITS:
                raise TransitionError(f"more than {_MAX_STEP_VISITS} step visits; loop?")
            step = self._steps[current]
            record, terminal, value = self._run_step(step, agent, task, ctx, result, gate, recorder)
            if value is not None:
                result.outputs[step.name] = value
            if terminal is not None:
                record["next"] = record.get("next") or terminal
                result.trace.append(record)
                if terminal == "escalate" and self._queue is not None:
                    self._queue.append(
                        EscalationItem(
                            run=result.run_id,
                            workflow=self.name,
                            step=step.name,
                            reason=result.reason or "escalated",
                            evidence=_escalation_evidence(record),
                        )
                    )
                return result
            current = self._resolve_next(step, value)
            record["next"] = current or "end"
            result.trace.append(record)
        return result

    def _resolve_next(self, step: Step, value: BaseModel | None) -> str | None:
        if step.next is None:
            names = list(self._steps)
            index = names.index(step.name) + 1
            return names[index] if index < len(names) else None
        target = step.next(value)
        if target is None:
            return None
        if target not in self._steps:
            raise TransitionError(f"unknown step: {target}")
        if target not in self._allowed.get(step.name, set()):
            raise TransitionError(f"{step.name} -> {target} is not a declared transition")
        return target

    def _run_step(
        self,
        step: Step,
        agent: Agent,
        task: str,
        ctx: dict[str, Any],
        result: RunResult,
        gate: Gate,
        recorder: RecordingEngine | None,
    ) -> tuple[dict[str, Any], str | None, BaseModel | None]:
        """Run one step. Returns (trace record, terminal outcome or None, validated output)."""
        started = self._clock()
        record: dict[str, Any] = {
            "run": result.run_id,
            "workflow": self.name,
            "step": step.name,
            "input_hash": input_hash({"task": task, "context": ctx}),
            "rubric": step.sufficiency,
            "sufficiency": None,
            "missing": [],
            "blocking": None,
            "advisory": False,
            "would_block": False,
            "evidence": [],
            "attempts": [],
            "tool_calls": [],
            "outcome": "allow",
            "next": None,
        }

        def finish(
            terminal: str | None, reason: str | None, value: BaseModel | None = None
        ) -> tuple[dict[str, Any], str | None, BaseModel | None]:
            record["timing_ms"] = round((self._clock() - started) * 1000, 3)
            if reason is not None:
                result.reason = reason
            if terminal == "escalate":
                result.status = "escalated"
                record["outcome"] = "escalate"
            elif terminal == "abstain":
                result.status = "abstained"
                record["outcome"] = "abstain"
            return record, terminal, value

        verdict: Verdict | None = None
        if step.sufficiency is not None:
            assert recorder is not None  # checked in run()
            call_started = self._clock()
            try:
                verdict = recorder.check_sufficiency(step.sufficiency, ctx)
                record["sufficiency_ms"] = round((self._clock() - call_started) * 1000, 3)
            except EngineUnavailableError as exc:
                record["sufficiency"] = "unavailable"
                record["next"] = "escalate"
                return finish("escalate", f"engine unavailable: {exc}")

            record["sufficiency"] = verdict.status
            record["missing"] = [str(m) for m in verdict.missing]
            if verdict.warnings:
                record["warnings"] = [str(m) for m in verdict.warnings]
            record["blocking"] = verdict.blocking
            record["evidence"] = [e.to_trace() for e in verdict.evidence]
            if verdict.rubric_version:
                record["rubric"] = verdict.rubric_ref

            if verdict.status == "insufficient":
                if verdict.blocking and self._warn_mode:
                    # Warn mode: report what enforcement would have done, then carry on.
                    record["would_block"] = True
                elif verdict.blocking:
                    record["next"] = step.on_insufficient
                    reason = "insufficient context: " + "; ".join(str(m) for m in verdict.missing)
                    return finish(step.on_insufficient, reason)
                else:
                    record["advisory"] = True  # uncertified rubric: reported, never blocks

        if step.output is None:
            return finish(None, None)

        feedback: str | None = None
        value: BaseModel | None = None
        attempt = 0
        while True:
            tool_escalation: list[str] = []

            def check_tool_call(
                tool: str, args: dict[str, Any], _esc: list[str] = tool_escalation
            ) -> ToolCallDecision:
                decision = gate.check_tool_call(ToolCall(tool, args), step.pre_rules)
                record["tool_calls"].append(
                    {
                        "tool": tool,
                        "args": args,
                        "action": decision.action,
                        "reason": decision.reason,
                        "rule": decision.rule,
                        "would_block": decision.would_block,
                    }
                )
                if decision.action == "escalate" and decision.reason:
                    _esc.append(decision.reason)
                return decision

            raw = agent(
                AgentRequest(step.name, task, ctx, attempt, feedback, verdict, check_tool_call)
            )
            if tool_escalation:
                record["attempts"].append(
                    {
                        "attempt": attempt,
                        "output": raw,
                        "action": "escalate",
                        "reason": tool_escalation[0],
                        "would_block": False,
                        "rule_results": [],
                        "evidence_reads": [],
                    }
                )
                return finish("escalate", tool_escalation[0])
            if recorder is not None:
                recorder.reset()
            decision: GateDecision = gate.evaluate(
                step.output, raw, step.rules, attempt=attempt, max_retries=step.max_retries
            )
            output_check: dict[str, Any] | None = None
            if (
                step.output_rubric is not None
                and decision.action == "allow"
                and not decision.would_block
            ):
                assert recorder is not None  # checked in run()
                try:
                    judged = recorder.evaluate_output(
                        step.output_rubric,
                        ctx,
                        decision.value.model_dump(mode="json"),  # type: ignore[union-attr]
                    )
                except EngineUnavailableError as exc:
                    decision = GateDecision(
                        "escalate",
                        f"engine unavailable: {exc}",
                        decision.value,
                        decision.rule_results,
                    )
                else:
                    output_check = {
                        "decision": judged.decision,
                        "reason": judged.reason,
                        "check": judged.check,
                        "rubric": judged.rubric_ref,
                        "blocking": judged.blocking,
                    }
                    if judged.warnings:
                        output_check["warnings"] = [str(m) for m in judged.warnings]
                    decision = _apply_output_check(
                        decision,
                        judged.decision,
                        judged.reason,
                        judged.blocking,
                        warn=self._warn_mode,
                        attempt=attempt,
                        max_retries=step.max_retries,
                    )
            record["attempts"].append(
                {
                    "attempt": attempt,
                    "output": raw,
                    "action": decision.action,
                    "reason": decision.reason,
                    "would_block": decision.would_block,
                    "rule_results": [
                        {
                            "rule": r.rule,
                            "outcome": r.outcome,
                            "reason": r.reason,
                            "evidence": list(r.evidence),
                        }
                        for r in decision.rule_results
                    ],
                    "evidence_reads": list(recorder.reads) if recorder is not None else [],
                    **({"output_check": output_check} if output_check is not None else {}),
                }
            )
            if decision.action == "retry":
                feedback = decision.reason
                attempt += 1
                continue
            if decision.action == "escalate":
                return finish("escalate", decision.reason)
            value = decision.value
            return finish(None, None, value)
