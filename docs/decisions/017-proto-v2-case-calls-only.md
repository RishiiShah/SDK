# 017: Proto v2: case calls only

- Status: accepted (phase 4 lane V, 2026-12-07)
- Date: 2026-12-07

## Context

- Since 015 the SDK calls only `BuildFactSheet` and `CheckCase`.
- The proto still carried the v1 rubric calls and their messages.
- Engine and adapters-rubrics kept rubric code alive only to serve them.

## Decision

- Removed RPCs: `CheckSufficiency`, `EvaluateOutput`, `GetEvidence`, `Exists`.
- Removed messages: `VerdictStatus`, `ReadMode`, `Verification`, `Normalization`, `Evidence`, `Verdict`, `CheckRequest`, `EvidenceRequest`, `EvidenceReply`, `ExistsReply`, `EvaluateRequest`, `Decision`, `OutputVerdict`.
- Kept: `Provenance`, `MissingItem`, every fact-sheet and case-check message; field numbers unchanged.
- `API_VERSION` = `"2"` (SDK, fake server, engine, `/health`).
- Engine refuses a request with another api_version (`FAILED_PRECONDITION`).
- Cross-language fixture: `tests/fixtures/fact_sheet.bin` replaces `verdict.bin`; Python and Rust both decode it and re-encode the same bytes.

## Consequences

- An SDK at api_version "1" gets `FAILED_PRECONDITION` from a v2 engine; upgrade both together.
- Case messages are byte-compatible with v1 senders; only the version string changes.
- Rubrics are gone from engine and adapters-rubrics (same date).
