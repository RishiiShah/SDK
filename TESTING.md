# Testing

Run `make check` before every commit.
It runs proto drift, `ruff format --check`, `ruff check`, `mypy` and `pytest`.
Result on 2026-12-06 (phase 3, one case per request): 106 passed, 0 skipped.

## Setup

`make setup` creates `.venv` with pip (no uv; ADR 002).
`make fmt` formats and fixes lint.

## What skips and why

`inprocess` engine tests skip without the `gatework_engine` wheel; build it with `make wheel` in the private `engine` repo.
Real LangGraph tests skip without `langgraph` (dev extra).
gRPC tests bind `127.0.0.1`; a sandbox that blocks it shows `EngineUnavailableError`, not a code bug.

## Where tests live

All tests: `tests/`; framework adapters: `tests/adapters/`.
`tests/test_workflow.py`: the case flow on the scripted `InMemoryEngine` and the fake gRPC server (`tests/fake_engine_server.py`).
`tests/test_case.py`: fact sheet and case result types, gRPC client.
`tests/test_actions.py`, `tests/test_replay.py`, `tests/test_escalation_queue.py`: tool wrapper, replay, queue.
`tests/test_engine_contract.py`: old rubric calls, `inprocess` engine only, until phase 4.
`tests/test_no_network.py` keeps the SDK off the network, except the engine.

## Examples

`python examples/refund_bot.py` prints `outcome=send` after one retry; with `EU` it prints `outcome=person`.
`python examples/strict_answer.py` prints `outcome=send` and the claims sent.

## Rules

`proto/` is shared with `engine`; change it only with approval, regenerate with `make proto`, never hand-edit `src/gatework/_proto/`.
Write the test before the behaviour.
End-to-end runs live in the private repos (`make e2e` in the `engine` or `adapters-rubrics` repo).
