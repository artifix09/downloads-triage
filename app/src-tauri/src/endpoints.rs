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
}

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
                if !matches!(mode.as_str(), "local" | "small" | "rules") {
                    return Err("the mode is local, small or rules".into());
                }
                (Method::Put, "/settings".into(), Some(json!({ "mode": mode })))
            }
            Events => (Method::Get, "/events".into(), None),
            SetupCheck => (Method::Get, "/setup".into(), None),
            SetupPullStatus => (Method::Get, "/setup/pull".into(), None),
            SetupPullStart => (Method::Post, "/setup/pull".into(), Some(json!({}))),
        })
    }
}

/// Every path the table can produce, with `{}` for a checked id or number.
/// tests/test_app_permissions.py compares this list with the engine's routes.
pub const PATHS: &[&str] = &[
    "/history", "/history/{}", "/history/{}/why/{}", "/start", "/plan", "/approve", "/edit",
    "/cancel", "/stop", "/undo", "/recover", "/settings", "/events", "/setup", "/setup/pull",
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
        assert!(Call::SettingsSetMode { mode: "cloud".into() }.request().is_err());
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
            Call::SetupPullStatus, Call::SetupPullStart,
        ];
        for call in calls {
            let path = call.request().unwrap().1;
            let shape = path.split('/').map(|s| if s == "r" || s == "1" { "{}" } else { s })
                .collect::<Vec<_>>().join("/");
            assert!(PATHS.contains(&shape.as_str()), "{shape}");
        }
    }
}
