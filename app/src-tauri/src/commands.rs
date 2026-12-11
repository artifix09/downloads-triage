//! The page's only way to the engine (D61): one command per endpoint, typed
//! arguments, an answer of JSON or `{status, message}`. The token never leaves
//! this process. build.rs declares these names and the capability file grants
//! exactly them.

use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};

use serde::Serialize;
use serde_json::{json, Value};
use tauri::ipc::Channel;
use tauri::State;

use crate::client::{ApiError, Engine};
use crate::endpoints::{ApiKey, Call, EditItem};
use crate::launcher::{self, LaunchPlan, Running};

enum Status {
    Starting,
    Ready(Arc<Mutex<Running>>),
    Failed(String),
}

/// The engine this app started, shared by the commands.
#[derive(Clone)]
pub struct EngineState {
    status: Arc<Mutex<Status>>,
    follow_generation: Arc<AtomicU64>,
}

impl Default for EngineState {
    fn default() -> Self {
        EngineState {
            status: Arc::new(Mutex::new(Status::Starting)),
            follow_generation: Arc::new(AtomicU64::new(0)),
        }
    }
}

impl EngineState {
    pub fn start(&self, plan: Result<LaunchPlan, String>) {
        let next = match plan.and_then(|p| launcher::launch(&p)) {
            Ok(running) => Status::Ready(Arc::new(Mutex::new(running))),
            Err(message) => Status::Failed(message),
        };
        *self.status.lock().unwrap() = next;
    }

    pub fn shut_down(&self) {
        let status = std::mem::replace(&mut *self.status.lock().unwrap(),
                                       Status::Failed("the app is closing".into()));
        if let Status::Ready(running) = status {
            running.lock().unwrap().shut_down();
        }
    }

    fn running(&self) -> Result<Arc<Mutex<Running>>, ApiError> {
        match &*self.status.lock().unwrap() {
            Status::Ready(running) => Ok(running.clone()),
            Status::Starting => Err(ApiError::local("the engine is still starting")),
            Status::Failed(message) => Err(ApiError::local(message.clone())),
        }
    }

    fn with_engine<T>(&self, f: impl FnOnce(&Engine) -> T) -> Result<T, ApiError> {
        let running = self.running()?;
        let mut guard = running.lock().unwrap();
        if guard.exited() {
            return Err(ApiError::local("the engine stopped; close the app and open it again"));
        }
        Ok(f(&guard.engine))
    }

    pub fn call(&self, call: Call) -> Result<Value, ApiError> {
        self.with_engine(|engine| engine.call(&call))?
    }
}

async fn blocking(state: &EngineState, call: Call) -> Result<Value, ApiError> {
    let state = state.clone();
    tauri::async_runtime::spawn_blocking(move || state.call(call))
        .await
        .map_err(|_| ApiError::local("the request was interrupted"))?
}

#[derive(Serialize)]
pub struct EngineInfo {
    ready: bool,
    error: Option<String>,
}

#[tauri::command]
pub fn engine_info(state: State<'_, EngineState>) -> EngineInfo {
    match &*state.status.lock().unwrap() {
        Status::Starting => EngineInfo { ready: false, error: None },
        Status::Ready(_) => EngineInfo { ready: true, error: None },
        Status::Failed(message) => EngineInfo { ready: false, error: Some(message.clone()) },
    }
}

#[tauri::command]
pub async fn history(state: State<'_, EngineState>) -> Result<Value, ApiError> {
    blocking(&state, Call::History).await
}

#[tauri::command]
pub async fn run_lines(state: State<'_, EngineState>, run_id: String) -> Result<Value, ApiError> {
    blocking(&state, Call::RunLines { run_id }).await
}

#[tauri::command]
pub async fn why(state: State<'_, EngineState>, run_id: String, line_no: u32)
    -> Result<Value, ApiError> {
    blocking(&state, Call::Why { run_id, line_no }).await
}

#[tauri::command]
pub async fn start(state: State<'_, EngineState>) -> Result<Value, ApiError> {
    blocking(&state, Call::Start).await
}

#[tauri::command]
pub async fn plan(state: State<'_, EngineState>) -> Result<Value, ApiError> {
    blocking(&state, Call::Plan).await
}

#[tauri::command]
pub async fn approve(state: State<'_, EngineState>, plan_id: String, digest: String,
                     second_confirmation: Option<bool>) -> Result<Value, ApiError> {
    blocking(&state, Call::Approve { plan_id, digest, second_confirmation }).await
}

#[tauri::command]
pub async fn edit(state: State<'_, EngineState>, plan_id: String, digest: String,
                  edits: Vec<EditItem>) -> Result<Value, ApiError> {
    blocking(&state, Call::Edit { plan_id, digest, edits }).await
}

#[tauri::command]
pub async fn cancel(state: State<'_, EngineState>) -> Result<Value, ApiError> {
    blocking(&state, Call::Cancel).await
}

#[tauri::command]
pub async fn stop(state: State<'_, EngineState>) -> Result<Value, ApiError> {
    blocking(&state, Call::Stop).await
}

#[tauri::command]
pub async fn undo(state: State<'_, EngineState>, run_id: String, file_ids: Option<Vec<String>>)
    -> Result<Value, ApiError> {
    blocking(&state, Call::Undo { run_id, file_ids }).await
}

#[tauri::command]
pub async fn recover(state: State<'_, EngineState>, run_id: String, choice: String)
    -> Result<Value, ApiError> {
    blocking(&state, Call::Recover { run_id, choice }).await
}

#[tauri::command]
pub async fn settings_get(state: State<'_, EngineState>) -> Result<Value, ApiError> {
    blocking(&state, Call::SettingsGet).await
}

#[tauri::command]
pub async fn settings_set_mode(state: State<'_, EngineState>, mode: String)
    -> Result<Value, ApiError> {
    blocking(&state, Call::SettingsSetMode { mode }).await
}

/// D70: the first-run check. It may borrow Ollama for a moment, so the page
/// asks once and polls `setup_pull_status` during a download.
#[tauri::command]
pub async fn setup_check(state: State<'_, EngineState>) -> Result<Value, ApiError> {
    blocking(&state, Call::SetupCheck).await
}

#[tauri::command]
pub async fn setup_pull_status(state: State<'_, EngineState>) -> Result<Value, ApiError> {
    blocking(&state, Call::SetupPullStatus).await
}

/// Starts the download of the engine's pinned model; the page cannot name one.
#[tauri::command]
pub async fn setup_pull_start(state: State<'_, EngineState>) -> Result<Value, ApiError> {
    blocking(&state, Call::SetupPullStart).await
}

/// M10 (D75): the cloud choice. The answer says whether a key is set, never
/// what it is (D79).
#[tauri::command]
pub async fn cloud_get(state: State<'_, EngineState>) -> Result<Value, ApiError> {
    blocking(&state, Call::CloudGet).await
}

#[tauri::command]
pub async fn cloud_set(state: State<'_, EngineState>, provider: String, model: Option<String>,
                       consent: Option<bool>) -> Result<Value, ApiError> {
    blocking(&state, Call::CloudSet { provider, model, consent }).await
}

/// The key goes to the engine, which stores it with Windows DPAPI; nothing
/// ever sends it back to the page.
#[tauri::command]
pub async fn cloud_key_set(state: State<'_, EngineState>, key: String) -> Result<Value, ApiError> {
    blocking(&state, Call::CloudKeySet { key: ApiKey::new(key) }).await
}

#[tauri::command]
pub async fn cloud_key_remove(state: State<'_, EngineState>) -> Result<Value, ApiError> {
    blocking(&state, Call::CloudKeyRemove).await
}

/// The provider's model list, fetched by the engine with the stored key.
#[tauri::command]
pub async fn cloud_models(state: State<'_, EngineState>) -> Result<Value, ApiError> {
    blocking(&state, Call::CloudModels).await
}

/// The event stream (D52), passed on through a channel. Only the fields the
/// engine sends are passed; a newer follow ends an older one.
pub fn to_page(kind: &str, data: &str) -> Option<Value> {
    let data: Value = serde_json::from_str(data).ok()?;
    match kind {
        "journal" => {
            let pick = |name: &str| data.get(name).cloned().unwrap_or(Value::Null);
            Some(json!({
                "kind": "journal",
                "run_id": pick("run_id"),
                "entry_no": pick("entry_no"),
                "time": pick("time"),
                "actor": pick("actor"),
                "event": pick("event"),
                "rule_or_guard_id": pick("rule_or_guard_id"),
            }))
        }
        "status" => Some(json!({ "kind": "status", "current": data })),
        _ => None,
    }
}

#[tauri::command]
pub async fn follow_events(state: State<'_, EngineState>, on_event: Channel<Value>)
    -> Result<(), ApiError> {
    let running = state.running()?;
    let generation = state.follow_generation.fetch_add(1, Ordering::SeqCst) + 1;
    let current = state.follow_generation.clone();
    std::thread::spawn(move || {
        // The engine's client is used outside the lock: following can last as
        // long as the run, and the other commands must not wait for it.
        let engine = running.lock().unwrap().engine.clone_for_stream();
        let _ = engine.follow(
            |event| {
                if let Some(value) = to_page(&event.kind, &event.data) {
                    let _ = on_event.send(value);
                }
            },
            || current.load(Ordering::SeqCst) == generation,
        );
        let _ = on_event.send(json!({ "kind": "end" }));
    });
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_d52_fields_reach_the_page() {
        let data = r#"{"run_id":"r","entry_no":4,"time":"t","actor":"executor","event":"move_done",
                       "rule_or_guard_id":null,"input":"secret name.pdf","output":"x"}"#;
        let value = to_page("journal", data).unwrap();
        let keys: Vec<&String> = value.as_object().unwrap().keys().collect();
        assert_eq!(keys.len(), 7);
        assert!(value.get("input").is_none() && value.get("output").is_none());
        assert!(!value.to_string().contains("secret name"));
    }

    #[test]
    fn unknown_events_and_bad_data_are_dropped() {
        assert!(to_page("other", "{}").is_none());
        assert!(to_page("journal", "not json").is_none());
    }

    #[test]
    fn a_failed_engine_says_why_and_commands_refuse() {
        let state = EngineState::default();
        state.start(Err("no engine in this build".into()));
        let err = state.call(Call::History).unwrap_err();
        assert_eq!(err.message, "no engine in this build");
    }
}
