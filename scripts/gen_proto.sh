#!/usr/bin/env bash
# Regenerate Python stubs from proto/. Use --check to fail when committed stubs drift.
set -euo pipefail
cd "$(dirname "$0")/.."

OUT=src/gatework/_proto
PY="${PYTHON:-python3}"

gen() {
  local dest="$1"
  mkdir -p "$dest"
  "$PY" -m grpc_tools.protoc -Iproto \
    --python_out="$dest" --grpc_python_out="$dest" --pyi_out="$dest" \
    proto/gatework/v1/engine.proto
  # grpc_tools emits absolute imports (`from gatework.v1 import ...`); make them package-relative.
  sed -i.bak 's/^from gatework\.v1 import/from gatework._proto.gatework.v1 import/' \
    "$dest/gatework/v1/engine_pb2_grpc.py"
  rm -f "$dest/gatework/v1/engine_pb2_grpc.py.bak"
  find "$dest" -type d -exec touch {}/__init__.py \;
}

if [[ "${1:-}" == "--check" ]]; then
  tmp="$(mktemp -d)"
  gen "$tmp"
  if ! diff -r -x '__pycache__' "$tmp" "$OUT" >/dev/null; then
    echo "Proto stubs are out of date. Run scripts/gen_proto.sh" >&2
    diff -r -x '__pycache__' "$tmp" "$OUT" | head -20 >&2 || true
    exit 1
  fi
  echo "proto stubs up to date"
else
  rm -rf "$OUT"
  gen "$OUT"
  echo "generated $OUT"
fi
