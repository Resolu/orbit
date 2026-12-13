#!/usr/bin/env bash
# Prepare the web assets embedded by the desktop client (prompt 13-01 §5.3).
#
# The desktop shell (Tauri 2, prompt 13-02) embeds a web build at a given
# instant; the Core and the desktop client version independently (SemVer,
# DEC-P10) and stay compatible through the API compatibility ranges (arch. 18).
#
# Output:
#   dist/desktop/web/            copy of ui/dist/
#   dist/desktop/ui-assets.json  UI version, content hash and file inventory
set -euo pipefail
cd "$(dirname "$0")/.."

src="ui/dist"
out="dist/desktop"

if [[ ! -f "${src}/index.html" ]]; then
  echo "${src}/index.html is missing: run scripts/build-ui.sh first" >&2
  exit 1
fi

rm -rf "${out}/web"
mkdir -p "${out}/web"
cp -R "${src}/." "${out}/web/"

python3 - "${out}/web" "${out}/ui-assets.json" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

web = Path(sys.argv[1])
manifest_path = Path(sys.argv[2])
package = json.loads(Path("ui/package.json").read_text(encoding="utf-8"))

digest = hashlib.sha256()
files = []
for path in sorted(p for p in web.rglob("*") if p.is_file()):
    relative = path.relative_to(web).as_posix()
    data = path.read_bytes()
    digest.update(relative.encode("utf-8"))
    digest.update(b"\0")
    digest.update(data)
    files.append(relative)

manifest = {
    "ui_version": package["version"],
    "content_hash": digest.hexdigest(),
    "files": files,
}
manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(f"Desktop assets: {len(files)} files, ui {manifest['ui_version']}, hash {manifest['content_hash']}")
PY

echo "Prepared ${out}/web and ${out}/ui-assets.json"
