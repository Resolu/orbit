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

scripts/build-core.sh
if [[ ! -f ui/dist/index.html ]]; then
  scripts/build-ui.sh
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

if [[ "${start}" -eq 1 ]]; then
  export ORBIT_HOME="${orbit_home}"
  exec "${venv}/bin/orbit" start
fi
