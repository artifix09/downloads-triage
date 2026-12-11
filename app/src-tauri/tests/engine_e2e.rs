//! M8 end to end: the host's own launcher and client (the code every command
//! uses) drive the real engine on a fresh fixture in a temporary folder, in
//! rule-only mode: start, plan, edit, a stale approval refused, approve,
//! events, history, Why? and undo. Every file is back, byte for byte, and the
//! engine stops when the host lets go of it (D62).
//!
//! It needs `uv` and the repository's locked environment (`uv sync`), as the
//! Python tests do. It never touches a real folder: the launcher refuses any
//! folder outside the temporary folder.

use std::collections::BTreeMap;
use std::fs::{self, File};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant, SystemTime};

use serde_json::Value;
use triage_app_lib::endpoints::{Call, EditItem};
use triage_app_lib::launcher::{self, DEV_DATA, DEV_ROOT};

const HOSTILE: &str = "invoice\u{202e}fdp.exe";

fn fixture() -> (PathBuf, PathBuf) {
    let base = std::env::temp_dir().join(format!("triage-app-e2e-{}", std::process::id()));
    let root = base.join("root");
    fs::create_dir_all(&root).unwrap();
    let hour_ago = SystemTime::now() - Duration::from_secs(3600);
    for (name, bytes) in [
        ("notes.txt", b"meeting notes about the garden party".as_slice()),
        ("song.mp3", b"ID3\0\0\0\0\0\0\0\0\0\0\0\0\0".as_slice()),
        ("blank.txt", b"".as_slice()),
        ("mystery.qzx", b"nothing anyone recognises".as_slice()),
        (HOSTILE, b"MZ not really a program".as_slice()),
    ] {
        fs::write(root.join(name), bytes).unwrap();
        File::options().write(true).open(root.join(name)).unwrap()
            .set_modified(hour_ago).unwrap();
    }
    (root, base.join("data"))
}

fn files(root: &Path) -> BTreeMap<String, Vec<u8>> {
    let mut found = BTreeMap::new();
    let mut stack = vec![root.to_path_buf()];
    while let Some(dir) = stack.pop() {
        for entry in fs::read_dir(&dir).unwrap() {
            let path = entry.unwrap().path();
            if path.is_dir() {
                stack.push(path);
            } else {
                let rel = path.strip_prefix(root).unwrap().to_string_lossy().replace('\\', "/");
                found.insert(rel, fs::read(&path).unwrap());
            }
        }
    }
    found
}

fn current(engine: &triage_app_lib::client::Engine) -> Value {
    engine.call(&Call::History).unwrap()["current"].clone()
}

fn wait(engine: &triage_app_lib::client::Engine, what: &str, ok: impl Fn(&Value) -> bool) -> Value {
    let deadline = Instant::now() + Duration::from_secs(180);
    loop {
        let now = current(engine);
        if !now.is_null() && ok(&now) {
            return now;
        }
        assert!(Instant::now() < deadline, "timed out waiting for {what}; current is {now}");
        std::thread::sleep(Duration::from_millis(100));
    }
}

fn waiting_for_approval(now: &Value) -> bool {
    now["state"] == "waiting" && now["waiting_for"] == "approval"
}

fn finished(now: &Value) -> bool {
    now["state"] == "finished"
}

#[test]
fn tidy_edit_approve_follow_explain_and_undo_through_the_host() {
    let (root, data) = fixture();
    let before = files(&root);
    let env = {
        let (root, data) = (root.display().to_string(), data.display().to_string());
        move |name: &str| match name {
            DEV_ROOT => Some(root.clone()),
            DEV_DATA => Some(data.clone()),
            _ => None,
        }
    };
    let plan = launcher::plan(launcher::Build::Debug, &env).expect("a launch plan for temporary folders");
    let mut running = launcher::launch(&plan).expect("the engine starts and shakes hands");
    let engine = &running.engine;

    // Rule-only, so no Ollama is started or asked.
    let settings = engine.call(&Call::SettingsSetMode { mode: "rules".into() }).unwrap();
    assert_eq!(settings["mode"], "rules");

    let started = engine.call(&Call::Start).unwrap();
    let run_id = started["run_id"].as_str().unwrap().to_string();
    wait(engine, "the plan", waiting_for_approval);
    assert_eq!(files(&root), before, "nothing moves before approval");

    let first = engine.call(&Call::Plan).unwrap();
    let lines = first["lines"].as_array().unwrap();
    assert_eq!(lines.len(), 5);
    let names: Vec<&str> = lines.iter().map(|l| l["untrusted_name"].as_str().unwrap()).collect();
    assert!(names.contains(&HOSTILE), "the name arrives exactly as it is, labelled untrusted");
    let notes = lines.iter().find(|l| l["untrusted_name"] == "notes.txt").unwrap();
    assert_ne!(notes["action"], "keep");

    // One edit round: keep the notes where they are.
    engine.call(&Call::Edit {
        plan_id: first["plan_id"].as_str().unwrap().into(),
        digest: first["digest"].as_str().unwrap().into(),
        edits: vec![EditItem { line_no: notes["line_no"].as_u64().unwrap() as u32,
                               action: "keep".into(), category: None, subfolder: None }],
    }).unwrap();
    wait(engine, "the edited plan", |now| waiting_for_approval(now) && now["edit_rounds"] == 1);
    let second = engine.call(&Call::Plan).unwrap();
    assert_ne!(second["plan_id"], first["plan_id"]);
    let kept = second["lines"].as_array().unwrap().iter()
        .find(|l| l["untrusted_name"] == "notes.txt").unwrap();
    assert_eq!(kept["action"], "keep");

    // The plan shown before the edit can no longer be approved.
    let stale = engine.call(&Call::Approve {
        plan_id: first["plan_id"].as_str().unwrap().into(),
        digest: first["digest"].as_str().unwrap().into(),
        second_confirmation: None,
    }).unwrap_err();
    assert_eq!(stale.status, 409, "{}", stale.message);
    assert_eq!(files(&root), before);

    engine.call(&Call::Approve {
        plan_id: second["plan_id"].as_str().unwrap().into(),
        digest: second["digest"].as_str().unwrap().into(),
        second_confirmation: None,
    }).unwrap();
    let done = wait(engine, "apply", finished);
    assert_eq!(done["status"], "applied", "{done}");
    assert_ne!(files(&root), before);

    // The event stream: every entry, and no name and no free text.
    let mut events = Vec::new();
    engine.clone_for_stream().follow(|e| events.push(e), || true).unwrap();
    let journal: Vec<_> = events.iter().filter(|e| e.kind == "journal").collect();
    assert!(journal.iter().any(|e| e.data.contains("\"move_done\"")));
    for event in &events {
        assert!(!event.data.contains("notes.txt") && !event.data.contains("fdp.exe"), "{event:?}");
        assert!(!event.data.contains("\"input\"") && !event.data.contains("\"output\""));
    }

    // History: outcomes, and Why?
    let run = engine.call(&Call::RunLines { run_id: run_id.clone() }).unwrap();
    assert_eq!(run["plan_id"], second["plan_id"]);
    for line in run["lines"].as_array().unwrap() {
        let expected = if line["untrusted_name"] == "notes.txt" { "kept" } else { "moved" };
        assert_eq!(line["outcome"], expected, "{line}");
    }
    let why = engine.call(&Call::Why { run_id: run_id.clone(), line_no: 1 }).unwrap();
    assert!(!why["why"].as_str().unwrap().is_empty());

    // Undo puts every file back, byte for byte.
    engine.call(&Call::Undo { run_id: run_id.clone(), file_ids: None }).unwrap();
    let undone = wait(engine, "undo", |now| finished(now) && now["task"] == "undo");
    assert!(undone["error"].is_null(), "{undone}");
    let after = files(&root);
    for (name, bytes) in &before {
        assert_eq!(after.get(name), Some(bytes), "{name} is not back as it was");
    }
    let run = engine.call(&Call::RunLines { run_id }).unwrap();
    assert_eq!(run["status"], "undone");

    // The engine stops when the host lets go of its pipe.
    running.shut_down();
    assert!(running.exited(), "the engine outlived the host");
}

#[test]
fn a_debug_launch_without_the_dev_folders_starts_nothing() {
    let err = launcher::plan(launcher::Build::Debug, &|_| None).unwrap_err();
    assert!(err.contains(DEV_ROOT));
}
