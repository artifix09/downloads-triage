//! The only requests the host can make of the engine (D61): one per endpoint,
//! each with a fixed method and path. Values that go into a path (run ids) or
//! a body are checked here first, so nothing from the page can change which
//! endpoint is asked or reach a path the table does not name.

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Method {
    Get,
    Post,
    Put,
    Delete,
}

/// A cloud provider's key on its way to the engine (M10, D79). Like the
/// token, its `Debug` hides it and it is never serialised; the engine keeps
/// it, and nothing ever sends it back.
#[derive(Clone)]
pub struct ApiKey(String);

impl ApiKey {
    pub fn new(value: String) -> Self {
        ApiKey(value)
    }
}

impl std::fmt::Debug for ApiKey {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("ApiKey(***)")
    }
}

/// D78: the fixed list, the same as engine/cloud_providers.py.
pub const PROVIDERS: &[&str] = &["gemini", "xai", "groq", "openrouter", "mistral", "openai"];

/// One person's change to a plan line (engine/edits.py's fields).
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EditItem {
    pub line_no: u32,
    pub action: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub category: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub subfolder: Option<String>,
}

#[derive(Debug, Clone)]
pub enum Call {
    History,
    RunLines { run_id: String },
    Why { run_id: String, line_no: u32 },
    Start,
    Plan,
    Approve { plan_id: String, digest: String, second_confirmation: Option<bool> },
    Edit { plan_id: String, digest: String, edits: Vec<EditItem> },
    Cancel,
    Stop,
    Undo { run_id: String, file_ids: Option<Vec<String>> },
    Recover { run_id: String, choice: String },
    SettingsGet,
    SettingsSetMode { mode: String },
    Events,
    // D70: the first-run check, the pull's progress, and the pull. The pull
    // takes no argument: the model is the engine's pinned one.
    SetupCheck,
    SetupPullStatus,
    SetupPullStart,
    // M10 (D75, D79): the cloud choice; the key goes in and never comes back.
    CloudGet,
    CloudSet { provider: String, model: Option<String>, consent: Option<bool> },
    CloudKeySet { key: ApiKey },
    CloudKeyRemove,
    CloudModels,
}

const MAX_EDITS: usize = 5000;
const MAX_FILE_IDS: usize = 5000;

/// A run, plan or file id: what the engine makes, and nothing that could
/// change a path (`/`, `?`, `#`, `%`, `..` or whitespace).
pub fn id(value: &str) -> Result<&str, String> {
    let ok = !value.is_empty()
        && value.len() <= 128
        && value.chars().all(|c| c.is_ascii_alphanumeric() || matches!(c, '-' | '_' | '.' | ':'))
        && !value.contains("..");
    if ok { Ok(value) } else { Err("that is not an id the engine made".into()) }
}

fn digest(value: &str) -> Result<&str, String> {
    if value.len() == 64 && value.chars().all(|c| c.is_ascii_hexdigit()) {
        Ok(value)
    } else {
        Err("that is not a plan digest".into())
    }
}

fn short_text(value: &Option<String>) -> Result<(), String> {
    match value {
        Some(v) if v.is_empty() || v.chars().count() > 64 || v.chars().any(char::is_control) => {
            Err("a category or sub-folder must be a short name".into())
        }
        _ => Ok(()),
    }
}

/// A model id as the provider lists it (engine/cloud.py's MODEL_NAME).
fn model_name(value: &str) -> Result<&str, String> {
    let mut chars = value.chars();
    let ok = value.len() <= 100
        && chars.next().is_some_and(|c| c.is_ascii_alphanumeric())
        && chars.all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | ':' | '/' | '@' | '+' | '-'));
    if ok { Ok(value) } else { Err("that is not a model name".into()) }
}

/// 12 to 300 printable characters with no spaces (engine/cloud.py's API_KEY).
fn api_key(value: &ApiKey) -> Result<&str, String> {
    let key = value.0.as_str();
    let ok = (12..=300).contains(&key.len()) && key.bytes().all(|b| (0x21..=0x7e).contains(&b));
    if ok { Ok(key) } else { Err("a key is 12 to 300 characters, with no spaces".into()) }
}

impl Call {
    /// Checks every value, then gives the method, the path and the body.
    pub fn request(&self) -> Result<(Method, String, Option<Value>), String> {
        use Call::*;
        Ok(match self {
            History => (Method::Get, "/history".into(), None),
            RunLines { run_id } => (Method::Get, format!("/history/{}", id(run_id)?), None),
            Why { run_id, line_no } => {
                (Method::Get, format!("/history/{}/why/{}", id(run_id)?, line_no), None)
            }
            Start => (Method::Post, "/start".into(), Some(json!({}))),
            Plan => (Method::Get, "/plan".into(), None),
            Approve { plan_id, digest: d, second_confirmation } => {
                let mut body = json!({ "plan_id": id(plan_id)?, "digest": digest(d)? });
                if let Some(answer) = second_confirmation {
                    body["second_confirmation"] = json!(answer);
                }
                (Method::Post, "/approve".into(), Some(body))
            }
            Edit { plan_id, digest: d, edits } => {
                if edits.is_empty() || edits.len() > MAX_EDITS {
                    return Err("an edit round needs between 1 and 5000 changes".into());
                }
                for edit in edits {
                    if !matches!(edit.action.as_str(), "keep" | "move" | "quarantine") {
                        return Err("an edit is keep, move or quarantine".into());
                    }
                    short_text(&edit.category)?;
                    short_text(&edit.subfolder)?;
                }
                let body = json!({ "plan_id": id(plan_id)?, "digest": digest(d)?, "edits": edits });
                (Method::Post, "/edit".into(), Some(body))
            }
            Cancel => (Method::Post, "/cancel".into(), Some(json!({}))),
            Stop => (Method::Post, "/stop".into(), Some(json!({}))),
            Undo { run_id, file_ids } => {
                let mut body = json!({ "run_id": id(run_id)? });
                if let Some(ids) = file_ids {
                    if ids.is_empty() || ids.len() > MAX_FILE_IDS {
                        return Err("choose between 1 and 5000 files".into());
                    }
                    for file_id in ids {
                        id(file_id)?;
                    }
                    body["file_ids"] = json!(ids);
                }
                (Method::Post, "/undo".into(), Some(body))
            }
            Recover { run_id, choice } => {
                if !matches!(choice.as_str(), "finish" | "undo") {
                    return Err("choose finish or undo".into());
                }
                (Method::Post, "/recover".into(),
                 Some(json!({ "run_id": id(run_id)?, "choice": choice })))
            }
            SettingsGet => (Method::Get, "/settings".into(), None),
            SettingsSetMode { mode } => {
                if !matches!(mode.as_str(), "local" | "small" | "rules" | "cloud") {
                    return Err("the mode is local, small, rules or cloud".into());
                }
                (Method::Put, "/settings".into(), Some(json!({ "mode": mode })))
            }
            Events => (Method::Get, "/events".into(), None),
            SetupCheck => (Method::Get, "/setup".into(), None),
            SetupPullStatus => (Method::Get, "/setup/pull".into(), None),
            SetupPullStart => (Method::Post, "/setup/pull".into(), Some(json!({}))),
            CloudGet => (Method::Get, "/cloud".into(), None),
            CloudSet { provider, model, consent } => {
                if !PROVIDERS.contains(&provider.as_str()) {
                    return Err("that is not a provider on the list".into());
                }
                let mut body = json!({ "provider": provider });
                if let Some(name) = model {
                    if !name.is_empty() {
                        model_name(name)?;
                    }
                    body["model"] = json!(name);
                }
                if let Some(answer) = consent {
                    body["consent"] = json!(answer);
                }
                (Method::Put, "/cloud".into(), Some(body))
            }
            CloudKeySet { key } => (Method::Put, "/cloud/key".into(), Some(json!({ "key": api_key(key)? }))),
            CloudKeyRemove => (Method::Delete, "/cloud/key".into(), None),
            CloudModels => (Method::Post, "/cloud/models".into(), Some(json!({}))),
        })
    }
}

/// Every path the table can produce, with `{}` for a checked id or number.
/// tests/test_app_permissions.py compares this list with the engine's routes.
pub const PATHS: &[&str] = &[
    "/history", "/history/{}", "/history/{}/why/{}", "/start", "/plan", "/approve", "/edit",
    "/cancel", "/stop", "/undo", "/recover", "/settings", "/events", "/setup", "/setup/pull",
    "/cloud", "/cloud/key", "/cloud/models",
];

#[cfg(test)]
mod tests {
    use super::*;

    fn path(call: Call) -> String {
        call.request().unwrap().1
    }

    #[test]
    fn every_call_maps_to_one_fixed_path() {
        assert_eq!(path(Call::History), "/history");
        assert_eq!(path(Call::RunLines { run_id: "run-20261128-101500".into() }),
                   "/history/run-20261128-101500");
        assert_eq!(path(Call::Why { run_id: "run-1".into(), line_no: 7 }), "/history/run-1/why/7");
        assert_eq!(path(Call::Events), "/events");
        assert_eq!(path(Call::SetupCheck), "/setup");
        assert_eq!(path(Call::SetupPullStatus), "/setup/pull");
    }

    #[test]
    fn the_pull_sends_an_empty_body_and_names_no_model() {
        let (method, path, body) = Call::SetupPullStart.request().unwrap();
        assert_eq!((method, path.as_str()), (Method::Post, "/setup/pull"));
        assert_eq!(body, Some(json!({})));
    }

    #[test]
    fn an_id_cannot_change_the_path() {
        for bad in ["", "../settings", "run-1/why/1", "run-1?x=1", "run-1#", "run 1", "run-1%2f",
                    "run\u{202e}1", "a..b", &"r".repeat(129)] {
            assert!(Call::RunLines { run_id: bad.into() }.request().is_err(), "{bad:?}");
            assert!(Call::Undo { run_id: bad.into(), file_ids: None }.request().is_err(), "{bad:?}");
            assert!(Call::Undo { run_id: "run-1".into(), file_ids: Some(vec![bad.into()]) }
                .request().is_err(), "{bad:?}");
        }
    }

    #[test]
    fn the_digest_must_be_a_digest() {
        let call = |d: &str| Call::Approve { plan_id: "run-1-plan".into(), digest: d.into(),
                                             second_confirmation: None };
        assert!(call(&"a".repeat(64)).request().is_ok());
        for bad in ["", "abc", &"g".repeat(64), &"a".repeat(65)] {
            assert!(call(bad).request().is_err());
        }
    }

    #[test]
    fn approve_sends_the_second_confirmation_only_when_asked() {
        let (_, _, body) = Call::Approve { plan_id: "p".into(), digest: "a".repeat(64),
                                           second_confirmation: None }.request().unwrap();
        assert!(body.unwrap().get("second_confirmation").is_none());
        let (_, _, body) = Call::Approve { plan_id: "p".into(), digest: "a".repeat(64),
                                           second_confirmation: Some(false) }.request().unwrap();
        assert_eq!(body.unwrap()["second_confirmation"], json!(false));
    }

    #[test]
    fn only_the_three_actions_and_known_choices_pass() {
        let edit = |action: &str| Call::Edit {
            plan_id: "p".into(), digest: "a".repeat(64),
            edits: vec![EditItem { line_no: 1, action: action.into(), category: None, subfolder: None }],
        };
        assert!(edit("keep").request().is_ok());
        assert!(edit("delete").request().is_err());
        assert!(edit("rename").request().is_err());
        assert!(Call::Recover { run_id: "r".into(), choice: "delete".into() }.request().is_err());
        assert!(Call::SettingsSetMode { mode: "gemini".into() }.request().is_err());
        assert!(Call::SettingsSetMode { mode: "cloud".into() }.request().is_ok());
    }

    #[test]
    fn an_edit_item_takes_no_other_field() {
        let parsed: Result<EditItem, _> = serde_json::from_value(
            json!({"line_no": 1, "action": "move", "category": "Other", "path": "C:/x"}));
        assert!(parsed.is_err());
    }

    #[test]
    fn the_paths_table_covers_every_call() {
        let calls = [
            Call::History, Call::RunLines { run_id: "r".into() },
            Call::Why { run_id: "r".into(), line_no: 1 }, Call::Start, Call::Plan,
            Call::Approve { plan_id: "p".into(), digest: "a".repeat(64), second_confirmation: None },
            Call::Edit { plan_id: "p".into(), digest: "a".repeat(64),
                         edits: vec![EditItem { line_no: 1, action: "keep".into(), category: None,
                                                subfolder: None }] },
            Call::Cancel, Call::Stop, Call::Undo { run_id: "r".into(), file_ids: None },
            Call::Recover { run_id: "r".into(), choice: "undo".into() }, Call::SettingsGet,
            Call::SettingsSetMode { mode: "rules".into() }, Call::Events, Call::SetupCheck,
            Call::SetupPullStatus, Call::SetupPullStart, Call::CloudGet,
            Call::CloudSet { provider: "groq".into(), model: None, consent: None },
            Call::CloudKeySet { key: ApiKey::new("k".repeat(20)) }, Call::CloudKeyRemove,
            Call::CloudModels,
        ];
        for call in calls {
            let path = call.request().unwrap().1;
            let shape = path.split('/').map(|s| if s == "r" || s == "1" { "{}" } else { s })
                .collect::<Vec<_>>().join("/");
            assert!(PATHS.contains(&shape.as_str()), "{shape}");
        }
    }

    #[test]
    fn the_cloud_choice_takes_only_listed_providers_and_model_names() {
        let set = |p: &str, m: &str| Call::CloudSet { provider: p.into(), model: Some(m.into()),
                                                      consent: Some(true) };
        let (method, path, body) = set("gemini", "models/gemini-flash").request().unwrap();
        assert_eq!((method, path.as_str()), (Method::Put, "/cloud"));
        assert_eq!(body.unwrap(), json!({"provider": "gemini", "model": "models/gemini-flash",
                                         "consent": true}));
        assert!(set("acme", "m").request().is_err());
        assert!(set("https://evil.example", "m").request().is_err());
        for bad in ["bad name", "-x", "m\n", &"m".repeat(101), "m\u{202e}"] {
            assert!(set("groq", bad).request().is_err(), "{bad:?}");
        }
    }

    #[test]
    fn the_key_is_checked_sent_once_and_never_shown() {
        let key = ApiKey::new("AIza-test-key-0123456789".into());
        let call = Call::CloudKeySet { key: key.clone() };
        assert!(!format!("{call:?} {key:?}").contains("AIza"));
        let (method, path, body) = call.request().unwrap();
        assert_eq!((method, path.as_str()), (Method::Put, "/cloud/key"));
        assert_eq!(body.unwrap(), json!({"key": "AIza-test-key-0123456789"}));
        for bad in ["short", "has space in it 123", "tab\tkey-1234567", &"k".repeat(301)] {
            assert!(Call::CloudKeySet { key: ApiKey::new(bad.into()) }.request().is_err(), "{bad:?}");
        }
        let (method, path, body) = Call::CloudKeyRemove.request().unwrap();
        assert_eq!((method, path.as_str(), body), (Method::Delete, "/cloud/key", None));
    }
}
