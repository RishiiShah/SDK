# 012: Pause new work on protected writes

- Status: superseded by 015 (protected writes restart as the action hold, 2026-12-06)
- Date: 2026-12-05

## Context

Three external reviews (2026-12-05) found protected writes built beyond the PRD.
Scope: `Step.protected`, `Step.commit`, `Release`, `Requirement.fields`, `examples/protected_refund.py`.
Context supply, the PRD's core, was still missing.

## Decision

- Keep protected-write code and tests as they are.
- No new protected-write features until a design partner asks.
- Do not delete or change protected-write code or tests during the pause.

## Alternatives considered

- Remove the code now: discards verified safety tests; may break callers and examples.
- Keep expanding: more write machinery without demand; pulls effort from context supply.

## Consequences

Protected-write behaviour and regression tests stay supported.
Focus moves to context supply.
Revisit when a design partner brings concrete requirements.
