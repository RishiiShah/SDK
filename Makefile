PY ?= .venv/bin/python

.PHONY: setup proto proto-check fmt lint type test check

setup:
	python3 -m venv .venv
	$(PY) -m pip install -q -e ".[dev]"

proto:
	PYTHON=$(PY) scripts/gen_proto.sh

proto-check:
	PYTHON=$(PY) scripts/gen_proto.sh --check

fmt:
	$(PY) -m ruff format src tests
	$(PY) -m ruff check --fix src tests

lint:
	$(PY) -m ruff format --check src tests
	$(PY) -m ruff check src tests

type:
	$(PY) -m mypy src tests

test:
	$(PY) -m pytest

# One command: everything CI would run.
check: proto-check lint type test
