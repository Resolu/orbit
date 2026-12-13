# DESKTOP — Orbit desktop client

The desktop client is an **optional control client** for the machine that hosts
the Core. Orbit Core is headless (principle P4): installing, starting or
operating it never requires this client. The client is a thin **Tauri 2** shell
(DEC-T03) around the **same Vue 3 frontend** as the web UI (one codebase, two
delivery modes, DEC-T04); Rust is limited to windowing and host capabilities
(ARCH-001). It is never required to build or run the Core.

Reference documentation: `documentation/technology/05-desktop-client.md`,
`documentation/technology/09-build-and-deployment.md`.

## 1. User guide

### Installation

The desktop client is distributed as a platform installer produced by the
Tauri bundler (`.deb`/`.AppImage`/`.rpm` on Linux, `.msi`/`.exe` on Windows,
`.dmg`/`.app` on macOS). Install it like any desktop application. The Core must
be installed separately (`orbit` on `PATH`, or pointed to by
`ORBIT_CORE_BIN`) if you want to start it from the client.

### Configuration

The client reads the Core configuration, it does not duplicate it:

| Setting | Source | Default |
|---|---|---|
| Port / host | `[server]` in `<orbit-home>/config/orbit.toml` | `127.0.0.1:8420` |
| Loopback token | `<orbit-home>/state/loopback-token` (OQ-05) | written by the Core |
| Orbit home | `ORBIT_HOME` | `~/.orbit` (`%APPDATA%\orbit` on Windows) |
| Core executable | `ORBIT_CORE_BIN` | `orbit` from `PATH` |

The client always dials loopback: a Core configured with `host = "0.0.0.0"`
for LAN exposure (DEC-T09) is reached at `127.0.0.1:<port>`. It uses the same
API, the same token and the same events channel as the web UI; no API is
specific to the desktop (DEC-T02).

### Starting and stopping the Core

- When the Core is unreachable, the offline banner is shown and the host bar
  offers **[Start Orbit]**. The client then runs `orbit start` as a child
  process (sidecar, DEC-T11) and logs its output to
  `<orbit-home>/logs/desktop-core.log`.
- **[Stop]** asks the Core to stop gracefully (`orbit stop`, SIGTERM via the
  pid file), waits up to 10 s, then kills the child as a last resort.
- Closing the desktop application stops the Core **it started**. A Core
  supervised by a system service (systemd, launchd, Windows service) is never
  touched; managing services from the client is a documented post-v1 option
  (technology/05 §4).

### Diagnostics

The host bar opens in the system file manager:

- **Orbit home** (`<orbit-home>`),
- **Logs** (`<orbit-home>/logs`, active file `orbit.log`),
- **Plugins** (`<orbit-home>/plugins` or `ORBIT_PLUGINS_DIR`).

These actions are local and read-only; they work even when the Core is stopped.

### Updates

Updates are **manual in v1** (DEC-T16): download the new installer and install
it over the previous version. The Tauri auto-updater (channel, binary
signature) is post-v1. The client version is independent of the Core version
(SemVer, DEC-P10); the client checks `GET /api/core/version` and warns when the
Core is outside its supported range.

### Known limitations

- Webviews differ per OS (WebKitGTK on Linux, WebView2 on Windows, WebKit on
  macOS): visual behaviour must be qualified on at least two platforms.
- Starting the Core from the client requires `orbit` on `PATH` (or
  `ORBIT_CORE_BIN`) and may be restricted by the OS sandbox/permissions
  (macOS Gatekeeper, Windows SmartScreen, Linux mount options).
- Tray indicator and launch-at-login are **PROPOSED, post-v1**; nothing is
  implemented for them.

## 2. Developer guide

### Structure

```
desktop/
├── package.json            # thin scripts (assets, build, check)
├── dist/                   # generated: copy of the 13-01 web assets (git-ignored)
└── src-tauri/
    ├── Cargo.toml          # Tauri 2 pinned, opener plugin, serde, toml
    ├── build.rs
    ├── tauri.conf.json     # identifier com.orbit.desktop, 1024x768 min, CSP
    ├── capabilities/
    │   └── default.json    # minimal Tauri permissions (core:default)
    ├── icons/              # placeholder icon set (regenerate: cargo tauri icon)
    └── src/
        ├── main.rs         # entry point
        ├── lib.rs          # builder + command registration
        ├── paths.rs        # ORBIT_HOME resolution (mirrors the Core)
        ├── connection.rs   # port/token/compatibility range
        ├── core_process.rs # sidecar start/stop/status (DEC-T11)
        └── diagnostics.rs  # open home/logs/plugins (opener plugin)
```

There is **no `desktop/src/` Vue source**: the frontend is `ui/`, built by
13-01 into `dist/desktop/web`, copied into `desktop/dist` by
`scripts/copy-ui-assets.sh`. Nothing is duplicated.

### Build

Prerequisites: Rust 1.77+ and `cargo`, `tauri-cli`
(`cargo install tauri-cli`), Node.js for the UI build.

```bash
scripts/build-ui.sh                # ui/dist
scripts/prepare-desktop-assets.sh  # dist/desktop/web + manifest (13-01)
scripts/copy-ui-assets.sh          # desktop/dist (frontendDist)
scripts/build-desktop.py --check   # scaffold + toolchain check, no Rust needed
scripts/build-desktop.py           # cargo tauri build (installers)
scripts/build-desktop.py --debug   # cargo build (debug)
```

Without Rust, `--check` still validates `tauri.conf.json`, the capabilities,
the icons and the assets, and reports the build as blocked. The Core and the
web UI never require Rust.

### Adding a host capability

1. Add a `#[tauri::command]` in `desktop/src-tauri/src/<module>.rs` returning
   `Result<T, String>` (no Orbit business logic, ARCH-001).
2. Register it in `invoke_handler` in `lib.rs`.
3. If the webview itself must call a Tauri **plugin** command, add the minimal
   permission to `capabilities/default.json` (never a broad scope).
4. Expose a typed wrapper in `ui/src/services/desktop-host.ts` and gate the UI
   with `isDesktopHost()` so the web build is unchanged.
5. Document the capability here and justify it against DEC-T02 (why the
   common API cannot provide it).

### Security notes

- Capabilities are scoped to the main window and limited to `core:default`;
  filesystem access stays Rust-side, resolved from `ORBIT_HOME`.
- The CSP allows only `self`, Tauri IPC and loopback (`127.0.0.1`) HTTP/WS.
- The loopback token is read from the Core's `0600` file at startup and kept
  in memory; it is never bundled.
