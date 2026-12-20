//! Sidecar management of the local Core (DEC-T11, 13-02 §5.4).
//!
//! The desktop shell can start the Core as a child process when it is stopped
//! (the API is obviously unusable then), and stop it again. This is the only
//! host capability that acts on the Core process; every action on a *running*
//! Core still goes through the common API (DEC-T02). A Core supervised by a
//! system service (systemd, launchd) is not managed here: starting/stopping
//! services is a documented post-v1 option (technology/05 §4, docs/DESKTOP.md).
//!
//! The Core binary is `orbit` from PATH, or `ORBIT_CORE_BIN` (absolute path to
//! the `orbit` executable / a virtualenv wrapper). Its output goes to
//! `<orbit-home>/logs/desktop-core.log` so a failed start stays diagnosable.

use std::fs::OpenOptions;
use std::process::{Child, Command, Stdio};
use std::sync::{Mutex, MutexGuard};
use std::time::{Duration, Instant};

use serde::Serialize;
use tauri::State;

use crate::paths;

/// Environment variable overriding the Core executable.
pub const ENV_ORBIT_CORE_BIN: &str = "ORBIT_CORE_BIN";

/// Bounded wait for the graceful stop (`orbit stop` → SIGTERM).
const STOP_TIMEOUT: Duration = Duration::from_secs(10);
const STOP_POLL: Duration = Duration::from_millis(100);

/// Resolved Core CLI command plus the candidates considered (for diagnostics).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CoreBinaryResolution {
    pub command: String,
    pub candidates: Vec<String>,
    /// Whether `command` came from a concrete existing candidate/env override.
    pub found: bool,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CoreStatus {
    pub running: bool,
    pub pid: Option<u32>,
}

impl CoreStatus {
    fn stopped() -> Self {
        Self {
            running: false,
            pid: None,
        }
    }

    fn running(pid: u32) -> Self {
        Self {
            running: true,
            pid: Some(pid),
        }
    }
}

/// Child process started by this desktop session (never a system service).
#[derive(Default)]
pub struct CoreProcess(Mutex<Option<Child>>);

fn lock(process: &CoreProcess) -> MutexGuard<'_, Option<Child>> {
    process
        .0
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
}

/// Executable of the Core CLI (`orbit` from PATH by default).
pub fn core_binary() -> String {
    resolve_core_binary().command
}

fn is_executable_file(path: &std::path::Path) -> bool {
    if !path.is_file() {
        return false;
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        std::fs::metadata(path)
            .map(|meta| meta.permissions().mode() & 0o111 != 0)
            .unwrap_or(false)
    }
    #[cfg(not(unix))]
    {
        true
    }
}

fn push_candidate(candidates: &mut Vec<String>, value: String) {
    if value.trim().is_empty() {
        return;
    }
    if !candidates.iter().any(|existing| existing == &value) {
        candidates.push(value);
    }
}

fn path_candidates(binary_name: &str) -> Vec<String> {
    let Some(path_var) = std::env::var_os("PATH") else {
        return Vec::new();
    };
    std::env::split_paths(&path_var)
        .map(|dir| dir.join(binary_name).to_string_lossy().into_owned())
        .collect()
}

fn known_absolute_candidates() -> Vec<String> {
    let mut candidates = Vec::new();
    #[cfg(target_os = "linux")]
    {
        for path in [
            "/usr/bin/orbit",
            "/usr/local/bin/orbit",
            "/opt/orbit/bin/orbit",
        ] {
            push_candidate(&mut candidates, path.to_string());
        }
        if let Some(home) = std::env::var_os("HOME").filter(|v| !v.is_empty()) {
            let local = std::path::PathBuf::from(home).join(".local/bin/orbit");
            push_candidate(&mut candidates, local.to_string_lossy().into_owned());
        }
    }
    #[cfg(target_os = "macos")]
    {
        for path in [
            "/opt/homebrew/bin/orbit",
            "/usr/local/bin/orbit",
            "/usr/bin/orbit",
        ] {
            push_candidate(&mut candidates, path.to_string());
        }
        if let Some(home) = std::env::var_os("HOME").filter(|v| !v.is_empty()) {
            let local = std::path::PathBuf::from(home).join(".local/bin/orbit");
            push_candidate(&mut candidates, local.to_string_lossy().into_owned());
        }
    }
    #[cfg(target_os = "windows")]
    {
        if let Some(local) = std::env::var_os("LOCALAPPDATA").filter(|v| !v.is_empty()) {
            let path = std::path::PathBuf::from(local)
                .join("Programs")
                .join("Orbit")
                .join("orbit.exe");
            push_candidate(&mut candidates, path.to_string_lossy().into_owned());
        }
    }
    candidates
}

/// Resolve the Core binary command.
///
/// Order (13-04): ORBIT_CORE_BIN > `orbit` on PATH > known absolute paths.
/// For ORBIT_CORE_BIN, the explicit value is honored even if it does not exist
/// so the error points at the configured override. For discovered candidates,
/// only existing executable files are selected.
pub fn resolve_core_binary() -> CoreBinaryResolution {
    resolve_core_binary_with("orbit")
}

fn resolve_core_binary_with(binary_name: &str) -> CoreBinaryResolution {
    let mut candidates = Vec::new();
    if let Some(raw) = std::env::var(ENV_ORBIT_CORE_BIN)
        .ok()
        .filter(|value| !value.trim().is_empty())
    {
        push_candidate(&mut candidates, raw.clone());
        return CoreBinaryResolution {
            command: raw,
            candidates,
            found: true,
        };
    }

    for candidate in path_candidates(binary_name) {
        push_candidate(&mut candidates, candidate);
    }
    for candidate in known_absolute_candidates() {
        push_candidate(&mut candidates, candidate);
    }

    for candidate in &candidates {
        if is_executable_file(std::path::Path::new(candidate)) {
            return CoreBinaryResolution {
                command: candidate.clone(),
                candidates,
                found: true,
            };
        }
    }

    CoreBinaryResolution {
        command: binary_name.to_string(),
        candidates,
        found: false,
    }
}

fn start_error_message(binary: &str, candidates: &[String], error: std::io::Error) -> String {
    let mut message = format!(
        "cannot start the Core with `{binary} start` (set {ENV_ORBIT_CORE_BIN} to the orbit executable if it is not on PATH): {error}"
    );
    if !candidates.is_empty() {
        message.push_str(". Checked: ");
        message.push_str(&candidates.join(", "));
    }
    message
}

#[tauri::command]
pub fn core_status(state: State<'_, CoreProcess>) -> CoreStatus {
    let mut guard = lock(state.inner());
    // Compute the status first, then mutate the handle: assigning inside the
    // `match` arm would conflict with the borrow of the child.
    let running_pid = match guard.as_mut() {
        Some(child) => match child.try_wait() {
            Ok(Some(_)) => None,
            // Running, or inspection failed: report what we know.
            Ok(None) | Err(_) => Some(child.id()),
        },
        None => None,
    };
    match running_pid {
        Some(pid) => CoreStatus::running(pid),
        None => {
            *guard = None;
            CoreStatus::stopped()
        }
    }
}

#[tauri::command]
pub fn start_core(state: State<'_, CoreProcess>) -> Result<CoreStatus, String> {
    let mut guard = lock(state.inner());
    let existing_pid = match guard.as_mut() {
        Some(child) => match child.try_wait() {
            Ok(Some(_)) => None,
            Ok(None) => Some(child.id()),
            Err(error) => return Err(format!("cannot inspect the Core process: {error}")),
        },
        None => None,
    };
    if let Some(pid) = existing_pid {
        return Ok(CoreStatus::running(pid));
    }
    *guard = None;

    let home = paths::orbit_home();
    let logs = home.join("logs");
    std::fs::create_dir_all(&logs)
        .map_err(|error| format!("cannot create {}: {error}", logs.display()))?;
    let log_path = logs.join("desktop-core.log");
    let stdout = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log_path)
        .map_err(|error| format!("cannot open {}: {error}", log_path.display()))?;
    let stderr = stdout
        .try_clone()
        .map_err(|error| format!("cannot duplicate the log handle: {error}"))?;

    let resolution = resolve_core_binary();
    let binary = resolution.command.clone();
    let mut command = Command::new(&binary);
    command
        .arg("start")
        .env(paths::ENV_ORBIT_HOME, &home)
        .stdin(Stdio::null())
        .stdout(Stdio::from(stdout))
        .stderr(Stdio::from(stderr));

    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        // No console window for the sidecar.
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }

    let child = command
        .spawn()
        .map_err(|error| start_error_message(&binary, &resolution.candidates, error))?;
    let pid = child.id();
    *guard = Some(child);
    Ok(CoreStatus::running(pid))
}

#[tauri::command]
pub fn stop_core(state: State<'_, CoreProcess>) -> Result<CoreStatus, String> {
    stop(state.inner())
}

/// Stop the Core child: graceful `orbit stop` first (SIGTERM via the pid
/// file, prompt 01-02), bounded wait, then a forced kill so no orphan stays.
pub fn stop(process: &CoreProcess) -> Result<CoreStatus, String> {
    let mut guard = lock(process);
    let Some(mut child) = guard.take() else {
        return Ok(CoreStatus::stopped());
    };

    let _ = Command::new(core_binary())
        .arg("stop")
        .env(paths::ENV_ORBIT_HOME, paths::orbit_home())
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();

    let deadline = Instant::now() + STOP_TIMEOUT;
    loop {
        match child.try_wait() {
            Ok(Some(_)) => return Ok(CoreStatus::stopped()),
            Ok(None) if Instant::now() < deadline => std::thread::sleep(STOP_POLL),
            _ => break,
        }
    }

    let _ = child.kill();
    let _ = child.wait();
    Ok(CoreStatus::stopped())
}

impl Drop for CoreProcess {
    fn drop(&mut self) {
        // Last-resort cleanup: never leave the Core child running unattended.
        let mut guard = self
            .0
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        if let Some(mut child) = guard.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ffi::OsString;
    use std::sync::Mutex;

    static ENV_LOCK: Mutex<()> = Mutex::new(());

    struct EnvGuard {
        key: &'static str,
        previous: Option<OsString>,
    }

    impl EnvGuard {
        fn set(key: &'static str, value: impl Into<OsString>) -> Self {
            let previous = std::env::var_os(key);
            std::env::set_var(key, value.into());
            Self { key, previous }
        }

        fn clear(key: &'static str) -> Self {
            let previous = std::env::var_os(key);
            std::env::remove_var(key);
            Self { key, previous }
        }
    }

    impl Drop for EnvGuard {
        fn drop(&mut self) {
            if let Some(previous) = &self.previous {
                std::env::set_var(self.key, previous);
            } else {
                std::env::remove_var(self.key);
            }
        }
    }

    fn temp_dir(name: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "orbit-core-process-{name}-{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .expect("clock")
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).expect("create temp dir");
        dir
    }

    fn write_executable(path: &std::path::Path) {
        std::fs::write(path, "#!/bin/sh\nexit 0\n").expect("write executable");
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let mut perms = std::fs::metadata(path).expect("metadata").permissions();
            perms.set_mode(0o755);
            std::fs::set_permissions(path, perms).expect("chmod");
        }
    }

    #[test]
    fn env_override_wins_and_is_reported() {
        let _lock = ENV_LOCK.lock().expect("env lock");
        let dir = temp_dir("env");
        let bin = dir.join("orbit-custom");
        write_executable(&bin);
        let _env = EnvGuard::set(ENV_ORBIT_CORE_BIN, &bin);
        let _path = EnvGuard::clear("PATH");

        let resolved = resolve_core_binary_with("orbit-missing");
        assert_eq!(resolved.command, bin.to_string_lossy());
        assert!(resolved.found);
        assert_eq!(resolved.candidates, vec![bin.to_string_lossy().to_string()]);
        let _ = std::fs::remove_dir_all(dir);
    }

    #[test]
    fn path_candidate_is_selected_before_known_paths() {
        let _lock = ENV_LOCK.lock().expect("env lock");
        let dir = temp_dir("path");
        let bin = dir.join("orbit");
        write_executable(&bin);
        let _env = EnvGuard::clear(ENV_ORBIT_CORE_BIN);
        let _home = EnvGuard::clear("HOME");
        let _path = EnvGuard::set("PATH", &dir);

        let resolved = resolve_core_binary_with("orbit");
        assert_eq!(resolved.command, bin.to_string_lossy());
        assert!(resolved.found);
        assert_eq!(resolved.candidates.first().map(String::as_str), Some(bin.to_string_lossy().as_ref()));
        let _ = std::fs::remove_dir_all(dir);
    }

    #[test]
    fn known_home_local_bin_candidate_is_used_when_path_missing() {
        let _lock = ENV_LOCK.lock().expect("env lock");
        let home = temp_dir("home");
        let bin_dir = home.join(".local/bin");
        std::fs::create_dir_all(&bin_dir).expect("bin dir");
        let bin = bin_dir.join("orbit");
        write_executable(&bin);
        let _env = EnvGuard::clear(ENV_ORBIT_CORE_BIN);
        let _path = EnvGuard::set("PATH", "");
        let _home = EnvGuard::set("HOME", &home);

        let resolved = resolve_core_binary_with("orbit");
        #[cfg(target_os = "linux")]
        {
            assert_eq!(resolved.command, bin.to_string_lossy());
            assert!(resolved.found);
            assert!(resolved.candidates.iter().any(|c| c == &bin.to_string_lossy().to_string()));
        }
        #[cfg(not(target_os = "linux"))]
        {
            // Non-Linux: the known-path list is platform-specific; at minimum the
            // resolver must fall back to the command name and keep candidates.
            assert!(!resolved.command.is_empty());
        }
        let _ = std::fs::remove_dir_all(home);
    }

    #[test]
    fn missing_binary_falls_back_to_command_and_lists_candidates() {
        let _lock = ENV_LOCK.lock().expect("env lock");
        let dir = temp_dir("missing");
        let missing = dir.join("orbit");
        // not executable / not existing
        let _env = EnvGuard::clear(ENV_ORBIT_CORE_BIN);
        let _path = EnvGuard::set("PATH", &dir);
        let _home = EnvGuard::clear("HOME");

        let resolved = resolve_core_binary_with("orbit");
        assert_eq!(resolved.command, "orbit");
        assert!(!resolved.found);
        assert!(resolved.candidates.iter().any(|c| c == &missing.to_string_lossy().to_string()));

        let message = start_error_message(&resolved.command, &resolved.candidates, std::io::Error::new(std::io::ErrorKind::NotFound, "No such file or directory (os error 2)"));
        assert!(message.contains("ORBIT_CORE_BIN"));
        assert!(message.contains("Checked:"));
        assert!(message.contains(&missing.to_string_lossy().to_string()));
        assert!(message.contains("No such file or directory"));
        let _ = std::fs::remove_dir_all(dir);
    }
}
