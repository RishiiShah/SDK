# Attempts log

Every failed attempt goes here so we do not repeat it.
Newest first.

### 2026-12-05: uncaught ToolCallRefused crashed the workflow instead of escalating

- **Tried:** Letting a plain-function agent call a tool wrapped by `guard_tool` without catching `ToolCallRefused` inside the agent callback.
- **Failed:** When a pre-call rule refused the tool call, `guard_tool` raised `ToolCallRefused` and `Workflow.run` let the exception propagate and crash the run without recording an attempt or escalating.
- **Why:** `ToolCallRefused` was defined inside `gatework.adapters.functions` rather than `gatework.workflow`, and `Workflow._run_step` had no handler for a refusal escaping the agent.
- **Fix / outcome:** Moved `ToolCallRefused` to `gatework.workflow`, exported it from `gatework` (while keeping the re-export in `gatework.adapters.functions`), and caught `ToolCallRefused` in `Workflow._run_step` so an uncaught refusal records an attempt and ends the step as `escalated` (both for `escalate` refusals and for `block` refusals that the step cannot retry, because no `blocked` run status exists).

## Template

### YYYY-MM-DD: short title

- **Tried:** what we did
- **Failed:** what happened (error, numbers)
- **Why:** root cause
- **Fix / outcome:** what worked instead, or "open"
