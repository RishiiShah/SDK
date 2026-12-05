# 013: Context bundle and citation check

Status: accepted (decided by user, 2026-12-05)

## Context

The product's purpose is to lower hallucination in two halves: first give the agent proper context, then check deterministically whether its answer used that context. Three external reviews on 2026-12-05 found that the code had drifted into a gate that checks and blocks but does not supply context as a first-class output. The agent did receive the evidence records, but only as part of the sufficiency verdict, and the output checks covered only typed fields that a rubric names, so free-text replies were not checked at all.

## Decision

- A `Bundle` is built from each sufficiency verdict. Records are numbered `E1`, `E2`, ... in the order the engine returned them, so the same verdict always yields the same ids. Agents receive it as `bundle` (`AgentRequest`, the function adapter and the LangGraph adapter), and `Bundle.render()` gives prompt-ready text that also lists what is missing.
- A step can name a free-text output field with `cite=`. The agent writes placeholders such as `{E1.total}` instead of values, and `check_citations` fills them in from the bundle, so a cited value cannot be misquoted.
- The check is deterministic; no model judges the answer. It flags placeholders that do not resolve, citations of inferred records, and every token outside a placeholder that contains a digit. A failed check takes the existing output path: retry with the reason as feedback, then escalate; warn mode records without enforcing.
- No proto or engine change was needed, because the verdict already carries the evidence values.

## Consequences

- A fact written without digits (a carrier name, a weekday, a status word) is not detected when it is not cited. This limit is documented in `gatework.citations` and pinned by a test.
- The check runs in the public SDK, so its method is visible. The private engine still decides what evidence is fetched and whether it is sufficient.
- `cite=` needs `sufficiency=` on the same step, because the bundle comes from that step's verdict.
- Fuzzy matching of messy identifiers and per-lookup `required`/`helpful` roles were deliberately deferred until design-partner data exists.

## Rejected alternatives

- Agents quote values and tag them (`42.00 [E1.total]`): this catches misquotes but still lets the agent type the value; placeholders remove that failure entirely.
- A second model extracts claims from free text and matches them to evidence: this catches more, but makes the check itself probabilistic, which is the problem the product exists to remove.
