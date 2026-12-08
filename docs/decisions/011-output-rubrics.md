# 011: Output checks can live in the rubric (`output_rubric`)

- Status: superseded by 015 (the engine case check replaces output rubrics, 2026-12-06); `EvaluateOutput` removed from the proto by 017 (2026-12-07)
- Date: 2026-12-02

## Context

"What success looks like" for an answer was only expressible as Python rules in the integrator's code.
For company-specific, centrally certified policy (the split deployment in engine ADR 008), the answer checks belong in the same reviewed, versioned rubric as the sufficiency requirements.

## Decision

- Rubrics may declare `outputs: [{check, on_fail: block|escalate, reason}]`.
- Checks are CEL over `output` (the step output) and `evidence` (records keyed by source, the same ones the sufficiency check fetched).
- New RPC `EvaluateOutput` (additive in proto v1) returns pass, block or escalate with the failing check and its reason.
- Missing evidence and checks that cannot run escalate; they never pass.
- `Workflow.step(..., output_rubric="refund-rubric")` calls it after the contract and Python rules pass.
- Block retries with the rubric's reason (then escalates when retries are exhausted); escalate escalates; uncertified rubrics and warn mode record (`would_block`) without enforcing; an engine outage escalates.
- The trace records `output_check` per attempt.
- All three engines implement it and share one contract suite.
- The in-memory engine evaluates a strict CEL subset (`engines/mini_cel.py`: comparisons, `&&`, `||`, `!`, `in`, field and `['key']` access, literals); anything else is an error, so a test can never pass a check the real engine would reject.

## Alternatives considered

- Keep answer checks in Python only: works, but every customer's definition of correct would live in their code, outside review and versioning.
- Evaluate output checks in the SDK: would need CEL in Python and would re-fetch evidence outside the engine.

## Consequences

Python rules stay for logic CEL cannot express.
Output checks cost one more round trip per answer step (it fetches the evidence again; caching sources helps).
