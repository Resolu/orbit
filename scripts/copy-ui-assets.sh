#!/usr/bin/env bash
# Copy the prepared web assets into the Tauri frontend directory (13-02 §5.1).
#
# The shared Vue source lives in ui/ only. 13-01 builds it (ui/dist) and
# prepares the desktop payload (dist/desktop/web + ui-assets.json); this
# script only synchronizes that payload into desktop/dist, which
# tauri.conf.json declares as `frontendDist`. No Vue/TS file is copied or
# duplicated.
set -euo pipefail
cd "$(dirname "$0")/.."

src="dist/desktop/web"
manifest="dist/desktop/ui-assets.json"
out="desktop/dist"

if [[ ! -f "${src}/index.html" ]]; then
  echo "${src}/index.html is missing." >&2
  echo "Run scripts/build-ui.sh then scripts/prepare-desktop-assets.sh first." >&2
  exit 1
fi

mkdir -p "${out}"
# Keep the tracked .gitignore placeholder, replace everything else.
find "${out}" -mindepth 1 -maxdepth 1 ! -name '.gitignore' -exec rm -rf {} +
cp -R "${src}/." "${out}/"
if [[ -f "${manifest}" ]]; then
  cp "${manifest}" "${out}/ui-assets.json"
fi

echo "Desktop frontend assets: ${out}/ (from ${src})"
