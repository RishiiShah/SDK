# Open questions

Questions we did not stop to ask.
Each has the default we chose so work could continue.

| # | Question | Default chosen | Date | Status |
| --- | --- | --- | --- | --- |
| G1 | Which CI service and Python matrix? | None yet; `make check` is the CI-equivalent. Tested on one local Python only. | 2026-12-02 | open |
| G2 | Switch to `uv`? | venv + pip for now (ADR 002). | 2026-12-02 | defaulted |
| G3 | PRD says insufficient context can "abstain, fetch or escalate". What does "fetch" do? | Only `escalate` implemented: insufficient key facts go to a person. `abstain` removed 2026-12-06. Fetch needs an engine capability to pull more evidence; not defined in the PRD. | 2026-12-02 | open |
| G4 | The PRD gate has a `stop` action. When should it fire? | Not implemented; no trigger defined. Failures escalate (fail closed). | 2026-12-02 | open |
| G5 | Should a rule that crashes (exception) block, escalate, or propagate? | Escalate with the rule name and error; configuration errors still propagate (ADR 010). Found by the benchmark. | 2026-12-02 | obsolete (rules moved to the engine, ADR 015) |
| G6 | In warn mode, should Escalate results also be waived? | Yes: both Block and Escalate are recorded as `would_block` and allowed. Contract failures are never waived. | 2026-12-02 | obsolete (watch mode is the engine's, ADR 015) |
| G7 | `GrpcEngine` uses an insecure channel and a 5 s default timeout. Secure channel options? | Insecure for local use; `channel=` parameter lets callers supply a secure channel. Revisit with engine auth (E6). | 2026-12-02 | open |
| G8 | Should the SDK retry transient `UNAVAILABLE` errors itself? | No: fail closed and escalate. A retry policy belongs in a later phase. | 2026-12-02 | defaulted |
| G9 | `Workflow.run` is synchronous; async agents are rejected by `agent_from_function`. Do customers need an async workflow? | Not for the MVP; wrap with `asyncio.run`. | 2026-12-02 | open |
| G10 | The escalation queue has no acknowledgement or resolution state. | Reviewers use their own system; items are append-only. Revisit with the first customer's workflow. | 2026-12-02 | resolved 2026-12-06: `resolve()` records approve or overrule (ADR 015) |
| G11 | `guard_tool` raises `ToolCallRefused`. Agent frameworks differ in how they surface tool errors to the model (some swallow exceptions). | Raise by default; an escalate refusal also escalates the step, so a swallowed exception still ends in a human queue. | 2026-12-02 | obsolete (`guard_tool` removed; actions are held, ADR 015) |
| G12 | A telemetry exporter failure only warns. Should strict deployments be able to fail the run? | No for MVP; the JSONL record is the audit trail. | 2026-12-02 | defaulted |
| G13 | OpenAI Agents SDK and MCP adapters (PRD R10 lists them) are deferred; requirement met with plain functions plus LangGraph. | Deferred per the agreed scope. | 2026-12-02 | defaulted |
| G14 | A held action returns no result. Agents that need it to continue? | Agent gets "held until checked" and must finish without it. LangGraph tool nodes not checked. | 2026-12-06 | resolved 2026-12-07: structured held result; OpenAI-style loop and LangGraph `ToolCallNode` tested (ADR 016) |
| G15 | Should a person's overrule of a watch-mode would-flag (a case that was sent) be recordable? | No: `resolve()` only takes queued cases. | 2026-12-06 | resolved 2026-12-07: watch flags queued as `watch` items; `counts()` gives false alarms (ADR 016) |
