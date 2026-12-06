# Testing

Run `make check` before every commit.
It runs proto drift, `ruff format --check`, `ruff check`, `mypy` and `pytest`.
Result on 2026-12-06: 311 passed.

## Setup

`make setup` creates `.venv` with pip (no uv; ADR 002).
`make fmt` formats and fixes lint.

## What skips and why

`inprocess` engine tests skip without the `gatework_engine` wheel; build it with `make wheel` in the private `engine` repo.
Real LangGraph tests skip without `langgraph` (dev extra).
gRPC tests bind `127.0.0.1`; a sandbox that blocks it shows `EngineUnavailableError`, not a code bug.

## Where tests live

All tests: `tests/`; framework adapters: `tests/adapters/`.
`tests/test_engine_contract.py` runs one suite over the `memory`, `grpc` and `inprocess` engines.
`tests/test_no_network.py` keeps the SDK off the network, except the engine.
`tests/test_citations.py` covers the bundle and citation check.

## Examples

`python examples/refund_bot.py` prints `status=completed`; with `EU` it prints `status=escalated`.
`python examples/cited_answer.py` shows one rejected draft, then a cited answer.

## Rules

`proto/` is shared with `engine`; change it only with approval, regenerate with `make proto`, never hand-edit `src/gatework/_proto/`.
Write the test before the behaviour.
End-to-end runs live in the private repos (`make e2e` in the `engine` or `adapters-rubrics` repo).
