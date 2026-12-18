//! Connection information of the local Core (13-02 §5.2).
//!
//! The desktop webview is not same-origin with the Core, so the shared
//! frontend receives the loopback endpoint and the loopback token at
//! bootstrap. The port comes from the Core configuration (`[server]`, defaults
//! `127.0.0.1:8420`, architecture 15 §2.1); the token is the same local token
//! as the web UI (OQ-05, DEC-V23). No API is specific to the desktop: the
//! frontend then talks to `/api/core/...` exactly like the web bundle
//! (DEC-T02).

use std::fs;

use serde::Serialize;

use crate::paths;

pub const DEFAULT_HOST: &str = "127.0.0.1";
pub const DEFAULT_PORT: u16 = 8420;

/// Compatibility range of the Core API consumed by this client (arch. 18).
/// The desktop client versions independently (SemVer, DEC-P10) and stays
/// compatible through this half-open range `[min, max)`.
pub const CORE_MIN_VERSION: &str = "0.1.0";
pub const CORE_MAX_VERSION_EXCLUSIVE: &str = "1.0.0";

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CoreConnection {
    /// Absolute API base, e.g. `http://127.0.0.1:8420/api/core`.
    pub api_base: String,
    /// Multiplexed events WebSocket URL.
    pub events_url: String,
    pub host: String,
    pub port: u16,
    /// Loopback token, `None` until the Core has written it.
    pub token: Option<String>,
    /// Resolved Orbit home (diagnostics).
    pub home: String,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ClientInfo {
    pub app_version: String,
    pub core_min_version: String,
    pub core_max_version_exclusive: String,
}

impl ClientInfo {
    pub fn current() -> Self {
        Self {
            app_version: env!("CARGO_PKG_VERSION").to_string(),
            core_min_version: CORE_MIN_VERSION.to_string(),
            core_max_version_exclusive: CORE_MAX_VERSION_EXCLUSIVE.to_string(),
        }
    }
}

#[tauri::command]
pub fn core_connection() -> CoreConnection {
    read_connection()
}

#[tauri::command]
pub fn client_info() -> ClientInfo {
    ClientInfo::current()
}

/// Read the Core configuration; malformed or missing values fall back to the
/// documented defaults instead of failing the bootstrap (the app then starts
/// offline and offers to start the Core).
pub fn read_connection() -> CoreConnection {
    let home = paths::orbit_home();
    let (host, port) = read_server(&home.join("config").join("orbit.toml"));
    // The Core may bind 0.0.0.0 for LAN exposure (DEC-T09); the desktop client
    // always dials loopback.
    let client_host = match host.as_str() {
        "0.0.0.0" | "::" | "[::]" => DEFAULT_HOST.to_string(),
        other => other.to_string(),
    };
    let api_base = format!("http://{client_host}:{port}/api/core");
    let events_url = format!("{api_base}/events");
    CoreConnection {
        api_base,
        events_url,
        host: client_host,
        port,
        token: read_token(&home.join("state").join("loopback-token")),
        home: home.to_string_lossy().into_owned(),
    }
}

fn read_server(config: &std::path::Path) -> (String, u16) {
    let Ok(raw) = fs::read_to_string(config) else {
        return (DEFAULT_HOST.to_string(), DEFAULT_PORT);
    };
    let Ok(value) = toml::from_str::<toml::Value>(&raw) else {
        return (DEFAULT_HOST.to_string(), DEFAULT_PORT);
    };
    let server = value.get("server");
    let host = server
        .and_then(|section| section.get("host"))
        .and_then(toml::Value::as_str)
        .unwrap_or(DEFAULT_HOST)
        .to_string();
    let port = server
        .and_then(|section| section.get("port"))
        .and_then(toml::Value::as_integer)
        .and_then(|value| u16::try_from(value).ok())
        .unwrap_or(DEFAULT_PORT);
    (host, port)
}

fn read_token(path: &std::path::Path) -> Option<String> {
    let token = fs::read_to_string(path).ok()?;
    let trimmed = token.trim();
    (!trimmed.is_empty()).then(|| trimmed.to_string())
}
