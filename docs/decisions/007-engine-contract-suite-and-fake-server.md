# 007: Shared engine contract suite, tested against a Python fake server

- Status: accepted; contract suite now covers the in-process engine only, the fake server serves the case calls (015, 2026-12-06)
- Date: 2026-12-02

## Context

Requirement 7.2: in-memory and gRPC engines must behave the same.
The SDK is public and must not depend on the private Rust engine, so its tests cannot launch it.

## Decision

- `tests/test_engine_contract.py` runs the same assertions against `InMemoryEngine` and `GrpcEngine`.
- `GrpcEngine` talks over a real gRPC channel to `tests/fake_engine_server.py`, a Python servicer backed by `InMemoryEngine`.
- The real Rust engine is checked by `refund_bot_e2e.py` in the private `engine` repo, which runs the SDK's refund-bot against `engine serve` (private repo depends on public SDK, the allowed direction).
- Unknown sources raise `UnknownSourceError` in both engines.
- A rubric that references an unregistered source reports `source unavailable` as a missing item.
- Client safety defaults: unreachable engine raises `EngineUnavailableError`; unspecified verdict status raises `EngineError`; unspecified provenance maps to `inferred`.

## Alternatives considered

- Launch the Rust binary from SDK tests: breaks "SDK never depends on private repos" and needs a toolchain to run SDK tests.
- Mock the stub with `unittest.mock`: skips serialization and channel behaviour.

## Consequences

Three implementations of the contract exist (Rust engine, Python fake, in-memory).
Drift is possible; the e2e run is the backstop.
Revisit by generating the fake from shared golden cases if drift appears.
