# Open questions

Questions we did not stop to ask. Each has the default we chose so work could continue.
Root-level product questions live in `../docs/open-questions.md` (Project Alpha root).

| # | Question | Default chosen | Date | Status |
| --- | --- | --- | --- | --- |
| G1 | Which CI service and Python matrix? | None yet; `make check` is the CI-equivalent. Tested on one local Python only. | 2026-12-02 | open |
| G2 | Switch to `uv`? | venv + pip for now (ADR 002). | 2026-12-02 | defaulted |
| G3 | PRD says insufficient context can "abstain, fetch or escalate". What does "fetch" do? | Only `abstain` and `escalate` implemented. Fetch needs an engine capability to pull more evidence; not defined in the PRD. | 2026-12-02 | open |
| G4 | The PRD gate has a `stop` action. When should it fire? | Not implemented; no trigger defined. Failures escalate (fail closed). | 2026-12-02 | open |
| G5 | Should a rule that crashes (exception) block, escalate, or propagate? | Propagates the exception (loud failure). E.g. a rule indexing a missing policy raises `TypeError`. | 2026-12-02 | open |
| G6 | In warn mode, should Escalate results also be waived? | Yes: both Block and Escalate are recorded as `would_block` and allowed. Contract failures are never waived. | 2026-12-02 | defaulted |
| G7 | `GrpcEngine` uses an insecure channel and a 5 s default timeout. Secure channel options? | Insecure for local use; `channel=` parameter lets callers supply a secure channel. Revisit with engine auth (E6). | 2026-12-02 | open |
| G8 | Should the SDK retry transient `UNAVAILABLE` errors itself? | No: fail closed and escalate. A retry policy belongs in a later phase. | 2026-12-02 | defaulted |
