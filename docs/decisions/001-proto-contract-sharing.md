# 001: Share protobuf contracts by path dependency

- Status: accepted; proto is at api_version "2" since 2026-12-07 (017)
- Date: 2026-12-02

## Context

Contracts live in `gatework/proto` (public).
The private `engine` and `adapters-rubrics` repos must implement them.
Three repos are built in parallel, so contracts change often.

## Decision

Private repos reference this repo's `proto/` by relative path during development.
Move to pinned git or registry dependencies once the contract settles.

## Alternatives considered

- Git submodule: pinned, but every contract change needs a commit and push before other repos see it.
- Pinned git dependency: same friction, better for release.
- Copy the file: drifts silently.

## Consequences

Fast iteration.
Repos must be cloned as siblings.
A drift check (`scripts/gen_proto.sh --check`) guards generated Python stubs.
Revisit before first external release.
