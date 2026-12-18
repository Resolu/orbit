//! Orbit desktop shell (Tauri 2, DEC-T03).
//!
//! Strictly a shell: windowing and host capabilities (Core sidecar,
//! diagnostics). No Orbit business logic lives in Rust (ARCH-001); the
//! frontend is the shared Vue application from `ui/` (one codebase, two
//! delivery modes, DEC-T04).

mod connection;
mod core_process;
mod diagnostics;
mod paths;

use tauri::Manager;

pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .manage(core_process::CoreProcess::default())
        .invoke_handler(tauri::generate_handler![
            core_process::core_status,
            core_process::start_core,
            core_process::stop_core,
            connection::core_connection,
            connection::client_info,
            diagnostics::open_orbit_home,
            diagnostics::open_logs,
            diagnostics::open_plugins,
        ])
        .build(tauri::generate_context!())
        .expect("error while building the Orbit desktop application");

    app.run(|app_handle, event| {
        if let tauri::RunEvent::Exit = event {
            // Stop only the Core this session started (sidecar, DEC-T11);
            // a system service is left untouched.
            let state = app_handle.state::<core_process::CoreProcess>();
            let _ = core_process::stop(state.inner());
        }
    });
}
