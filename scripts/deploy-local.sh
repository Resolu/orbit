#!/usr/bin/env bash
# Local deployment of the Orbit Core + web UI (prompt 13-01 §5.5).
#
# Steps: build the wheel, install it in a dedicated virtualenv, copy the UI
# build into the directory served by the Core (<orbit-home>/web), then start
# the Core with its default configuration.
#
#   scripts/deploy-local.sh              # deploy and start
#   scripts/deploy-local.sh --no-start   # deploy only
#   ORBIT_HOME=/srv/orbit scripts/deploy-local.sh
#
# Updating the UI later only needs replacing <orbit-home>/web and reloading
# the page: index.html is served no-cache and the assets are content-hashed
# (DEC-T15), no Core restart required.
set -euo pipefail
cd "$(dirname "$0")/.."

start=1
if [[ "${1:-}" == "--no-start" ]]; then
  start=0
fi

orbit_home="${ORBIT_HOME:-${HOME}/.orbit}"
web_dir="${ORBIT_WEB_DIR:-${orbit_home}/web}"
venv="dist/deploy/venv"
config_file="${orbit_home}/config/orbit.toml"

read -r orbit_host orbit_port <<<"$(python3 - "${config_file}" <<'PY'
import pathlib
import sys

config_file = pathlib.Path(sys.argv[1])
host = "127.0.0.1"
port = 8420
if config_file.is_file():
    try:
        import tomllib

        data = tomllib.loads(config_file.read_text(encoding="utf-8"))
        server = data.get("server", {}) if isinstance(data, dict) else {}
        if isinstance(server, dict):
            host = str(server.get("host", host))
            port = int(server.get("port", port))
    except Exception:
        pass
print(host, port)
PY
)"
lan_ip="$(python3 - <<'PY'
import socket

s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    s.connect(("8.8.8.8", 80))
    print(s.getsockname()[0])
except Exception:
    print("127.0.0.1")
finally:
    s.close()
PY
)"

echo "Orbit local deploy"
echo "  UI:      http://127.0.0.1:${orbit_port}/"
echo "  Backend: http://127.0.0.1:${orbit_port}/api/core/health"
if [[ "${orbit_host}" == "0.0.0.0" || "${orbit_host}" == "::" ]]; then
  echo "  Network: http://${lan_ip}:${orbit_port}/"
elif [[ "${orbit_host}" != "127.0.0.1" && "${orbit_host}" != "localhost" ]]; then
  echo "  Network: http://${orbit_host}:${orbit_port}/"
else
  echo "  Network: local only (set server.host = \"0.0.0.0\" in ${config_file} to expose on the network)"
fi
echo "  IP:      ${lan_ip}"
echo "  (This script serves the built UI from the Core, not the Vite dev server on :5173.)"
echo

scripts/build-core.sh
# Rebuild the UI when it is missing, stale (any source newer than the last
# build) or explicitly forced: deploying must ship the current code, never a
# leftover ui/dist from an earlier checkout state.
ui_stale=""
if [[ ! -f ui/dist/index.html ]]; then
  ui_stale="missing"
elif [[ -n "$(find ui/src ui/public ui/index.html ui/package.json -newer ui/dist/index.html -print -quit 2>/dev/null)" ]]; then
  ui_stale="older than the sources"
elif [[ "${FORCE_UI_BUILD:-0}" == "1" ]]; then
  ui_stale="forced"
fi
if [[ -n "${ui_stale}" ]]; then
  echo "Rebuilding the UI (${ui_stale})."
  if [[ ! -d ui/node_modules ]]; then
    echo "ui/node_modules is missing: installing UI dependencies"
    npm --prefix ui install
  fi
  scripts/build-ui.sh
else
  echo "UI build is up to date (ui/dist); set FORCE_UI_BUILD=1 to rebuild anyway."
fi

mkdir -p dist/deploy
if [[ ! -x "${venv}/bin/python" ]]; then
  python3 -m venv "${venv}"
fi
"${venv}/bin/python" -m pip install --upgrade pip >/dev/null
sdk_wheel="$(ls -t dist/sdk/*.whl | head -n 1)"
core_wheel="$(ls -t dist/core/*.whl | head -n 1)"
"${venv}/bin/python" -m pip install --force-reinstall "${sdk_wheel}" "${core_wheel}"

mkdir -p "${web_dir}"
find "${web_dir}" -mindepth 1 -delete
cp -R ui/dist/. "${web_dir}/"
echo "Web UI deployed to ${web_dir}"

echo
echo "Open: http://127.0.0.1:${orbit_port}/  (IP: ${lan_ip})"
if [[ "${start}" -eq 1 ]]; then
  export ORBIT_HOME="${orbit_home}"
  echo "Starting Orbit Core (Ctrl+C to stop)..."
  exec "${venv}/bin/orbit" start
fi
