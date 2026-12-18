//! Resolution of the Orbit home and of the files the desktop shell needs.
//!
//! Mirrors the Core resolution (`core/src/orbit/core/paths.py`, architecture
//! 02 §3): `ORBIT_HOME` wins, otherwise `~/.orbit` (`%APPDATA%\orbit` on
//! Windows); `ORBIT_PLUGINS_DIR` overrides the plugins directory. The shell
//! only reads these paths for diagnostics and configuration; it never writes
//! into the Core's state.

use std::path::{Path, PathBuf};

pub const ENV_ORBIT_HOME: &str = "ORBIT_HOME";
pub const ENV_ORBIT_PLUGINS_DIR: &str = "ORBIT_PLUGINS_DIR";

/// Resolved Orbit home (absolute when the environment provides it).
pub fn orbit_home() -> PathBuf {
    if let Some(raw) = non_empty_env(ENV_ORBIT_HOME) {
        return expand_tilde(PathBuf::from(raw));
    }
    #[cfg(target_os = "windows")]
    if let Some(appdata) = non_empty_env("APPDATA") {
        return PathBuf::from(appdata).join("orbit");
    }
    if let Some(home) = non_empty_env("HOME").or_else(|| non_empty_env("USERPROFILE")) {
        return PathBuf::from(home).join(".orbit");
    }
    PathBuf::from(".orbit")
}

/// `config/orbit.toml` of the Core (DEC-P06): read-only for the shell.
pub fn config_file() -> PathBuf {
    orbit_home().join("config").join("orbit.toml")
}

/// Loopback token written by the Core (mode 0600, OQ-05 / DEC-V23).
pub fn token_file() -> PathBuf {
    orbit_home().join("state").join("loopback-token")
}

/// `<orbit-home>/logs` (the active log is `orbit.log`).
pub fn logs_dir() -> PathBuf {
    orbit_home().join("logs")
}

/// Plugins directory (`ORBIT_PLUGINS_DIR` or `<orbit-home>/plugins`).
pub fn plugins_dir() -> PathBuf {
    if let Some(raw) = non_empty_env(ENV_ORBIT_PLUGINS_DIR) {
        return expand_tilde(PathBuf::from(raw));
    }
    orbit_home().join("plugins")
}

fn non_empty_env(name: &str) -> Option<String> {
    std::env::var(name).ok().filter(|value| !value.trim().is_empty())
}

fn expand_tilde(path: PathBuf) -> PathBuf {
    let Ok(rest) = path.strip_prefix("~") else {
        return path;
    };
    if let Some(home) = non_empty_env("HOME").or_else(|| non_empty_env("USERPROFILE")) {
        return Path::new(&home).join(rest);
    }
    path
}
