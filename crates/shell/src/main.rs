//! Tauri 2 shell: a client of amulator-core, owns no session logic.
//! Native window decorations per OS; never fake another OS's controls.
//! NOT compiled on the spike VM (no WebKitGTK dev libs) — see
//! docs/TAURI-SPIKE.md. CI (.github/workflows/build.yml) builds it
//! unsigned on Windows/macOS/Linux runners.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[tauri::command]
fn capability_report() -> serde_json::Value {
    amulator_core::probe_capabilities()
}

/// Full GUI state: capability + MCP stub state + results/session.
/// Results are empty and session null until a driver/runner exists;
/// the frontend renders that honestly instead of sample data.
#[tauri::command]
fn app_state() -> serde_json::Value {
    amulator_core::app_state()
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![capability_report, app_state])
        .run(tauri::generate_context!())
        .expect("error while running Amulator shell");
}
