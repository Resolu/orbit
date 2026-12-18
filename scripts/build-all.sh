#!/usr/bin/env bash
# Build every Orbit artifact (prompt 13-01 §5.5).
#
#   build:core         -> dist/core/<wheel>
#   build:ui           -> ui/dist/
#   build:desktop-prep -> dist/desktop/web + dist/desktop/ui-assets.json
#
# The desktop binary itself (Tauri/Rust) belongs to prompt 13-02 and is not
# built here: Rust is optional and never required by the Core (headless P4).
set -euo pipefail
cd "$(dirname "$0")/.."

scripts/build-core.sh
scripts/build-ui.sh
scripts/prepare-desktop-assets.sh
