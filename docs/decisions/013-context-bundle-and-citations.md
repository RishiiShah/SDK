# 013: Context bundle and citation check

- Status: superseded by 015 (fact sheet and strict mode, 2026-12-06)
- Date: 2026-12-05

## Context

Product goal: give the agent proper context first, then check deterministically whether the answer used it.
Reviews (2026-12-05) found the code had become a gate: it checked and blocked, but did not supply context as a first-class output.
Agents saw evidence only inside the sufficiency verdict.
Output checks covered only typed fields a rubric names; free-text replies went unchecked.

## Decision

- Each sufficiency verdict becomes a `Bundle`.
- Records are numbered `E1`, `E2`, ... in engine order; same verdict, same ids.
- Agents receive it as `bundle`: `AgentRequest`, function adapter, LangGraph adapter.
- `Bundle.render()` gives prompt text, including what is missing.
- `cite=` names a free-text output field.
- The agent writes placeholders such as `{E1.total}`; `check_citations` fills in values, so a cited value cannot be misquoted.
- No model judges the answer.
- Flagged: unresolvable placeholders, citations of inferred records, digit-bearing tokens outside placeholders.
- Not flagged: values from the step context (the caller's own identifiers).
- A failed check retries with the reason, then escalates; warn mode records without enforcing.
- No proto or engine change: the verdict already carries the evidence.

## Consequences

- Facts without digits (carrier name, weekday, status word) are not detected when uncited; a test pins this.
- The check verifies a value's source, not its meaning.
- Smoke run 2026-12-05: 5 of 30 cited replies stated the ship date as the arrival date, per the LLM benchmark in the private `adapters-rubrics` repo.
- The check runs in the public SDK, so its method is visible; the private engine still decides what is fetched and whether it is sufficient.
- `cite=` needs `sufficiency=` on the same step.
- Deferred until design-partner data: fuzzy identifier matching, per-lookup `required`/`helpful` roles.

## Alternatives considered

- Quote and tag (`42.00 [E1.total]`): catches misquotes, but the agent still types values.
- Second model extracts claims: catches more, but makes the check probabilistic.
