# 004: One trace line per step, retries nested under `attempts`

- Status: superseded by 015 (one record per case, 2026-12-06)
- Date: 2026-12-02

## Context

Requirement 4.1 says one JSON line per step.
Steps can retry, and each attempt has its own output, rule results and evidence reads.

## Decision

One line per step.
The line holds `attempts: [...]` with per-attempt output, action, reason, rule results and evidence reads.
Sufficiency verdict, rubric `id@version`, missing items and timing sit at the top level.
Records are canonical JSON (sorted keys).
`timing_ms` is the only non-deterministic field.

## Alternatives considered

- One line per attempt: simpler flat schema, but a reader must group lines to see a step's outcome.
- Separate files for attempts: harder to audit.

## Consequences

Compliance readers see a step's whole story in one line.
A crash mid-step loses that step's line (lines are written when the step ends).
Revisit if crash-safe partial traces are needed.
