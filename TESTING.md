# Testing

## Gate
- Setup once: `make setup` (venv + pip; no uv, ADR 002)
- Before commit: `make check` = `proto-check`, `ruff format --check`, `ruff check`, `mypy`, `pytest`
- 2026-12-05: 311 passed
- Format: `make fmt`

## Tests
- Location: `tests/`; adapters in `tests/adapters/`
- Shared engine contract: `tests/test_engine_contract.py` runs `memory`, `grpc`, `inprocess`
- `inprocess` skips without `gatework_engine` wheel; build: `make wheel` in `../engine`
- Real LangGraph tests skip without `langgraph` (dev extra)
- gRPC tests bind `127.0.0.1`; sandbox denial = `EngineUnavailableError`, not a code bug
- No network beyond engine: `tests/test_no_network.py`
- Bundle/citations: `tests/test_citations.py`

## Examples
- `python examples/refund_bot.py` -> `status=completed`; `... EU` -> `escalated`
- `python examples/cited_answer.py`: bundle + citation loop, one rejected draft

## Rules
- `proto/` shared by `engine`; change only with user approval; regenerate `make proto`; never hand-edit `src/gatework/_proto/`
- New behaviour: test first
- Cross-repo end to end: `make e2e` in `../engine` or `../adapters-rubrics`
