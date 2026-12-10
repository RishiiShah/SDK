# Testing

2026-12-10, miss labels: `EscalationQueue.review` and `miss_rate` in `gatework.metrics`; `make check` 111 passed.

Run `make check` before every commit.
It runs proto drift, `ruff format --check`, `ruff check`, `mypy` and `pytest`.
Result on 2026-12-07 (proto v2, rubric calls removed; examples on demo orders): 106 passed, 0 skipped.
Result on 2026-12-07 (phase 4 lane R, adapters + examples): 107 passed, 0 skipped.
Result on 2026-12-08 (final reset acceptance): 107 passed, 0 skipped; both private-repo SDK e2e suites passed.
Current phase evidence: `adapters-rubrics` repo, `docs/phase-acceptance-2026-12-08.md`.
Result on 2026-12-06 (phase 3, one case per request): 106 passed, 0 skipped.

## Setup

`make setup` creates `.venv` with pip (no uv; ADR 002).
`make fmt` formats and fixes lint.

## What skips and why

Real LangGraph tests skip without `langgraph` (dev extra); `tests/adapters/test_langgraph_adapter.py` covers the adapters without it.
gRPC tests bind `127.0.0.1`; a sandbox that blocks it shows `EngineUnavailableError`, not a code bug.

## Where tests live

All tests: `tests/`; framework adapters: `tests/adapters/`.
`tests/test_workflow.py`: the case flow on the scripted `InMemoryEngine` and the fake gRPC server (`tests/fake_engine_server.py`).
`tests/test_case.py`: fact sheet and case result types, gRPC client.
`tests/test_actions.py`, `tests/test_replay.py`, `tests/test_escalation_queue.py`: tool wrapper, replay, queue.
`tests/test_refund_example.py`, `tests/test_refund_integrations.py`: every example, scripted engine; quickstart also over the fake gRPC server.
`tests/test_no_network.py` keeps the SDK off the network, except the engine.

## Examples

`python examples/refund_bot.py` prints `outcome=send` after one retry; with `EU` it prints `outcome=person`.
`python examples/strict_answer.py` prints `outcome=send` and the claims sent.
`python examples/quickstart.py` prints US `outcome=send`, EU `outcome=person`.
Against the adapters-rubrics compose stack (`make e2e ARGS=--keep` there, project `gw-e2e`): `GATEWORK_ENGINE=grpc://127.0.0.1:7500`; 2026-12-07: both cases `send` in watch mode, would be `block` (US `within-window`, EU `no-eu-refunds`).

2026-12-07 completion: `make check` 107 passed; no skips; proto drift, formatting, lint and types passed.
Quickstart now pins demo time; real stack expects US `would_outcome=send`, EU `would_outcome=block`.
CLI fails on unavailable engine; regression failed before fix and passed after fix.
Watch-mode demo action implementation is a local stub; no refund service contacted.
`python examples/tool_calls.py` prints `outcome=send`; the reply quotes the held note.

## Rules

`proto/` is shared with `engine`; change it only with approval, regenerate with `make proto`, never hand-edit `src/gatework/_proto/`.
Cross-language fixture `tests/fixtures/fact_sheet.bin`: Python and the engine's `engine-proto` decode it and re-encode the same bytes; `UPDATE_FIXTURES=1` rewrites it.
Write the test before the behaviour.
End-to-end runs live in the private repos (`make e2e` in the `engine` or `adapters-rubrics` repo).
