"""Workflow: one case per request, checked by the engine before anything goes out.

1. The engine builds a fact sheet for the request.
2. Sheet not sufficient: a person takes the case; the agent does not run (watch does not override).
3. Otherwise the agent runs with the sheet. Lookups run and are recorded; actions are held.
4. The engine checks the reply, lookups, held actions and strict-mode claims in one call.
5. The SDK acts on the engine's outcome: send (run held actions, return the reply), retry (run
   the agent again with the engine's reasons), block or person (queue for a person). The engine
   decides; this module never re-decides.
6. One record per case goes to the trace.

Hard line: if the engine cannot be reached or errors at any step, held actions never run and the
case goes to a person.
"""

from __future__ import annotations

import copy
import dataclasses
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from gatework.actions import Release, Tool, ToolBox, run_held, tool_table
from gatework.case import CaseResult, Claim, FactSheet, ItemStatus, Outcome
from gatework.evidence import CaseEngineClient
from gatework.queue import EscalationItem, EscalationQueue
from gatework.strict import Reply
from gatework.trace import Trace, input_hash

__all__ = ["Agent", "AgentRequest", "RunResult", "Workflow"]

# A safety stop, not a policy: the engine enforces max_retries by answering PERSON. This only
# ends a loop if an engine kept answering RETRY forever.
_MAX_ATTEMPTS = 10


@dataclass(frozen=True)
class AgentRequest:
    case_id: str
    task: str
    context: dict[str, Any]
    #: The engine's fact sheet: ``sheet.rendered`` is prompt text, ``sheet.facts`` numbered facts.
    sheet: FactSheet
    #: 1-based.
    attempt: int
    #: Why the engine sent the previous attempt back; empty on the first attempt.
    reasons: tuple[str, ...]
    #: Call tools through this: lookups run and are recorded, actions are held until checked.
    tools: ToolBox

    def messages(self) -> list[dict[str, str]]:
        """Chat messages for a model: the fact sheet as the system message, the task, and on a
        retry why the engine sent the last reply back.

        Plain ``role``/``content`` dicts, which OpenAI-style clients and LangGraph's
        ``add_messages`` both accept. Agents that build their own prompt can ignore this and
        read ``sheet.rendered``, ``sheet.facts`` and ``reasons`` directly.
        """
        out = [
            {
                "role": "system",
                "content": f"Facts from the company's records:\n{self.sheet.rendered}",
            },
            {"role": "user", "content": self.task},
        ]
        if self.reasons:
            listed = "\n".join(f"- {reason}" for reason in self.reasons)
            out.append({"role": "user", "content": f"Your previous reply was sent back:\n{listed}"})
        return out


#: An agent returns the reply text, or a :class:`~gatework.strict.Reply` with strict-mode claims.
Agent = Callable[[AgentRequest], "str | Reply"]


@dataclass
class RunResult:
    case_id: str
    #: SEND, BLOCK or PERSON.
    outcome: Outcome
    #: The reply to send; None unless the outcome is SEND.
    reply: str | None = None
    reason: str = ""
    #: What the engine would have decided outside watch mode (equals ``outcome`` when not watching).
    would_outcome: Outcome = Outcome.UNSPECIFIED
    released: tuple[Release, ...] = ()
    #: The case record, as written to the trace.
    record: dict[str, Any] = field(default_factory=dict)


def _reasons(result: CaseResult) -> tuple[str, ...]:
    reasons = tuple(
        item.reason for item in result.items if item.status is not ItemStatus.OK and item.reason
    )
    return reasons or ((result.reason,) if result.reason else ())


def _problems(result: CaseResult | None) -> list[dict[str, Any]]:
    if result is None:
        return []
    return [dataclasses.asdict(item) for item in result.items if item.status is not ItemStatus.OK]


def _check_record(
    reply: str, toolbox: ToolBox | None, claims: Sequence[Claim], attempt: int
) -> dict[str, Any]:
    return {
        "attempt": attempt,
        "reply": reply,
        "lookups": [dataclasses.asdict(x) for x in toolbox.lookups] if toolbox else [],
        "actions": [dataclasses.asdict(x) for x in toolbox.held] if toolbox else [],
        "claims": [dataclasses.asdict(x) for x in claims],
    }


class Workflow:
    def __init__(
        self,
        name: str,
        *,
        engine: CaseEngineClient,
        rule_book: str,
        tools: Sequence[Tool] = (),
        tenant: str | None = None,
        escalation_queue: EscalationQueue | None = None,
        trace: Trace | None = None,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        if not rule_book.strip():
            raise ValueError("rule_book must name the workflow's rule book")
        self.name = name
        self._engine = engine
        self._rule_book = rule_book
        self._tools = tool_table(tools)
        # Unset: the engine's own tenant (``Engine(url, tenant=...)``), else "default".
        self._tenant = tenant if tenant is not None else str(getattr(engine, "tenant", "default"))
        self._queue = escalation_queue
        self._trace = trace
        self._clock = clock

    def run(
        self,
        agent: Agent,
        task: str,
        *,
        context: dict[str, Any] | None = None,
        case_id: str | None = None,
        as_of_unix_ms: int = 0,
    ) -> RunResult:
        """Run one case. ``case_id`` defaults to a new id; pass a stable one so held actions get
        stable operation ids."""
        started = self._clock()
        # Authoritative scope: agent edits to request.context must not reach the engine or record.
        ctx = copy.deepcopy(context or {})
        case = case_id or f"c_{uuid.uuid4().hex}"
        timings = {"sheet_ms": 0.0, "check_ms": 0.0, "agent_ms": 0.0, "actions_ms": 0.0}
        record: dict[str, Any] = {
            "case": case,
            "workflow": self.name,
            "tenant": self._tenant,
            "rule_book": self._rule_book,
            "request": {"task": task, "context": copy.deepcopy(ctx)},
            "input_hash": input_hash({"task": task, "context": ctx}),
            "sheet": None,
            "precheck": None,
            "attempts": [],
            "actions_run": [],
        }
        would = Outcome.UNSPECIFIED
        last: CaseResult | None = None
        # The watch-mode pre-check result when it would have stopped the case.
        pre_flag: CaseResult | None = None

        def ms(since: float) -> float:
            return round((self._clock() - since) * 1000, 3)

        def finish(
            outcome: Outcome,
            reason: str,
            reply: str | None = None,
            released: tuple[Release, ...] = (),
        ) -> RunResult:
            # A watch-mode pre-check that would have stopped the case outranks later attempts.
            final_would: Outcome
            if would not in (Outcome.UNSPECIFIED, Outcome.SEND):
                final_would = would
            elif last is not None and last.would_outcome is not Outcome.UNSPECIFIED:
                final_would = last.would_outcome
            else:
                final_would = outcome
            timings["total_ms"] = ms(started)
            # Time the check adds to the agent's own work: building the sheet plus the checks.
            timings["added_ms"] = round(timings["sheet_ms"] + timings["check_ms"], 3)
            sheet_rec: dict[str, Any] = {}
            raw_sheet = record.get("sheet")
            if isinstance(raw_sheet, dict):
                sheet_rec = raw_sheet
            record.update(
                outcome=outcome.value,
                would_outcome=final_would.value,
                reason=reason,
                reply=reply,
                timings=dict(timings),
                data_map_id=sheet_rec.get("data_map_id") or "",
                data_map_version=sheet_rec.get("data_map_version") or "",
                rule_book_id=sheet_rec.get("rule_book_id") or "",
                rule_book_version=sheet_rec.get("rule_book_version") or "",
            )
            if self._trace is not None:
                self._trace.append(record)
            if self._queue is not None and outcome is not Outcome.SEND:
                self._queue.append(
                    EscalationItem(
                        case=case,
                        workflow=self.name,
                        outcome=outcome.value,
                        reason=reason,
                        items=_problems(last),
                        would_outcome=final_would.value,
                    )
                )
            elif self._queue is not None and final_would not in (Outcome.SEND, Outcome.UNSPECIFIED):
                # Watch mode sent a case the engine would have stopped. Queue it so a person can
                # approve or overrule the flag and false alarms are counted before blocking is on.
                flagged = pre_flag or last
                self._queue.append(
                    EscalationItem(
                        case=case,
                        workflow=self.name,
                        outcome="watch",
                        reason=(flagged.reason if flagged else "") or final_would.value,
                        items=_problems(flagged),
                        would_outcome=final_would.value,
                    )
                )
            return RunResult(case, outcome, reply, reason, final_would, released, record)

        def check(
            reply: str, toolbox: ToolBox | None, claims: Sequence[Claim], attempt: int
        ) -> tuple[dict[str, Any], CaseResult | None]:
            entry = _check_record(reply, toolbox, claims, attempt)
            began = self._clock()
            try:
                result = self._engine.check_case(
                    self._tenant,
                    sheet,
                    reply,
                    toolbox.lookups if toolbox else [],
                    toolbox.held if toolbox else [],
                    claims,
                    attempt,
                )
            except Exception as exc:
                entry["error"] = f"{type(exc).__name__}: {exc}"
                return entry, None
            finally:
                spent = ms(began)
                entry["check_ms"] = spent
                timings["check_ms"] += spent
            entry["result"] = result.to_record()
            return entry, result

        began = self._clock()
        try:
            sheet = self._engine.build_fact_sheet(
                self._tenant, self._rule_book, copy.deepcopy(ctx), as_of_unix_ms
            )
        except Exception as exc:
            timings["sheet_ms"] = ms(began)
            record["sheet_error"] = f"{type(exc).__name__}: {exc}"
            return finish(Outcome.PERSON, f"engine error building the fact sheet: {exc}")
        timings["sheet_ms"] = ms(began)
        record["sheet"] = sheet.to_record()

        if not sheet.sufficient:
            # Step 2: ask the engine; watch must not let the agent run on an insufficient sheet.
            entry, pre = check("", None, (), 1)
            record["precheck"] = entry
            if pre is None:
                return finish(Outcome.PERSON, f"engine error checking the case: {entry['error']}")
            last = pre
            if pre.outcome is not Outcome.SEND:
                return finish(_final(pre.outcome), pre.reason or "the fact sheet is not sufficient")
            would = pre.would_outcome
            if would not in (Outcome.UNSPECIFIED, Outcome.SEND):
                pre_flag = pre

        reasons: tuple[str, ...] = ()
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            toolbox = ToolBox(self._tools)
            request = AgentRequest(case, task, copy.deepcopy(ctx), sheet, attempt, reasons, toolbox)
            began = self._clock()
            try:
                raw = agent(request)
            except Exception as exc:
                timings["agent_ms"] += ms(began)
                entry = _check_record("", toolbox, (), attempt)
                entry["agent_error"] = f"{type(exc).__name__}: {exc}"
                record["attempts"].append(entry)
                return finish(Outcome.PERSON, f"agent failed: {exc}")
            timings["agent_ms"] += ms(began)
            if isinstance(raw, Reply):
                reply, claims = raw.text, raw.claims
            elif isinstance(raw, str):
                reply, claims = raw, ()
            else:
                entry = _check_record("", toolbox, (), attempt)
                entry["agent_error"] = f"agent returned {type(raw).__name__}, not str or Reply"
                record["attempts"].append(entry)
                return finish(Outcome.PERSON, entry["agent_error"])

            entry, result = check(reply, toolbox, claims, attempt)
            record["attempts"].append(entry)
            if result is None:
                return finish(Outcome.PERSON, f"engine error checking the case: {entry['error']}")
            last = result

            if result.outcome is Outcome.SEND:
                began = self._clock()
                ran = run_held(case, toolbox.held, self._tools)
                timings["actions_ms"] = ms(began)
                record["actions_run"] = ran.log
                if ran.error is not None:
                    return finish(Outcome.PERSON, ran.error, released=tuple(ran.released))
                return finish(Outcome.SEND, result.reason, reply, tuple(ran.released))
            if result.outcome is Outcome.RETRY:
                reasons = _reasons(result)
                continue
            return finish(_final(result.outcome), result.reason or result.outcome.value)
        return finish(Outcome.PERSON, f"the engine asked for more than {_MAX_ATTEMPTS} attempts")


def _final(outcome: Outcome) -> Outcome:
    # BLOCK stays BLOCK; anything else that is not SEND (PERSON, an unexpected RETRY on the
    # pre-check, an unspecified outcome) goes to a person, never through.
    return Outcome.BLOCK if outcome is Outcome.BLOCK else Outcome.PERSON
