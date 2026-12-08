# 005: Fail closed on engine outage; uncertified verdicts are advisory

- Status: accepted; advisory verdicts superseded by 015 (2026-12-06); fail closed still holds; verdict messages removed by 017 (2026-12-07)
- Date: 2026-12-02

## Context

The SDK must never silently pass when it cannot check (K-2 warns that false blocks make teams disable gates, but silent passes defeat the product).
Requirement 3.6 says uncertified rubrics must not block.

## Decision

- `EngineUnavailableError` during a sufficiency check escalates the run (`engine unavailable: ...`); the model is not called.
- `UnknownRubricError` is raised, not converted to `insufficient`: it is a configuration bug.
- An `insufficient` verdict with `blocking=False` is recorded (`advisory: true`) and the run continues.

## Alternatives considered

- Fail open on outage: keeps agents running but silently removes the guarantee.
- Treat unknown rubric as insufficient: hides typos in rubric names.

## Consequences

An engine outage halts gated steps.
Teams can use `warn_mode` while adopting.
Revisit with a configurable `on_engine_unavailable` once design partners ask.
