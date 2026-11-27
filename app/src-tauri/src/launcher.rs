//! The host starts the engine and the engine dies with it (D62).
//!
//! M8 is a developer build. A debug build runs the engine from the repository
//! with `uv`, on the temporary folders named by `TRIAGE_DEV_ROOT` and
//! `TRIAGE_DEV_DATA`, and refuses to start without both, so no development
//! run, by a person or an agent, can touch a real Downloads folder. A release
//! build has no packaged engine until M9 and says so.
//!
//! The engine is one known program with fixed arguments and no shell. It is
//! given a pipe on its standard input and `--watch-stdin`: when the host exits
//! or crashes, the operating system closes the pipe and the engine stops.

use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc;
use std::time::{Duration, Instant};

use crate::client::Engine;
use crate::handshake;

pub const DEV_ROOT: &str = "TRIAGE_DEV_ROOT";
pub const DEV_DATA: &str = "TRIAGE_DEV_DATA";
const HANDSHAKE_WAIT: Duration = Duration::from_secs(180);
const EXIT_WAIT: Duration = Duration::from_secs(10);

#[derive(Debug, Clone, PartialEq)]
pub struct LaunchPlan {
    pub program: String,
    pub args: Vec<String>,
    pub cwd: PathBuf,
}

/// The repository root, from where this crate sits (app/src-tauri).
pub fn repo_root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("..").join("..")
}

/// Checks the canonical form; the caller passes the folder on as it was given,
/// because on Windows the canonical form is a `\?\` path, and the engine
/// makes its own check of the same folder (`require_temp_root`).
fn inside_temp(path: &Path) -> Result<PathBuf, String> {
    let temp = std::env::temp_dir().canonicalize()
        .map_err(|e| format!("the temporary folder could not be read: {e}"))?;
    let real = path.canonicalize()
        .map_err(|_| format!("{} does not exist", path.display()))?;
    if real.starts_with(&temp) && real != temp {
        Ok(real)
    } else {
        Err(format!("{} is not inside the temporary folder; a developer build only ever \
                     works on generated fixtures there", path.display()))
    }
}

/// What to run, or why nothing may be run.
pub fn plan(debug: bool, env: &dyn Fn(&str) -> Option<String>) -> Result<LaunchPlan, String> {
    if !debug {
        return Err("This build has no engine yet: the packaged engine comes with the \
                    installer (M9)."
            .into());
    }
    let named = |name: &str| env(name).filter(|v| !v.trim().is_empty());
    let (root, data) = match (named(DEV_ROOT), named(DEV_DATA)) {
        (Some(root), Some(data)) => (root, data),
        _ => {
            return Err(format!(
                "A developer build needs {DEV_ROOT} and {DEV_DATA}, both temporary folders \
                 (for example a fixture built by the eval runner). It never uses a real \
                 Downloads folder."
            ))
        }
    };
    inside_temp(Path::new(&root))?;
    std::fs::create_dir_all(&data).map_err(|e| format!("{DEV_DATA} could not be made: {e}"))?;
    inside_temp(Path::new(&data))?;
    Ok(LaunchPlan {
        program: "uv".into(),
        args: [
            "run", "--offline", "python", "-m", "engine.api.server",
            "--dev-root", root.as_str(), "--data", data.as_str(),
            "--watch-stdin",
        ]
        .iter()
        .map(|s| s.to_string())
        .collect(),
        cwd: repo_root(),
    })
}

pub struct Running {
    child: Child,
    stdin: Option<ChildStdin>,
    pub engine: Engine,
}

impl Running {
    /// Close the pipe, wait for the engine to stop, and kill it if it will not.
    pub fn shut_down(&mut self) {
        drop(self.stdin.take());
        let deadline = Instant::now() + EXIT_WAIT;
        while Instant::now() < deadline {
            if let Ok(Some(_)) = self.child.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }

    pub fn exited(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(Some(_)))
    }
}

impl Drop for Running {
    fn drop(&mut self) {
        self.shut_down();
    }
}

pub fn launch(plan: &LaunchPlan) -> Result<Running, String> {
    let mut command = Command::new(&plan.program);
    command
        .args(&plan.args)
        .current_dir(&plan.cwd)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    let mut child = command.spawn().map_err(|e| format!("the engine could not be started: {e}"))?;
    let stdin = child.stdin.take();
    let stdout = child.stdout.take().ok_or("the engine has no output")?;

    // The first line is the handshake; everything after it is read and
    // dropped, so the pipe never fills.
    let (send, receive) = mpsc::channel();
    std::thread::spawn(move || {
        let mut reader = BufReader::new(stdout);
        let mut line = String::new();
        let first = reader.read_line(&mut line).map(|_| line);
        let _ = send.send(first);
        let mut sink = [0u8; 4096];
        while matches!(reader.read(&mut sink), Ok(n) if n > 0) {}
    });
    let mut running = Running { child, stdin, engine: Engine::new(1, crate::secret::Secret::new(String::new())) };
    let line = match receive.recv_timeout(HANDSHAKE_WAIT) {
        Ok(Ok(line)) if !line.is_empty() => line,
        _ => {
            running.shut_down();
            return Err("the engine did not start".into());
        }
    };
    let shake = handshake::parse(&line).map_err(|e| {
        running.shut_down();
        e
    })?;
    running.engine = Engine::new(shake.port, shake.token);
    Ok(running)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;

    fn env_of(map: HashMap<&'static str, String>) -> impl Fn(&str) -> Option<String> {
        move |name| map.get(name).cloned()
    }

    fn temp_pair(tag: &str) -> (PathBuf, PathBuf) {
        let base = std::env::temp_dir().join(format!("triage-launch-{tag}-{}", std::process::id()));
        let root = base.join("root");
        std::fs::create_dir_all(&root).unwrap();
        (root, base.join("data"))
    }

    #[test]
    fn a_release_build_starts_nothing_in_m8() {
        let err = plan(false, &|_| None).unwrap_err();
        assert!(err.contains("M9"));
    }

    #[test]
    fn a_debug_build_needs_both_dev_folders() {
        let (root, data) = temp_pair("both");
        for env in [
            HashMap::new(),
            HashMap::from([(DEV_ROOT, root.display().to_string())]),
            HashMap::from([(DEV_DATA, data.display().to_string())]),
            HashMap::from([(DEV_ROOT, " ".to_string()), (DEV_DATA, data.display().to_string())]),
        ] {
            let err = plan(true, &env_of(env)).unwrap_err();
            assert!(err.contains(DEV_ROOT) && err.contains("never uses a real"), "{err}");
        }
    }

    #[test]
    fn a_folder_outside_the_temporary_folder_is_refused() {
        let (_, data) = temp_pair("outside");
        let home = std::env::var(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).unwrap();
        for root in [home.clone(), repo_root().display().to_string()] {
            let env = HashMap::from([(DEV_ROOT, root.clone()), (DEV_DATA, data.display().to_string())]);
            let err = plan(true, &env_of(env)).unwrap_err();
            assert!(err.contains("not inside the temporary folder"), "{root}: {err}");
        }
        let temp = std::env::temp_dir().display().to_string();
        let env = HashMap::from([(DEV_ROOT, temp), (DEV_DATA, data.display().to_string())]);
        assert!(plan(true, &env_of(env)).is_err(), "the temporary folder itself is refused");
    }

    #[test]
    fn the_engine_is_one_known_program_with_fixed_arguments() {
        let (root, data) = temp_pair("args");
        let env = HashMap::from([(DEV_ROOT, root.display().to_string()),
                                 (DEV_DATA, data.display().to_string())]);
        let p = plan(true, &env_of(env)).unwrap();
        assert_eq!(p.program, "uv");
        assert_eq!(&p.args[..5], &["run", "--offline", "python", "-m", "engine.api.server"]);
        assert_eq!(p.args[5], "--dev-root");
        assert_eq!(p.args[7], "--data");
        assert_eq!(p.args.last().unwrap(), "--watch-stdin");
        assert_eq!(p.args.len(), 10);
        assert!(p.cwd.join("engine").join("api").join("server.py").exists());
    }
}
