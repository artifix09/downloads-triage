//! docs/05 M8: "the app cannot read files on its own (Tauri permission test)".
//!
//! The app is built with its real configuration and capability files on
//! Tauri's mock runtime, and the page's calls go through Tauri's own access
//! control. Only the app's commands pass; the file system, the shell, HTTP,
//! the opener, the core path and event APIs, an unknown command, and any
//! command asked from a remote page are refused.

use tauri::ipc::{CallbackFn, InvokeBody};
use tauri::test::{get_ipc_response, mock_builder, MockRuntime, INVOKE_KEY};
use tauri::webview::InvokeRequest;
use tauri::{Manager, WebviewWindow, WebviewWindowBuilder};

fn app() -> tauri::App<MockRuntime> {
    mock_builder()
        .manage(crate::commands::EngineState::default())
        .invoke_handler(crate::app_commands!())
        .build(tauri::generate_context!())
        .expect("the app builds on the mock runtime")
}

fn main_window(app: &tauri::App<MockRuntime>) -> WebviewWindow<MockRuntime> {
    match app.get_webview_window("main") {
        Some(window) => window,
        None => WebviewWindowBuilder::new(app, "main", Default::default()).build().unwrap(),
    }
}

// The app's own page, as each platform serves it.
#[cfg(windows)]
const LOCAL: &str = "http://tauri.localhost";
#[cfg(not(windows))]
const LOCAL: &str = "tauri://localhost";

fn ask(window: &WebviewWindow<MockRuntime>, cmd: &str, url: &str, body: serde_json::Value)
    -> Result<(), String> {
    get_ipc_response(window, InvokeRequest {
        cmd: cmd.into(),
        callback: CallbackFn(0),
        error: CallbackFn(1),
        url: url.parse().unwrap(),
        body: InvokeBody::Json(body),
        headers: Default::default(),
        invoke_key: INVOKE_KEY.to_string(),
    })
    .map(|_| ())
    .map_err(|e| e.to_string())
}

#[test]
fn the_apps_own_command_is_allowed() {
    let app = app();
    let window = main_window(&app);
    let answer = ask(&window, "engine_info", LOCAL, serde_json::json!({}));
    assert!(answer.is_ok(), "{answer:?}");
}

#[test]
fn the_file_system_shell_http_and_opener_are_refused() {
    let app = app();
    let window = main_window(&app);
    for cmd in [
        "plugin:fs|read_file",
        "plugin:fs|read_text_file",
        "plugin:fs|read_dir",
        "plugin:fs|write_file",
        "plugin:fs|remove",
        "plugin:shell|execute",
        "plugin:shell|spawn",
        "plugin:shell|open",
        "plugin:http|fetch",
        "plugin:opener|open_path",
        "plugin:opener|open_url",
        "plugin:dialog|open",
        "plugin:process|exit",
    ] {
        let answer = ask(&window, cmd, LOCAL, serde_json::json!({ "path": "C:/Windows/win.ini" }));
        let refusal = answer.err().unwrap_or_else(|| panic!("{cmd} was not refused"));
        assert!(refusal.contains("not allowed") || refusal.contains("not found"), "{cmd}: {refusal}");
    }
}

#[test]
fn core_apis_the_app_does_not_use_are_refused() {
    let app = app();
    let window = main_window(&app);
    for cmd in [
        "plugin:path|resolve_directory",
        "plugin:path|resolve",
        "plugin:event|listen",
        "plugin:event|emit",
        "plugin:webview|create_webview_window",
        "plugin:window|create",
        "plugin:app|app_show",
        "plugin:resources|close",
    ] {
        assert!(ask(&window, cmd, LOCAL, serde_json::json!({})).is_err(), "{cmd} was not refused");
    }
}

#[test]
fn an_unknown_command_is_refused() {
    let app = app();
    let window = main_window(&app);
    for cmd in ["read_file", "request", "fetch", "shell", "engine_token"] {
        assert!(ask(&window, cmd, LOCAL, serde_json::json!({})).is_err(), "{cmd}");
    }
}

#[test]
fn a_remote_page_may_call_nothing() {
    let app = app();
    let window = main_window(&app);
    for url in ["https://example.com", "http://127.0.0.1:8000", "http://tauri.localhost.evil.example"] {
        let refusal = ask(&window, "engine_info", url, serde_json::json!({})).err()
            .unwrap_or_else(|| panic!("{url} was not refused"));
        assert!(refusal.contains("not allowed"), "{url}: {refusal}");
    }
}
