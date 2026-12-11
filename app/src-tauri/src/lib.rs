//! The desktop app's host (M8). It starts the engine (D62), holds its token,
//! and offers the page one command per endpoint (D61). The page has no file
//! system, shell, HTTP, dialog, opener or process access: only the commands
//! in build.rs, granted by capabilities/main.json.

pub mod client;
pub mod commands;
pub mod endpoints;
pub mod handshake;
pub mod launcher;
pub mod secret;

use tauri::{Manager, RunEvent};

#[macro_export]
macro_rules! app_commands {
    () => {
        tauri::generate_handler![
            $crate::commands::engine_info,
            $crate::commands::history,
            $crate::commands::run_lines,
            $crate::commands::why,
            $crate::commands::start,
            $crate::commands::plan,
            $crate::commands::approve,
            $crate::commands::edit,
            $crate::commands::cancel,
            $crate::commands::stop,
            $crate::commands::undo,
            $crate::commands::recover,
            $crate::commands::settings_get,
            $crate::commands::settings_set_mode,
            $crate::commands::follow_events,
            $crate::commands::setup_check,
            $crate::commands::setup_pull_status,
            $crate::commands::setup_pull_start,
            $crate::commands::cloud_get,
            $crate::commands::cloud_set,
            $crate::commands::cloud_key_set,
            $crate::commands::cloud_key_remove,
            $crate::commands::cloud_models,
        ]
    };
}

pub fn run() {
    let state = commands::EngineState::default();
    let starting = state.clone();
    let app = tauri::Builder::default()
        // A second copy brings this window forward and starts nothing (D65).
        // Its arguments are never read.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .manage(state)
        .setup(move |app| {
            let build = if cfg!(debug_assertions) {
                launcher::Build::Debug
            } else {
                launcher::Build::Release { resources: app.path().resource_dir().ok() }
            };
            std::thread::spawn(move || {
                let env = |name: &str| std::env::var(name).ok();
                starting.start(launcher::plan(build, &env));
            });
            Ok(())
        })
        .invoke_handler(app_commands!())
        .build(tauri::generate_context!())
        .expect("the app could not be built");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            handle.state::<commands::EngineState>().shut_down();
        }
    });
}

#[cfg(test)]
mod permission_tests;
