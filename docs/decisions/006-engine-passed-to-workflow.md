# 006: `Workflow(name, engine=...)` and `AgentRequest` for agents

- Status: accepted
- Date: 2026-12-02

## Context

The PRD example builds `Workflow("refund-bot")` with no engine argument, yet `wf.step(..., sufficiency=...)` needs one.
Agents also need the step, feedback and verdict.

## Decision

- The workflow takes `engine=` explicitly.
- `sufficiency` without an engine raises `ValueError` at `run()`.
- Agents are `Callable[[AgentRequest], Any]`.
- `AgentRequest` carries step, task, context, attempt, feedback (the reason the previous attempt failed), the verdict, and `check_tool_call`.
- `gatework.evidence.EngineClient` is the Protocol; the PRD's `Engine(url=...)` factory arrives with the gRPC client (Task 4).

## Alternatives considered

- Module-level default engine: hidden global state, hard to test.
- Positional `(step, task, feedback)` agent signature: breaks whenever we add a field.

## Consequences

Small deviation from the PRD snippet.
Adding fields to `AgentRequest` is backward compatible.
