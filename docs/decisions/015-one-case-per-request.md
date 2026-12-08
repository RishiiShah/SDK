# 015: One case per request, decided by the engine

- Status: accepted (phase 3, 2026-12-06); held result, watch queue and `InProcessEngine` removal changed by 016 (2026-12-07); v1 rubric calls removed from the proto by 017 (2026-12-07); insufficient+watch superseded 2026-12-08 (Step 2 hard line)
- Date: 2026-12-06

## Context

`projectalpha.md` moves every check into the engine: the SDK wraps tool calls, sends the reply and actions to the engine, and acts on its decision.
The step workflow ran Python rules, output rubrics, citations and sufficiency checks in the SDK.
ADR 014 added `BuildFactSheet` and `CheckCase` to the contract.

## Decision

- `Workflow(name, engine=, rule_book=, tools=)` runs one case per `run()` call.
- Flow: `build_fact_sheet`, agent, `check_case`, act on the outcome.
- The SDK never re-decides. SEND runs held actions and returns the reply. RETRY reruns the agent with the engine's reasons, attempt + 1. BLOCK and PERSON go to the queue; BLOCK is never retried.
- Insufficient sheet: the SDK asks `check_case` with an empty reply before the agent runs. PERSON stops the case there. Watch mode does **not** override this (engine `decide`: watch applies only when the sheet is sufficient). The agent never runs; the queue gets `person`, not `watch`.
- Engine unreachable or any engine error, at any step: held actions never run; the case goes to a person.
- Agent error or a reply that is not text or `Reply`: a person.
- More than 10 attempts: a person. Safety stop only; the engine enforces `max_retries`.
- Tools are declared as `lookup` (runs, recorded with args and result) or `action` (held, recorded with id `A1`, `A2`, ...; the agent gets a "held until checked" result).
- Held actions run after SEND in order. A failure stops the rest, is never retried, and sends the case to a person. Each run action is a `Release` with `operation_id` = `<case_id>:<action id>`.
- Strict mode: the agent returns `Reply(text, claims)`; `claim(sheet, "F1")` ties a claim to a fact. Unknown fact ids go to the engine, which judges them.
- Record: one JSON line per case. Sheet and results are stored as proto JSON, so the sheet rebuilds byte for byte with its seal.
- `replay()` sends a record's sheet and each check's inputs to an engine and reports any result that differs.
- Queue: `escalation` lines for BLOCK and PERSON; `resolve(case, "approve" | "overrule", by=)` appends a `resolution` line. Overrule = false alarm.
- Removed: `rules.py`, `gate.py`, `contract.py`, `citations.py`, `bundle.py`, `engines/mini_cel.py`, `RecordingEngine`, `StrictEngineClient`, the old rubric calls on `GrpcEngine` and `InMemoryEngine`.
- Kept until phase 4: the old RPCs in the proto, `InProcessEngine` and the rubric-era types it uses.

## Alternatives considered

- An SDK watch flag: duplicates the engine's per-workflow setting and can disagree with it.
- Insufficient sheet always goes to a person: chosen 2026-12-08; watch mode still logs-only for post-sheet reply/action/rule failures.
- Pass the tool's result back for held actions: impossible; the action has not run.
- Store the sheet as dataclass JSON: needs hand-written rebuild code that could drift from the proto.

## Consequences

- Agents that need a held action's result to continue cannot finish in one attempt (reset plan risk 2).
- One extra `CheckCase` call per insufficient sheet.
- Sibling e2e scripts that use the step workflow or old client calls break until they move to the case flow: `engine/tests/e2e/refund_bot_e2e.py`, `adapters-rubrics/tests/e2e/e2e.py`, `adapters-rubrics/bench/agent/arms.py`, `adapters-rubrics/bench/agent/run.py`.
