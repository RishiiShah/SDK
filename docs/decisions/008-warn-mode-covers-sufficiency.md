# 008: Warn mode also covers blocking sufficiency verdicts

- Status: superseded by 015 (watch mode belongs to the engine, 2026-12-06)
- Date: 2026-12-02

## Context

K-2: false blocks make teams switch gates off.
The gate already waives rule blocks in warn mode (decision 005 and open question G6).
A certified rubric that says `insufficient` is the other way a run gets stopped.

## Decision

With `Workflow(warn_mode=True)`, a blocking `insufficient` verdict is recorded (`would_block: true`, `blocking: true`, `advisory: false`) and the run continues to the model.
Without warn mode it escalates as before (abstain was removed on 2026-12-06).
`advisory` still means only "the rubric is not certified".

## Alternatives considered

- Warn mode for rules only: leaves the most common stop path enforcing during rollout.
- A separate flag for sufficiency: more knobs for the same intent.

## Consequences

Teams can roll out a certified rubric, watch `would_block` in traces, and enforce once the false-block rate is acceptable.
The rate itself is measured by the benchmark (Task 9).
