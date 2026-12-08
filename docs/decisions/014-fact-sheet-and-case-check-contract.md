# 014: Fact sheet and case check contract

- Status: accepted (phase 1 contract, 2026-12-06); the only engine calls since proto v2 (017, 2026-12-07)
- Date: 2026-12-06

## Context

The product definition of 2026-12-06 replaces rubrics with two files: a data map, which says what each field means and how records link, and a rule book, which states one workflow's policy as plain checks.
Each request now runs as one case. The engine first builds a fact sheet for the agent. After the agent answers, the engine checks the reply and the held actions in one call and decides what happens once.
The existing calls (`CheckSufficiency`, `EvaluateOutput`, `GetEvidence`, `Exists`) cannot carry this. They judge typed fields against a rubric, have no per-item results, and do not record the data map and rule book versions that a replay needs.

## Decision

- Add two calls to the `Engine` service: `BuildFactSheet(FactSheetRequest) returns (FactSheet)` and `CheckCase(CaseCheckRequest) returns (CaseResult)`.
- The change is additive. No existing message, field or field number changes, so `api_version` stays "1" and `tests/fixtures/verdict.bin` is unchanged.
- The old calls stay until phase 4 of the reset plan, when the SDK no longer uses them. Nothing is superseded yet.
- Facts are numbered "F1", "F2", ... in a stable order: required facts in the rule book's order, then linked records, then derived facts. The same inputs give the same numbers.
- The fact sheet reuses `MissingItem` for what is missing and `Provenance` for each fact.
- The engine seals each fact sheet with an HMAC over the sheet with the `seal` field empty, written as lowercase hex. `CheckCase` rejects a sheet whose seal does not match, so a caller cannot change the facts the reply is checked against.
- `as_of_unix_ms` set to 0 means the engine uses its own clock. A replay sets it to the recorded time.
- Replay needs no separate call: send the recorded fact sheet and request to `CheckCase` again and the result is the same.
- Every new enum has 0 as its unspecified value. An unset item status is never read as ok, and an unset outcome is never read as send.
- Item spans (`span_start`, `span_end`) count Unicode code points into `reply_text`, end exclusive, so they slice a Python string directly. Both are 0 when an item, such as an action, has no place in the reply.
- `CaseResult` carries both `outcome` and `would_outcome`. In watch mode the outcome lets the work through and `would_outcome` records what enforcement would have done.

## Alternatives considered

- Extend `CheckRequest` and `EvaluateRequest`: keeps fewer calls, but mixes rubric fields with data map and rule book fields and would change what old engines accept.
- A separate replay call: adds a code path that could drift from the live check. Sending the recorded sheet again uses the same path.
- Seal as raw bytes: smaller on the wire, but hex text is easier to log and compare in recorded cases.

## Consequences

- The Rust engine must implement the two new methods on its generated `Engine` trait before `engine-service` compiles again.
- The Rust engine must count span offsets in code points, not bytes.
- Until phase 4 the contract carries two models side by side, which makes the proto longer.
