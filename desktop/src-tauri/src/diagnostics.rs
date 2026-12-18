//! Local diagnostics: open the Orbit home, the logs and the plugins directory
//! in the system file manager (13-02 §5.4, technology/05 §4).
//!
//! Strictly local, read-only actions: they never go through the Core API
//! (which may be stopped) and they expose no filesystem capability to the
//! webview — the path is resolved Rust-side from the Orbit environment.

use std::path::PathBuf;

use tauri::AppHandle;
use tauri_plugin_opener::OpenerExt;

use crate::paths;

fn open(app: &AppHandle, path: PathBuf) -> Result<(), String> {
    if !path.exists() {
        return Err(format!("{} does not exist yet", path.display()));
    }
    app.opener()
        .open_path(path.to_string_lossy().into_owned(), None::<&str>)
        .map_err(|error| format!("cannot open {}: {error}", path.display()))
}

#[tauri::command]
pub fn open_orbit_home(app: AppHandle) -> Result<(), String> {
    open(&app, paths::orbit_home())
}

#[tauri::command]
pub fn open_logs(app: AppHandle) -> Result<(), String> {
    open(&app, paths::logs_dir())
}

#[tauri::command]
pub fn open_plugins(app: AppHandle) -> Result<(), String> {
    open(&app, paths::plugins_dir())
}
