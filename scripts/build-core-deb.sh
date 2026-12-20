#!/usr/bin/env bash
# Build a Linux .deb package for the Orbit Core (prompt 13-03).
#
# The package installs the `orbit` CLI at a stable path so desktop/shell
# sessions can discover it without exposing a repository venv bin/ on PATH.
#
# Output:
#   dist/packages/orbit-core_<version>_all.deb
#
# The package bundles the orbit-core and orbit-sdk wheels and installs them in
# a package-managed venv on the target machine (postinst). It never touches
# ORBIT_HOME / ~/.orbit or any user data.
#
# Prerequisites: python3 (>= 3.12 on target), dpkg-deb (Debian/Ubuntu build host).
#
# Usage:
#   scripts/build-core-deb.sh            # build the .deb
#   scripts/build-core-deb.sh --check    # validate prerequisites only
set -euo pipefail
cd "$(dirname "$0")/.."

usage() {
  cat <<'USAGE'
Usage: scripts/build-core-deb.sh [--check]

Build a Debian package that installs Orbit Core at a stable path.

Options:
  --check   Validate prerequisites (python3, dpkg-deb, buildable wheels) and
            print the package layout without producing a .deb.
  -h, --help  Show this help.

Prerequisites:
  - python3 (reads core/pyproject.toml version; target needs Python >= 3.12)
  - dpkg-deb (from dpkg / dpkg-dev)
  - uv (used by scripts/build-core.sh to build wheels)

The resulting package installs:
  - /usr/bin/orbit                  stable CLI entrypoint (symlink)
  - /opt/orbit/                     package-managed virtualenv
  - /usr/share/orbit/wheels/        bundled orbit-core/orbit-sdk wheels

User data is never touched: ORBIT_HOME (~/.orbit by default) is not created,
modified, or removed by install/upgrade/removal.
USAGE
}

check_only=0
case "${1:-}" in
  --check) check_only=1 ;;
  -h|--help) usage; exit 0 ;;
  "") ;;
  *) echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
esac

fail_missing() {
  local tool="$1"
  local hint="$2"
  echo "error: ${tool} is required to build the Orbit Core .deb package." >&2
  echo "  ${hint}" >&2
  echo "  This script only builds a Linux package; the Orbit Core itself remains headless and does not require dpkg-deb to run." >&2
  exit 3
}

command -v python3 >/dev/null 2>&1 || fail_missing "python3" "Install Python 3 (>= 3.12) and retry."
command -v dpkg-deb >/dev/null 2>&1 || fail_missing "dpkg-deb" "Install dpkg (Debian/Ubuntu: sudo apt-get install dpkg-dev) and retry."

version="$(python3 - <<'PY'
import pathlib, tomllib
data = tomllib.loads(pathlib.Path('core/pyproject.toml').read_text(encoding='utf-8'))
print(data['project']['version'])
PY
)"

if [[ -z "${version}" ]]; then
  echo "error: could not read version from core/pyproject.toml" >&2
  exit 1
fi

core_wheel="$(ls -t dist/core/orbit_core-"${version}"-*.whl 2>/dev/null | head -n 1 || true)"
sdk_wheel="$(ls -t dist/sdk/orbit_sdk-*.whl 2>/dev/null | head -n 1 || true)"

if [[ "${check_only}" -eq 1 ]]; then
  echo "core-deb check: OK"
  echo "  version: ${version}"
  echo "  python3: $(command -v python3)"
  echo "  dpkg-deb: $(command -v dpkg-deb)"
  if [[ -n "${core_wheel}" && -n "${sdk_wheel}" ]]; then
    echo "  wheels: ${core_wheel}, ${sdk_wheel}"
  else
    echo "  wheels: not present (build will run scripts/build-core.sh)"
  fi
  echo "  output: dist/packages/orbit-core_${version}_all.deb"
  echo "  layout: /usr/bin/orbit -> /opt/orbit/bin/orbit, /opt/orbit venv, /usr/share/orbit/wheels/*.whl"
  exit 0
fi

if [[ -z "${core_wheel}" || -z "${sdk_wheel}" ]]; then
  echo "Wheels missing for version ${version}; building with scripts/build-core.sh"
  scripts/build-core.sh
  core_wheel="$(ls -t dist/core/orbit_core-"${version}"-*.whl 2>/dev/null | head -n 1 || true)"
  sdk_wheel="$(ls -t dist/sdk/orbit_sdk-*.whl 2>/dev/null | head -n 1 || true)"
fi

if [[ -z "${core_wheel}" || ! -f "${core_wheel}" ]]; then
  echo "error: orbit-core wheel for version ${version} not found in dist/core/" >&2
  exit 1
fi
if [[ -z "${sdk_wheel}" || ! -f "${sdk_wheel}" ]]; then
  echo "error: orbit-sdk wheel not found in dist/sdk/" >&2
  exit 1
fi

pkg_name="orbit-core"
arch="all"
work_root="dist/packages/build"
pkg_dir="${work_root}/${pkg_name}_${version}_${arch}"
out_dir="dist/packages"
out_file="${out_dir}/${pkg_name}_${version}_${arch}.deb"

rm -rf "${pkg_dir}"
mkdir -p "${pkg_dir}/DEBIAN" "${pkg_dir}/usr/share/orbit/wheels" "${pkg_dir}/usr/bin" "${out_dir}"

cp "${core_wheel}" "${pkg_dir}/usr/share/orbit/wheels/"
cp "${sdk_wheel}" "${pkg_dir}/usr/share/orbit/wheels/"

# Stable CLI path packaged as a symlink to the venv entrypoint created by postinst.
ln -sfn /opt/orbit/bin/orbit "${pkg_dir}/usr/bin/orbit"

core_wheel_name="$(basename "${core_wheel}")"
sdk_wheel_name="$(basename "${sdk_wheel}")"
installed_size_kb="$(du -sk "${pkg_dir}/usr/share/orbit" | awk '{print $1}')"

cat > "${pkg_dir}/DEBIAN/control" <<CONTROL
Package: ${pkg_name}
Version: ${version}
Section: utils
Priority: optional
Architecture: ${arch}
Depends: python3 (>= 3.12), python3-venv
Maintainer: Orbit Contributors <orbit@localhost>
Installed-Size: ${installed_size_kb}
Description: Orbit Core - generic Python plugin-management core
 Orbit Core is a headless Python core for plugin lifecycle, permissions,
 storage, events, HTTP API, MCP, tools, monitoring and UI bridge.
 This package installs the 'orbit' CLI at /usr/bin/orbit using a
 package-managed virtualenv under /opt/orbit. It does not create or remove
 user data in ORBIT_HOME (~/.orbit by default).
CONTROL

cat > "${pkg_dir}/DEBIAN/postinst" <<'POSTINST'
#!/usr/bin/env bash
set -e

case "${1:-configure}" in
  configure|abort-upgrade|abort-remove|abort-deconfigure) ;;
  *) exit 0 ;;
esac

if ! command -v python3 >/dev/null 2>&1; then
  echo "orbit-core: python3 is required (Python >= 3.12)." >&2
  exit 1
fi

python3 - <<'PY'
import sys
if sys.version_info < (3, 12):
    raise SystemExit(f"orbit-core: Python >= 3.12 is required, found {sys.version.split()[0]}")
PY

VENV_DIR="/opt/orbit"
WHEELS_DIR="/usr/share/orbit/wheels"

if [ ! -x "${VENV_DIR}/bin/python" ]; then
  python3 -m venv "${VENV_DIR}"
fi

# Install bundled wheels (SDK first is harmless; pip resolves local files).
"${VENV_DIR}/bin/python" -m pip install --upgrade --force-reinstall --disable-pip-version-check \
  "${WHEELS_DIR}"/orbit_sdk-*.whl "${WHEELS_DIR}"/orbit_core-*.whl >/dev/null

ln -sfn "${VENV_DIR}/bin/orbit" /usr/bin/orbit

# Never touch ORBIT_HOME / ~/.orbit: user config, logs, plugins and data are
# owned by the user and survive package upgrades/removal.
echo "orbit-core: installed. Run 'orbit --help'. User data in ORBIT_HOME (~/.orbit) was not modified."
POSTINST

cat > "${pkg_dir}/DEBIAN/prerm" <<'PRERM'
#!/usr/bin/env bash
set -e

case "${1:-remove}" in
  remove|upgrade|deconfigure|failed-upgrade) ;;
  *) exit 0 ;;
esac

# Remove only the package-managed CLI symlink. Do not stop user-managed Core
# services here (no systemd unit is installed by this package) and never touch
# ORBIT_HOME / ~/.orbit.
if [ -L /usr/bin/orbit ]; then
  target="$(readlink -f /usr/bin/orbit || true)"
  case "${target}" in
    /opt/orbit/bin/orbit|/opt/orbit/*) rm -f /usr/bin/orbit ;;
    *) echo "orbit-core: leaving /usr/bin/orbit (not managed by this package)" >&2 ;;
  esac
fi
PRERM

cat > "${pkg_dir}/DEBIAN/postrm" <<'POSTRM'
#!/usr/bin/env bash
set -e

case "${1:-remove}" in
  remove|purge|upgrade|disappear|abort-install|abort-upgrade|failed-upgrade) ;;
  *) exit 0 ;;
esac

# Remove only package-managed runtime files. Never remove ORBIT_HOME (~/.orbit),
# config, logs, plugins, or any user data.
if [ "${1:-}" = "remove" ] || [ "${1:-}" = "purge" ]; then
  rm -rf /opt/orbit
  rm -rf /usr/share/orbit
  # /usr/bin/orbit is removed by prerm; remove stale symlink only if it still
  # points into /opt/orbit.
  if [ -L /usr/bin/orbit ]; then
    target="$(readlink -f /usr/bin/orbit || true)"
    case "${target}" in
      /opt/orbit/bin/orbit|/opt/orbit/*) rm -f /usr/bin/orbit ;;
    esac
  fi
fi

if [ "${1:-}" = "purge" ]; then
  echo "orbit-core: package files removed. User data in ORBIT_HOME (~/.orbit) was not removed."
fi
POSTRM

chmod 0755 "${pkg_dir}/DEBIAN/postinst" "${pkg_dir}/DEBIAN/prerm" "${pkg_dir}/DEBIAN/postrm"

# Build the package. --root-owner-group normalizes ownership metadata.
dpkg-deb --build --root-owner-group "${pkg_dir}" "${out_file}" >/dev/null

echo "Built ${out_file}"
echo "Contents:"
dpkg-deb --contents "${out_file}"
