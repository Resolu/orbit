# BUILD — building and deploying Orbit

Reference documentation lives in `documentation/` (read-only). This file
describes the concrete build and local deployment commands implemented by
prompt 13-01; it complements `documentation/technology/09-build-and-deployment.md`.

## Artifacts

| Artifact | Source | Output | Version |
|---|---|---|---|
| Core wheel | `core/` (`orbit-core`) | `dist/core/orbit_core-<version>-py3-none-any.whl` | `core/pyproject.toml` |
| SDK wheel | `sdk/` (`orbit-sdk`) | `dist/sdk/orbit_sdk-<version>-py3-none-any.whl` | `sdk/pyproject.toml` |
| Web UI | `ui/` (Vue 3 + Vite) | `ui/dist/` (`index.html` + hashed `assets/`) | `ui/package.json` |
| Desktop assets | `ui/dist/` | `dist/desktop/web/` + `dist/desktop/ui-assets.json` | independent (SemVer) |
| Desktop client | `desktop/` (Tauri 2 shell) | platform installers | independent (SemVer) |

The desktop client is optional and built separately: see
[`docs/DESKTOP.md`](docs/DESKTOP.md). The Core never depends on it.

`orbit-sdk` is a **runtime** dependency of `orbit-core`: the Core imports the
shared IPC layer (`orbit.ipc`) and ships the SDK contract to plugins. Both
wheels are therefore built together; the SDK is not a development dependency.

## Prerequisites

| Tool | Why |
|---|---|
| Python ≥ 3.12 | Core and SDK (`requires-python`) |
| `uv` | Workspace, wheel builds, tests |
| Node.js ≥ 20 + `npm` | Web UI build and tests (`pnpm` also works) |
| Rust (optional) | Desktop client only (prompt 13-02); never required by the Core |

The Core is headless: building or running it never requires a display, the
desktop client or Rust.

## Build commands

```bash
scripts/build-core.sh          # Core + SDK wheels (dist/core, dist/sdk)
scripts/build-ui.sh            # static UI (ui/dist)
scripts/prepare-desktop-assets.sh  # embedded desktop assets + manifest
scripts/build-all.sh           # all three
```

Reproducibility: `scripts/build-core.sh` sets `SOURCE_DATE_EPOCH` to the last
git commit time when it is not already set; no absolute path is embedded and
dependencies are versioned ranges from the `pyproject.toml` files.

The UI build first runs the design-system token synchronization check
(`ui/scripts/verify-tokens.mjs`): it **reads**
`documentation/design-system/tokens/tokens.json` and never modifies it
(TOKEN-003). A token mismatch fails the build.

## Local deployment

```bash
scripts/deploy-local.sh              # build, install in dist/deploy/venv, start
scripts/deploy-local.sh --no-start   # deploy only
ORBIT_HOME=/srv/orbit scripts/deploy-local.sh
```

It builds the wheels, installs them in a dedicated virtualenv
(`dist/deploy/venv`), copies `ui/dist/` into the directory served by the Core
(`<orbit-home>/web` by default), then runs `orbit start` with the default
configuration.

Once the UI is open in a browser, paste the loopback token in **Settings >
Connection**: the Core refuses every administration request without it
(API-AUTH-001). The token is the content of
`<orbit-home>/state/loopback-token` (mode 0600, readable by your user only),
for example `cat "$ORBIT_HOME/state/loopback-token"` (default
`~/.orbit/state/loopback-token`). It is kept in the browser’s `localStorage`
and sent by the HTTP and WebSocket clients; it is never embedded in the page
served by the Core. The `Vite` dev server does not need this step: its proxy
injects the token from the same file (`VITE_CORE_TOKEN_FILE`).

### Serving the UI from the Core

The Core serves the web build at `/` and `/ui/` (DEC-T04); the API keeps
`/api/*` and its JSON error contract. Behaviour (DEC-T15):

- `index.html`: `Cache-Control: no-cache` + strong `ETag`;
- content-hashed assets (`assets/index-<hash>.js`): `Cache-Control: public,
  max-age=31536000, immutable`;
- other files: `no-cache`;
- every response carries a restrictive CSP (`default-src 'self'`,
  `script-src 'self'`, no framing) and `X-Content-Type-Options: nosniff`;
- unknown non-asset paths fall back to `index.html` for the SPA router;
- files are resolved inside the dedicated directory only: `..` segments,
  absolute paths and symlinks escaping it are refused.

### Updating the UI

Replace the served directory, then reload the page:

```bash
scripts/build-ui.sh
rm -rf "$ORBIT_HOME/web"/* && cp -R ui/dist/. "$ORBIT_HOME/web/"
```

No Core restart is needed: `index.html` is revalidated on every request and
the new hashed assets are immutable under new names. The Core logs the UI
content-hash change.

## Configuration variables

| Variable | Default | Effect |
|---|---|---|
| `ORBIT_HOME` | `~/.orbit` (`%APPDATA%\orbit` on Windows) | Orbit home |
| `ORBIT_PLUGINS_DIR` | `<ORBIT_HOME>/plugins` | Plugins directory |
| `ORBIT_WEB_DIR` | `<ORBIT_HOME>/web` | Web UI directory served by the Core |
| `VITE_BASE_PATH` | `/` | UI deployment prefix (e.g. `/ui/`) |
| `VITE_API_BASE_URL` | `/api/core` | Core API base used by the UI (HTTP + events WebSocket) |
| `VITE_CORE_API_TARGET` | `http://127.0.0.1:8420` | Vite dev-server proxy target |
| `VITE_CORE_TOKEN_FILE` | `<ORBIT_HOME>/state/loopback-token` | Loopback token injected by the dev proxy |

`ORBIT_WEB_DIR` is read at Core startup. `VITE_*` variables are read at UI
build time (they are compiled into the bundle).

## Tests and checks

```bash
make test                 # ruff + mypy + full pytest suite
scripts/run-tests.sh       # full Python suite (coverage)
scripts/run-tests.sh fast  # unit + integration, no e2e/slow
scripts/run-tests.sh ui    # Vitest suite
(cd ui && npm run typecheck && npm run lint)
```

Build-level checks performed by hand (prompt 13-01): the Core wheel is built,
installed in a temporary virtualenv (with the SDK wheel) and its CLI/imports
are exercised; `npm run build` produces a working `ui/dist/`.

## Core Linux package (`.deb`)

Prompt 13-03 adds a minimal Debian/Ubuntu package that installs the `orbit`
CLI at a stable path. It bundles the built `orbit-core` and `orbit-sdk` wheels
and installs them in a package-managed virtualenv on the target machine.

```bash
scripts/build-core-deb.sh --check   # validate prerequisites / show layout
scripts/build-core.sh               # optional; build-core-deb.sh runs it if wheels are missing
scripts/build-core-deb.sh           # -> dist/packages/orbit-core_<version>_all.deb
```

Prerequisites: `python3`, `dpkg-deb` (Debian/Ubuntu: `dpkg-dev`), and `uv`
for wheel builds. The script exits with code `3` and a clear message when a
required packaging tool is missing.

Install / upgrade / remove:

```bash
sudo dpkg -i dist/packages/orbit-core_0.1.0_all.deb
sudo apt-get -f install   # if Python/venv dependencies are missing
sudo dpkg -r orbit-core   # remove package-managed files only
```

Package layout (stable CLI paths):

- `/usr/bin/orbit` — stable CLI entrypoint (symlink)
- `/opt/orbit/bin/orbit` — real venv entrypoint
- `/opt/orbit/` — package-managed virtualenv created/updated by `postinst`
- `/usr/share/orbit/wheels/` — bundled wheels used by `postinst`

The package does **not** install a systemd/launchd service. It never creates,
modifies, or removes `ORBIT_HOME` (`~/.orbit` by default), configuration,
logs, plugins, or user data. Removal deletes only package-managed files under
`/opt/orbit`, `/usr/share/orbit`, and the `/usr/bin/orbit` symlink when it
points to the package venv.

Target systems must provide Python `>= 3.12` (`python3`, `python3-venv`).
Package signing is not handled by this script.

## Publishing

The wheels are ordinary PEP 517 artifacts (hatchling):

```bash
scripts/build-core.sh
uv publish dist/core/*.whl dist/sdk/*.whl        # public or private index
# or: python -m twine upload dist/core/*.whl dist/sdk/*.whl
```

The UI is not published to a package registry: it is distributed inside the
Core deployment (or embedded in the desktop client). The desktop client
updates manually in v1 (DEC-T16).

## Versioning

SemVer 2.0.0 applies to the Core, SDK, plugins and capability contracts
(DEC-P10, arch. 18). The Core version is declared in `core/pyproject.toml` and
exposed by `orbit/core/version.py` (`ORBIT_CORE_VERSION`); the SDK version in
`sdk/pyproject.toml` / `ORBIT_SDK_VERSION`; the UI version in
`ui/package.json`. The desktop client versions independently and stays
compatible through the API compatibility ranges (arch. 18).
