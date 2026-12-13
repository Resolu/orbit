#!/usr/bin/env bash
# Build the Orbit Core wheel (prompt 13-01 §5.1).
#
# Output:
#   dist/core/orbit_core-<version>-py3-none-any.whl
#   dist/sdk/orbit_sdk-<version>-py3-none-any.whl
#
# The SDK wheel is built alongside the Core because the Core imports the
# shared IPC layer (`orbit.ipc`) and ships the SDK contract to plugins:
# `orbit-sdk` is a runtime dependency of `orbit-core`, not a development one.
#
# Reproducibility: SOURCE_DATE_EPOCH defaults to the last git commit time so
# two builds of the same tree produce the same archive metadata. No absolute
# path is embedded; dependencies are the versioned ranges of the pyproject
# files (development tools live in the workspace root, never in the wheels).
set -euo pipefail
cd "$(dirname "$0")/.."

core_out="${1:-dist/core}"
sdk_out="${2:-dist/sdk}"
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct 2>/dev/null || echo 0)}"

echo "Building orbit-core wheel into ${core_out} (SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH})"
uv build --package orbit-core --wheel --out-dir "${core_out}"

echo "Building orbit-sdk wheel into ${sdk_out} (runtime dependency of the Core)"
uv build --package orbit-sdk --wheel --out-dir "${sdk_out}"

ls -l "${core_out}" "${sdk_out}"
