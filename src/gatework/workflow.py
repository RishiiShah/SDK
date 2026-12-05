"""Workflow: named steps, declared transitions, and the run loop.

Per step: sufficiency check (before the model acts), then agent call, then gate. Every step
appends one record to the trace.
"""

from __future__ import annotations

import copy
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Literal

from pydantic import BaseModel

from gatework.bundle import Bundle
from gatework.citations import CitationResult, check_citations
from gatework.evidence import (
    EngineClient,
    EngineUnavailableError,
    EvidenceItem,
    ReadMode,
    RecordingEngine,
    StrictEngineClient,
    UnsupportedCapabilityError,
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


class ToolCallRefused(Exception):  # noqa: N818  (reads better at call sites than ...Error)
    """A pre-call rule refused the tool call, so the tool did not run."""

    def __init__(self, reason: str, action: str) -> None:
        super().__init__(reason)
        self.reason = reason
        self.action = action  # "block" or "escalate"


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
    #: The verdict's evidence, numbered for citation (``{E1.total}``); None without sufficiency.
    bundle: Bundle | None = None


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
    protected: bool = False
    commit: Callable[[Release], dict[str, Any] | None] | None = None
    #: Output field holding free text whose facts must cite the bundle (see gatework.citations).
    cite: str | None = None


@dataclass(frozen=True)
class Release:
    """What a protected step hands to its commit callback after the post-check passed.

    ``operation_id`` (default ``"<run_id>:<step>"``) is the idempotency key for the write. It is
    only stable across retries when the caller passes the same ``run_id``; a generated run id is
    new on every run, so a retry without one is a new operation.
    """

    run_id: str
    step: str
    value: BaseModel
    scope: Mapping[str, Any]
    rubric_ref: str
    operation_id: str = ""

    def __post_init__(self) -> None:
        if not self.operation_id:
            object.__setattr__(self, "operation_id", f"{self.run_id}:{self.step}")


@dataclass
class RunResult:
    run_id: str
    status: RunStatus
    outputs: dict[str, BaseModel] = field(default_factory=dict)
    reason: str | None = None
    trace: Trace = field(default_factory=Trace)
    released: dict[str, Release] = field(default_factory=dict)


def _is_pinned(ref: str) -> bool:
    rubric_id, sep, version = ref.partition("@")
    return bool(sep and rubric_id.strip() and version.strip())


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


def _unaudited_evidence(evidence: Sequence[EvidenceItem]) -> str | None:
    """Why a protected release cannot be audited, or None. An engine that does not report what the
    post-check read, how it read it, or a digest of it cannot authorize a release."""
    if not evidence:
        return "the post-check reported no evidence"
    for item in evidence:
        if item.read_mode is not ReadMode.AUTHORITATIVE:
            return f"post-check evidence from {item.source} was not read authoritatively"
        if not item.reference:
            return f"post-check evidence from {item.source} has no digest"
    return None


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


def _refusal_attempt(attempt: int, output: Any, action: str, reason: str) -> dict[str, Any]:
    """Attempt entry for a step ended by a tool-call refusal. No output rule ran on it."""
    return {
        "attempt": attempt,
        "output": output,
        "action": action,
        "reason": reason,
        "would_block": False,
        "rule_results": [],
        "evidence_reads": [],
    }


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
        protected: bool = False,
        commit: Callable[[Release], dict[str, Any] | None] | None = None,
        cite: str | None = None,
    ) -> None:
        if name in self._steps:
            raise ValueError(f"duplicate step name: {name}")
        if max_retries < 0:
            raise ValueError("max_retries must be >= 0")
        if output_rubric is not None and output is None:
            raise ValueError("output_rubric needs an output contract to judge")
        if commit is not None and not protected:
            raise ValueError("commit needs protected=True")
        if cite is not None:
            if output is None or sufficiency is None:
                raise ValueError("cite needs an output contract and sufficiency= for the evidence")
            if cite not in output.model_fields:
                raise ValueError(f"cite names {cite!r}, which {output.__name__} does not declare")
        if protected:
            self._check_protected(name, output, sufficiency, output_rubric)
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
            protected,
            commit,
            cite,
        )
        if previous is not None:
            self._allowed.setdefault(previous, set()).add(name)

    def _check_protected(
        self,
        name: str,
        output: type[BaseModel] | None,
        sufficiency: str | None,
        output_rubric: str | None,
    ) -> None:
        if sufficiency is None or output_rubric is None or output is None:
            raise ValueError(f"protected step {name!r} needs sufficiency, output_rubric and output")
        for ref in (sufficiency, output_rubric):
            if not _is_pinned(ref):
                raise ValueError(f"protected step {name!r}: {ref!r} must be pinned as id@version")
        if self._warn_mode:
            raise ValueError(f"protected step {name!r} cannot run in warn mode")
        if not isinstance(self._engine, StrictEngineClient):
            raise ValueError(
                f"protected step {name!r} needs an engine with strict reads and checks"
            )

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

        # Authoritative scope: agent edits to request.context must not reach checks or trace.
        ctx = copy.deepcopy(context or {})
        result = RunResult(
            run_id=run_id or f"r_{uuid.uuid4().hex}", status="completed", trace=trace or Trace()
        )
        recorder = RecordingEngine(self._engine) if self._engine is not None else None
        gate = Gate(recorder, warn_mode=self._warn_mode)
        strict = (
            RecordingEngine(self._engine, read_mode=ReadMode.AUTHORITATIVE)
            if self._engine is not None
            else None
        )
        strict_gate = Gate(strict)

        current: str | None = next(iter(self._steps))
        visits = 0
        while current is not None:
            visits += 1
            if visits > _MAX_STEP_VISITS:
                raise TransitionError(f"more than {_MAX_STEP_VISITS} step visits; loop?")
            step = self._steps[current]
            record, terminal, value = self._run_step(
                step, agent, task, ctx, result, gate, recorder, strict_gate, strict
            )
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
        strict_gate: Gate,
        strict: RecordingEngine | None,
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
        bundle = Bundle.from_verdict(verdict) if verdict is not None else None

        # Protected attempts judge against authoritative reads; everything else keeps the cache.
        post_gate, post_recorder = (strict_gate, strict) if step.protected else (gate, recorder)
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

            request = AgentRequest(
                step.name,
                task,
                copy.deepcopy(ctx),
                attempt,
                feedback,
                verdict,
                check_tool_call,
                bundle,
            )
            try:
                raw = agent(request)
            except ToolCallRefused as refused:
                # No "blocked" status exists: a Block the step cannot retry ends as "escalate".
                record["attempts"].append(
                    _refusal_attempt(attempt, None, refused.action, refused.reason)
                )
                return finish("escalate", refused.reason)
            if tool_escalation:
                record["attempts"].append(
                    _refusal_attempt(attempt, raw, "escalate", tool_escalation[0])
                )
                return finish("escalate", tool_escalation[0])
            if post_recorder is not None:
                post_recorder.reset()
            try:
                decision = post_gate.evaluate(
                    step.output, raw, step.rules, attempt=attempt, max_retries=step.max_retries
                )
            except UnsupportedCapabilityError as exc:
                decision = GateDecision("escalate", f"unsupported capability: {exc}")
            cited: CitationResult | None = None
            if (
                step.cite is not None
                and bundle is not None
                and decision.action == "allow"
                and decision.value is not None
            ):
                cited = check_citations(
                    str(getattr(decision.value, step.cite)), bundle, known=ctx.values()
                )
                # The answer the caller gets carries the evidence values, never the agent's typing.
                filled = decision.value.model_copy(update={step.cite: cited.text})
                decision = GateDecision(
                    decision.action,
                    decision.reason,
                    filled,
                    decision.rule_results,
                    decision.would_block,
                )
                if not cited.ok and not decision.would_block:
                    decision = _apply_output_check(
                        decision,
                        "block",
                        "citation check: " + "; ".join(cited.problems),
                        True,
                        warn=self._warn_mode,
                        attempt=attempt,
                        max_retries=step.max_retries,
                    )
            output_check: dict[str, Any] | None = None
            if (
                step.output_rubric is not None
                and decision.action == "allow"
                and not decision.would_block
            ):
                assert post_recorder is not None  # checked in run()
                try:
                    judged = post_recorder.evaluate_output(
                        step.output_rubric,
                        ctx,
                        decision.value.model_dump(mode="json"),  # type: ignore[union-attr]
                        verification="strict" if step.protected else "legacy",
                    )
                except UnsupportedCapabilityError as exc:
                    decision = GateDecision(
                        "escalate",
                        f"unsupported capability: {exc}",
                        decision.value,
                        decision.rule_results,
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
                    if step.protected:  # legacy traces keep their exact shape
                        output_check.update(
                            verification=judged.verification,
                            evidence=[e.to_trace(audit=True) for e in judged.evidence],
                            missing=[str(m) for m in judged.missing],
                        )
                    decision = _apply_output_check(
                        decision,
                        judged.decision,
                        judged.reason,
                        judged.blocking or step.protected,
                        warn=self._warn_mode,
                        attempt=attempt,
                        max_retries=step.max_retries,
                    )
                    if step.protected and judged.verification != "strict":
                        decision = GateDecision(
                            "escalate",
                            f"unsupported capability: verification {judged.verification!r}",
                            decision.value,
                            decision.rule_results,
                        )
                    elif (
                        step.protected
                        and verdict is not None
                        and step.sufficiency == step.output_rubric
                        and judged.rubric_ref != verdict.rubric_ref
                    ):
                        # Same label, different content: the policy changed during the run.
                        decision = GateDecision(
                            "escalate",
                            f"policy changed during the run: pre-check {verdict.rubric_ref}, "
                            f"post-check {judged.rubric_ref}",
                            decision.value,
                            decision.rule_results,
                        )
                    elif step.protected and decision.action == "allow":
                        gap = _unaudited_evidence(judged.evidence)
                        if gap is not None:
                            decision = GateDecision(
                                "escalate",
                                f"unsupported capability: {gap}",
                                decision.value,
                                decision.rule_results,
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
                    "evidence_reads": list(post_recorder.reads)
                    if post_recorder is not None
                    else [],
                    **({"output_check": output_check} if output_check is not None else {}),
                    **({"citations": cited.to_trace()} if cited is not None else {}),
                }
            )
            if step.protected and decision.action == "allow":
                assert decision.value is not None and step.output_rubric is not None
                release = Release(
                    result.run_id,
                    step.name,
                    decision.value,
                    # Deep copy: a commit callback must not reach the scope later steps check.
                    MappingProxyType(copy.deepcopy(ctx)),
                    step.output_rubric,
                )
                if step.commit is not None:
                    # Never retried: a commit that raised may already have changed state.
                    try:
                        receipt = step.commit(release)
                    except Exception as exc:
                        record["attempts"][-1]["execution"] = {
                            "status": "failed",
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                        return finish("escalate", f"commit failed: {exc}")
                    record["attempts"][-1]["execution"] = {
                        "status": "committed",
                        "receipt": receipt,
                    }
                result.released[step.name] = release
            if decision.action == "retry":
                feedback = decision.reason
                attempt += 1
                continue
            if decision.action == "escalate":
                return finish("escalate", decision.reason)
            value = decision.value
            return finish(None, None, value)
