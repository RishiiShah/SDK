# 009: Framework adapters, escalation queue and telemetry

- Status: accepted; queue and telemetry records changed to one per case by 015 (2026-12-06)
- Date: 2026-12-02

## Context

Requirements 8.1, 8.2 and 4.3 (PRD R5, R6, R10, G-5).
The core SDK must not depend on any agent framework, and telemetry must never endanger the audit record.

## Decision

- **Adapters are duck-typed.** `adapters.functions` turns any callable into an agent (`agent_from_function`) by passing only the fields the function names (`task, context, feedback, attempt, step, verdict, request`); unsupported required parameters and async functions fail at wiring time.
- `guard_tool(request, fn)` runs the step's pre-call rules first and raises `ToolCallRefused` (tool not executed).
- `adapters.langgraph` wraps anything with `.invoke(state)` as an agent (`agent_from_runnable`; retry `feedback` and `attempt` are in the state) and exposes a whole workflow as a graph node (`GateNode`) that writes `{run_id, status, reason, outputs}` into state so a conditional edge can route escalations.
- Neither module imports its framework.
- **Escalation queue:** an append-only JSONL file written when a run ends `escalated` (rule escalation, retries exhausted, insufficient evidence, tool escalation, engine unavailable).
- Items carry run, workflow, step, reason, evidence (missing items or the evidence cited by the escalating rule) and a UTC timestamp.
- Completed and warn-mode runs queue nothing (abstain was removed on 2026-12-06).
- Resolution is out of scope.
- **Telemetry:** `Trace(exporters=[...])`.
- The JSONL write happens first; exporter exceptions are contained, collected in `trace.export_errors`, and surfaced as `RuntimeWarning`.
- `OpenTelemetryExporter` emits one span per step record (`gatework.step <step>`), lasting `timing_ms`, with the decision as attributes; escalations set span status ERROR.
- Rule results in the trace now carry the `evidence` a rule cited, which feeds the queue.

## Alternatives considered

- Import LangGraph and subclass its node types: ties the SDK's import time and version range to LangGraph.
- Let exporter failures raise: an outage in a collector would take agents down.
- A database-backed queue: heavier than the MVP needs; a JSONL file is easy to tail, ship and test.

## Consequences

Only the synchronous workflow is supported (async agents are rejected explicitly).
OpenAI Agents SDK and MCP adapters are deferred; the `AgentRequest` seam is where they attach.
