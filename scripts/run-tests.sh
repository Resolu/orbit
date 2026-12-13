#!/usr/bin/env bash
# Orbit local CI — the single documented command of the test suite
# (prompt 12-02). The full suite is the default; the fast profile keeps the
# developer loop short by excluding the real-process E2E tests.
#
#   scripts/run-tests.sh            # full suite (pytest, coverage on orbit.*)
#   scripts/run-tests.sh fast       # unit + integration only (no e2e/slow)
#   scripts/run-tests.sh lint       # ruff (lint + format) and mypy
#   scripts/run-tests.sh ui         # frontend Vitest suite
#   scripts/run-tests.sh all        # lint + full Python suite + UI
#
# Coverage is measured by pytest-cov on the public `orbit` package (the
# `--cov=orbit` of pyproject.toml addopts); the per-component objectives are
# documented in prompts/reports/12-02-test-suite-report.md.
set -euo pipefail
cd "$(dirname "$0")/.."

profile="${1:-full}"

case "$profile" in
  full)
    uv run pytest
    ;;
  fast)
    uv run pytest -m "not e2e and not slow"
    ;;
  lint)
    uv run ruff check core/src sdk/src tests
    uv run ruff format --check core/src sdk/src tests
    uv run mypy
    ;;
  ui)
    (cd ui && npm run test)
    ;;
  all)
    "$0" lint
    "$0" full
    "$0" ui
    ;;
  *)
    echo "unknown profile: $profile (expected: full | fast | lint | ui | all)" >&2
    exit 2
    ;;
esac
