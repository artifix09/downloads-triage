//! The host starts the engine and the engine dies with it (D62).
//!
//! A debug build runs the engine from the repository with `uv`, on the
//! temporary folders named by `TRIAGE_DEV_ROOT` and `TRIAGE_DEV_DATA`, and
//! refuses to start without both, so no development run, by a person or an
//! agent, can touch a real Downloads folder.
//!
//! A release build (M9, D68) runs the packaged runtime the installer put among
//! the app's resources: `engine-runtime\python.exe -I -m engine.api.server`,
//! with `%LOCALAPPDATA%\Triage` as its data folder (D58). It passes no dev
//! root, so the engine works on the person's Downloads (the Known Folder), and
//! it ignores the dev variables entirely.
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
pub const RUNTIME_DIR: &str = "engine-runtime";
pub const DATA_DIR_NAME: &str = "Triage";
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

/// Which kind of build is starting the engine.
pub enum Build {
    Debug,
    /// The folder the installer put the app's resources in.
    Release { resources: Option<PathBuf> },
}

fn runtime_python(runtime: &Path) -> PathBuf {
    if cfg!(windows) { runtime.join("python.exe") } else { runtime.join("bin").join("python3") }
}

/// A release build: the packaged runtime, the person's data folder, no dev root.
fn release_plan(resources: Option<PathBuf>, env: &dyn Fn(&str) -> Option<String>)
    -> Result<LaunchPlan, String> {
    let resources = resources.ok_or("the app's files could not be found; reinstall it")?;
    let runtime = resources.join(RUNTIME_DIR);
    let python = runtime_python(&runtime);
    if !python.is_file() {
        return Err("the app's engine is missing; reinstall the app".into());
    }
    let local = env("LOCALAPPDATA").filter(|v| !v.trim().is_empty())
        .ok_or("the local application data folder is not set")?;
    let data = Path::new(&local).join(DATA_DIR_NAME);
    Ok(LaunchPlan {
        program: python.display().to_string(),
        args: vec![
            "-I".into(), "-m".into(), "engine.api.server".into(),
            "--data".into(), data.display().to_string(),
            "--watch-stdin".into(),
        ],
        cwd: runtime,
    })
}

/// What to run, or why nothing may be run.
pub fn plan(build: Build, env: &dyn Fn(&str) -> Option<String>) -> Result<LaunchPlan, String> {
    if let Build::Release { resources } = build {
        return release_plan(resources, env);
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

    fn release_resources(tag: &str, with_runtime: bool) -> PathBuf {
        let base = std::env::temp_dir().join(format!("triage-release-{tag}-{}", std::process::id()));
        let runtime = base.join(RUNTIME_DIR);
        std::fs::create_dir_all(runtime.join("bin")).unwrap();
        if with_runtime {
            std::fs::write(runtime_python(&runtime), b"").unwrap();
        }
        base
    }

    #[test]
    fn a_release_build_runs_the_packaged_runtime_isolated_on_the_persons_data_folder() {
        let resources = release_resources("ok", true);
        let local = std::env::temp_dir().join("someone-local").display().to_string();
        let env = HashMap::from([("LOCALAPPDATA", local.clone())]);
        let p = plan(Build::Release { resources: Some(resources.clone()) }, &env_of(env)).unwrap();
        assert_eq!(PathBuf::from(&p.program), runtime_python(&resources.join(RUNTIME_DIR)));
        assert_eq!(&p.args[..3], &["-I", "-m", "engine.api.server"]);
        assert_eq!(p.args[3], "--data");
        assert_eq!(PathBuf::from(&p.args[4]), Path::new(&local).join(DATA_DIR_NAME));
        assert_eq!(p.args.last().unwrap(), "--watch-stdin");
        assert_eq!(p.args.len(), 6);
        assert_eq!(p.cwd, resources.join(RUNTIME_DIR));
    }

    #[test]
    fn a_release_build_ignores_the_dev_folders() {
        let resources = release_resources("ignore", true);
        let (root, data) = temp_pair("ignored");
        let env = HashMap::from([("LOCALAPPDATA", "L".to_string()),
                                 (DEV_ROOT, root.display().to_string()),
                                 (DEV_DATA, data.display().to_string())]);
        let p = plan(Build::Release { resources: Some(resources) }, &env_of(env)).unwrap();
        assert!(!p.args.iter().any(|a| a == "--dev-root"));
        assert!(!p.args.iter().any(|a| a.contains(&root.display().to_string())));
    }

    #[test]
    fn a_release_build_with_no_runtime_or_no_data_folder_starts_nothing() {
        let env = HashMap::from([("LOCALAPPDATA", "L".to_string())]);
        let missing = release_resources("missing", false);
        let err = plan(Build::Release { resources: Some(missing) }, &env_of(env.clone())).unwrap_err();
        assert!(err.contains("reinstall"), "{err}");
        assert!(plan(Build::Release { resources: None }, &env_of(env)).is_err());
        let present = release_resources("nodata", true);
        let err = plan(Build::Release { resources: Some(present) }, &env_of(HashMap::new())).unwrap_err();
        assert!(err.contains("data folder"), "{err}");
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
            let err = plan(Build::Debug, &env_of(env)).unwrap_err();
            assert!(err.contains(DEV_ROOT) && err.contains("never uses a real"), "{err}");
        }
    }

    #[test]
    fn a_folder_outside_the_temporary_folder_is_refused() {
        let (_, data) = temp_pair("outside");
        let home = std::env::var(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).unwrap();
        for root in [home.clone(), repo_root().display().to_string()] {
            let env = HashMap::from([(DEV_ROOT, root.clone()), (DEV_DATA, data.display().to_string())]);
            let err = plan(Build::Debug, &env_of(env)).unwrap_err();
            assert!(err.contains("not inside the temporary folder"), "{root}: {err}");
        }
        let temp = std::env::temp_dir().display().to_string();
        let env = HashMap::from([(DEV_ROOT, temp), (DEV_DATA, data.display().to_string())]);
        assert!(plan(Build::Debug, &env_of(env)).is_err(), "the temporary folder itself is refused");
    }

    #[test]
    fn the_engine_is_one_known_program_with_fixed_arguments() {
        let (root, data) = temp_pair("args");
        let env = HashMap::from([(DEV_ROOT, root.display().to_string()),
                                 (DEV_DATA, data.display().to_string())]);
        let p = plan(Build::Debug, &env_of(env)).unwrap();
        assert_eq!(p.program, "uv");
        assert_eq!(&p.args[..5], &["run", "--offline", "python", "-m", "engine.api.server"]);
        assert_eq!(p.args[5], "--dev-root");
        assert_eq!(p.args[7], "--data");
        assert_eq!(p.args.last().unwrap(), "--watch-stdin");
        assert_eq!(p.args.len(), 10);
        assert!(p.cwd.join("engine").join("api").join("server.py").exists());
    }
}
