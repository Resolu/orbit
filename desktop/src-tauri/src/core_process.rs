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
    std::env::var(ENV_ORBIT_CORE_BIN)
        .ok()
        .filter(|value| !value.trim().is_empty())
        .unwrap_or_else(|| "orbit".to_string())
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

    let binary = core_binary();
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

    let child = command.spawn().map_err(|error| {
        format!(
            "cannot start the Core with `{binary} start` (set ORBIT_CORE_BIN if `orbit` is not on PATH): {error}"
        )
    })?;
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
