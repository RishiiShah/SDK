# 003: Python 3.10 floor, tested on the machine's newer interpreter

- Status: accepted
- Date: 2026-12-02

## Context

PRD requires Python >= 3.10.
The dev machine runs a newer Python.

## Decision

Declare `requires-python >= 3.10`, configure ruff/mypy for 3.10 targets, avoid newer-only syntax.

## Alternatives considered

- Floor at newest: smaller matrix, excludes users on LTS Pythons.

## Consequences

We only test locally on one version.
Add a CI matrix (3.10 to latest) when a CI service is chosen.
Logged as G1 in `docs/open-questions.md`.
