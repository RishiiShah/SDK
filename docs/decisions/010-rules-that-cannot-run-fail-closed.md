# 010: A rule that cannot run escalates instead of crashing

- Status: superseded by 015 (rules moved to the engine rule book, 2026-12-06)
- Date: 2026-12-02

## Context

The benchmark found it: with `warn_mode`, a blocking `insufficient` verdict no longer stops the run, so the answer step's rules ran against evidence that did not exist (an invoice whose amount is NULL) and the rule raised `TypeError`.
That crashed the whole run.
It also answered open question G5.
Messy data produces rules that cannot decide, in enforcing mode too (a rule that indexes a field the document does not have).

## Decision

`Rule.evaluate` catches exceptions from the rule function and returns `Escalate("rule 'name' could not run: ErrorType: message")`.

- The gate treats it like any escalation: no retry (the agent cannot repair evidence), the trace shows outcome `escalate` with that reason, and it reaches the human queue.
- In warn mode it is recorded as `would_block` and the run continues.
- `EngineUnavailableError` inside a rule gives `could not read evidence`, also an escalation.
- Other `EngineError`s (unknown source or rubric, version mismatch) are configuration bugs and still propagate.
- A rule returning the wrong type is still a `TypeError`: that is a programming error in the rule definition.
- Pre-call rules on tool calls follow the same path, so a broken guard refuses the call.

## Alternatives considered

- Let exceptions propagate: honest about bugs, but one NULL in a database takes down an agent run.
- Treat a crash as `Block` and retry: the agent cannot fix missing evidence, so retries only burn model calls.
- Treat a crash as a pass: silently removes the check.

## Consequences

Rule bugs that raise (including typos like a misspelled variable) now show up as escalations whose reason names the rule and the error, rather than stack traces.
Review the escalation queue for repeated `could not run` reasons; they point at rules or data that need work.
