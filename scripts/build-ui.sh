#!/usr/bin/env bash
# Build the static web UI (prompt 13-01 §5.2).
#
# Output: ui/dist/ (index.html + assets/ with content hashes).
#
# Deployment path: VITE_BASE_PATH (default "/", e.g. "/ui/" behind a prefix).
# Core API location: VITE_API_BASE_URL (default same-origin "/api/core").
# The token pipeline reads documentation/design-system/tokens/tokens.json and
# never modifies it (TOKEN-003); `npm run build` runs the sync check first.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ ! -d ui/node_modules ]]; then
  echo "ui/node_modules is missing: run 'npm --prefix ui install' first" >&2
  exit 1
fi

npm --prefix ui run build
echo "Static UI build:"
find ui/dist -maxdepth 2 -type f | sort
