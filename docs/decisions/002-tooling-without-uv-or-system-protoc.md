# 002: venv + pip and bundled protoc instead of uv and system protoc

- Status: accepted
- Date: 2026-12-02

## Context

The PRD names `uv`.
On the dev machine `uv`, `protoc`, and `buf` are not installed, and we do not install system tools without approval.

## Decision

- Python: `python -m venv` + `pip install -e ".[dev]"`.
- `pyproject.toml` stays uv-compatible.
- Python stubs: `grpcio-tools` (bundles protoc).
- Rust stubs: `tonic-build` with `protoc-bin-vendored`.

## Alternatives considered

- `uv` + `buf`: better ergonomics, needs installs.
- Homebrew `protobuf`: system dependency, version drift across machines.

## Consequences

No system prerequisites beyond Python and Rust.
Switch to `uv` later by adding a lockfile; no code change.
