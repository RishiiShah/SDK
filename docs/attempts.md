# Attempts log

Every failed attempt goes here so we do not repeat it.
Newest first.

### 2026-12-05: uncaught ToolCallRefused crashed the workflow

- **Tried:** a plain-function agent calling a `guard_tool` tool without catching `ToolCallRefused`.
- **Failed:** a refused call raised through `Workflow.run`; the run crashed with no attempt recorded and no escalation.
- **Why:** `ToolCallRefused` lived in `gatework.adapters.functions`; `Workflow._run_step` had no handler for it.
- **Fix / outcome:** moved to `gatework.workflow`, exported from `gatework`, re-export kept in `gatework.adapters.functions`.
  `_run_step` now catches it, records an attempt, and ends the step `escalated`.
  `block` refusals also end `escalated`: no `blocked` run status exists.

## Template

### YYYY-MM-DD: short title

- **Tried:** what we did
- **Failed:** what happened (error, numbers)
- **Why:** root cause
- **Fix / outcome:** what worked instead, or "open"
