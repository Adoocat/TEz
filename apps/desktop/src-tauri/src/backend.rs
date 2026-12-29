//! Starts the Python backend and reports its state to the UI (ADR 0001).
//!
//! Contract with `tez-backend serve --token-stdin`: we write a fresh token as the first stdin
//! line (never argv or env, which other processes can read); it answers on stdout with
//! `TEZ_READY {"port": N}` or `TEZ_ERROR {"code": ..., "params": {...}}`, and shuts down
//! when its stdin closes. The UI asks with the `backend_status` command and follows the
//! `backend-status` event.
//!
//! Which library is served is chosen here (Task 75): the last one opened, or none, and then
//! the UI's welcome screen picks one. Switching libraries restarts the backend, not the app.

use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::mpsc::{channel, Receiver};
use std::sync::Mutex;
use std::time::Duration;

use serde::Serialize;
use serde_json::{json, Value};
use tauri::{AppHandle, Emitter, Manager};

use crate::libraries::Libraries;

#[derive(Serialize, Clone, Debug, PartialEq)]
#[serde(tag = "status", rename_all = "snake_case")]
pub enum BackendStatus {
    /// No library is open: the UI shows the welcome screen.
    ChooseLibrary,
    Starting,
    Ready {
        port: u16,
        token: String,
    },
    Failed {
        code: String,
        params: Value,
    },
}

impl BackendStatus {
    fn failed(code: &str, params: Value) -> Self {
        BackendStatus::Failed {
            code: code.to_string(),
            params,
        }
    }
}

/// What a line on the backend's stdout means, if anything.
pub fn parse_handshake(line: &str, token: &str) -> Option<BackendStatus> {
    let line = line.trim();
    if let Some(payload) = line.strip_prefix("TEZ_READY ") {
        let port = serde_json::from_str::<Value>(payload).ok()?["port"].as_u64()?;
        return Some(BackendStatus::Ready {
            port: u16::try_from(port).ok()?,
            token: token.to_string(),
        });
    }
    if let Some(payload) = line.strip_prefix("TEZ_ERROR ") {
        let value: Value = serde_json::from_str(payload).ok()?;
        let code = value["code"].as_str()?.to_string();
        let params = value.get("params").cloned().unwrap_or_else(|| json!({}));
        return Some(BackendStatus::Failed { code, params });
    }
    None
}

pub struct Backend {
    status: Mutex<BackendStatus>,
    /// The library being served or started, if any.
    library: Mutex<Option<PathBuf>>,
    // Kept open while the backend runs: closing it tells the backend to shut down.
    stdin: Mutex<Option<ChildStdin>>,
    /// Signalled once the running backend has exited (its reader thread sends it).
    exited: Mutex<Option<Receiver<()>>>,
    /// Bumped on every start: a stopped backend's last words must not overwrite the new state.
    generation: AtomicU64,
    #[cfg(windows)]
    job: Option<crate::job::Job>,
}

impl Backend {
    pub fn new() -> Self {
        Backend {
            status: Mutex::new(BackendStatus::Starting),
            library: Mutex::new(None),
            stdin: Mutex::new(None),
            exited: Mutex::new(None),
            generation: AtomicU64::new(0),
            #[cfg(windows)]
            job: match crate::job::Job::new() {
                Ok(job) => Some(job),
                Err(error) => {
                    eprintln!("tez: cannot create a job object: {error}");
                    None
                }
            },
        }
    }

    pub fn status(&self) -> BackendStatus {
        self.status.lock().unwrap().clone()
    }

    pub fn library(&self) -> Option<PathBuf> {
        self.library.lock().unwrap().clone()
    }

    /// Graceful shutdown: EOF on stdin. The job object covers crashes and forced kills.
    pub fn shut_down(&self) {
        self.stdin.lock().unwrap().take();
    }

    /// Shut the running backend down and wait until it has let go of its library.
    fn stop(&self) {
        self.generation.fetch_add(1, Ordering::SeqCst);
        self.shut_down();
        if let Some(exited) = self.exited.lock().unwrap().take() {
            if exited.recv_timeout(STOP_TIMEOUT).is_err() {
                eprintln!("tez: the backend did not stop within {STOP_TIMEOUT:?}");
            }
        }
    }
}

const STOP_TIMEOUT: Duration = Duration::from_secs(15);

fn set_status(app: &AppHandle, status: BackendStatus) {
    *app.state::<Backend>().status.lock().unwrap() = status.clone();
    let _ = app.emit("backend-status", status);
}

fn new_token() -> String {
    let mut buf = [0u8; 32];
    getrandom::fill(&mut buf).expect("OS random generator unavailable");
    buf.iter().map(|b| format!("{b:02x}")).collect()
}

/// `tez-backend <args>`: in debug builds from the source tree with uv, in release builds the
/// bundled one next to the app.
fn backend_program() -> Command {
    if cfg!(debug_assertions) {
        let backend = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../backend");
        let mut c = Command::new("uv");
        c.args(["run", "--project"]).arg(backend).arg("tez-backend");
        c
    } else {
        let exe = std::env::current_exe().unwrap_or_default();
        let name = if cfg!(windows) {
            "tez-backend.exe"
        } else {
            "tez-backend"
        };
        Command::new(exe.with_file_name(name))
    }
}

fn no_window(command: &mut Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(not(windows))]
    let _ = command;
}

fn backend_command(library: &Path, create: bool) -> Command {
    let mut command = backend_program();
    command.args(["serve", "--token-stdin"]);
    if create {
        command.arg("--create");
    }
    command
        .arg("--library")
        .arg(library)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit());
    no_window(&mut command);
    command
}

fn libraries_file(app: &AppHandle) -> PathBuf {
    app.path()
        .app_config_dir()
        .unwrap_or_else(|_| std::env::temp_dir())
        .join("libraries.json")
}

pub fn libraries(app: &AppHandle) -> Libraries {
    Libraries::load(&libraries_file(app))
}

pub fn forget(app: &AppHandle, path: &Path) {
    let mut libraries = libraries(app);
    libraries.forget(path);
    if let Err(error) = libraries.save(&libraries_file(app)) {
        eprintln!("tez: cannot save the library list: {error}");
    }
}

fn remember(app: &AppHandle, path: &Path) {
    let mut libraries = libraries(app);
    libraries.remember(path);
    if let Err(error) = libraries.save(&libraries_file(app)) {
        eprintln!("tez: cannot save the library list: {error}");
    }
}

/// At start-up: `TEZ_LIBRARY` (made if missing; a script or the installer trial picks it), then
/// the last library if it is still there, then in development `backend/.dev/TEz Library`.
/// Otherwise nothing opens and the UI shows the welcome screen.
pub fn start(app: &AppHandle) {
    let chosen = std::env::var_os("TEZ_LIBRARY")
        .filter(|v| !v.is_empty())
        .map(|v| (PathBuf::from(v), true))
        .or_else(|| libraries(app).startup().map(|p| (p, false)))
        .or_else(|| {
            cfg!(debug_assertions).then(|| {
                let dev =
                    Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../backend/.dev/TEz Library");
                (dev, true)
            })
        });
    match chosen {
        Some((library, create)) => spawn(app, &library, create),
        None => set_status(app, BackendStatus::ChooseLibrary),
    }
}

/// Serve another library: the running backend stops first, the window stays.
pub fn open(app: &AppHandle, library: &Path, create: bool) {
    app.state::<Backend>().stop();
    spawn(app, library, create);
}

/// Back to the welcome screen.
pub fn close(app: &AppHandle) {
    let backend = app.state::<Backend>();
    backend.stop();
    *backend.library.lock().unwrap() = None;
    set_status(app, BackendStatus::ChooseLibrary);
}

#[derive(Serialize, Debug, PartialEq)]
pub struct CommandError {
    pub code: String,
    pub params: Value,
}

/// `tez-backend restore <backup> <folder>`: a backup unpacked into a new library folder.
pub fn restore(backup: &Path, folder: &Path) -> Result<(), CommandError> {
    let mut command = backend_program();
    command.arg("restore").arg(backup).arg(folder);
    command.stdin(Stdio::null());
    no_window(&mut command);
    let output = command.output().map_err(|error| CommandError {
        code: "backend.start_failed".into(),
        params: json!({ "reason": error.to_string() }),
    })?;
    if output.status.success() {
        return Ok(());
    }
    Err(restore_error(&String::from_utf8_lossy(&output.stderr)))
}

/// The error from `TEZ_ERROR {"code", "params"}` on stderr, else from the human line
/// `tez-backend: <code>: <details>`.
fn restore_error(stderr: &str) -> CommandError {
    if let Some(BackendStatus::Failed { code, params }) = stderr
        .lines()
        .rev()
        .find_map(|line| parse_handshake(line, ""))
    {
        return CommandError { code, params };
    }
    let line = stderr
        .lines()
        .rev()
        .find_map(|line| line.trim().strip_prefix("tez-backend: "))
        .unwrap_or("");
    match line
        .split_once(": ")
        .or_else(|| (!line.is_empty()).then_some((line, "")))
    {
        Some((code, details)) if code.contains('.') && !code.contains(' ') => CommandError {
            code: code.to_string(),
            params: json!({ "reason": details }),
        },
        _ => CommandError {
            code: "library.restore_failed".into(),
            params: json!({ "reason": stderr.trim() }),
        },
    }
}

fn spawn(app: &AppHandle, library: &Path, create: bool) {
    let backend = app.state::<Backend>();
    let generation = backend.generation.fetch_add(1, Ordering::SeqCst) + 1;
    *backend.library.lock().unwrap() = Some(library.to_path_buf());
    set_status(app, BackendStatus::Starting);

    let token = new_token();
    let mut child: Child = match backend_command(library, create).spawn() {
        Ok(child) => child,
        Err(error) => {
            set_status(
                app,
                BackendStatus::failed(
                    "backend.start_failed",
                    json!({ "reason": error.to_string() }),
                ),
            );
            return;
        }
    };

    #[cfg(windows)]
    if let Some(job) = &backend.job {
        if let Err(error) = job.assign(child.id()) {
            eprintln!("tez: job assignment failed for pid {}: {error}", child.id());
        }
    }

    let mut stdin = child.stdin.take().expect("stdin is piped");
    if let Err(error) = writeln!(stdin, "{token}").and_then(|_| stdin.flush()) {
        set_status(
            app,
            BackendStatus::failed(
                "backend.start_failed",
                json!({ "reason": error.to_string() }),
            ),
        );
        return;
    }
    *backend.stdin.lock().unwrap() = Some(stdin);
    let (done, exited) = channel();
    *backend.exited.lock().unwrap() = Some(exited);

    let stdout = child.stdout.take().expect("stdout is piped");
    let app = app.clone();
    let library = library.to_path_buf();
    std::thread::spawn(move || {
        let current = |app: &AppHandle| {
            app.state::<Backend>().generation.load(Ordering::SeqCst) == generation
        };
        for line in BufReader::new(stdout).lines() {
            let Ok(line) = line else { break };
            if let Some(status) = parse_handshake(&line, &token) {
                if !current(&app) {
                    continue;
                }
                if matches!(status, BackendStatus::Ready { .. }) {
                    remember(&app, &library);
                }
                set_status(&app, status);
            }
        }
        // stdout closed: the backend exited. Unless it said why, or was asked to, report it.
        let code = child.wait().ok().and_then(|s| s.code());
        let _ = done.send(());
        if !current(&app) {
            return;
        }
        let shutting_down = app.state::<Backend>().stdin.lock().unwrap().is_none();
        let status = app.state::<Backend>().status();
        if !shutting_down && !matches!(status, BackendStatus::Failed { .. }) {
            set_status(
                &app,
                BackendStatus::failed("backend.exited", json!({ "exit_code": code })),
            );
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ready_line_gives_port_and_our_token() {
        assert_eq!(
            parse_handshake("TEZ_READY {\"port\": 5123, \"pid\": 9}\n", "tok"),
            Some(BackendStatus::Ready {
                port: 5123,
                token: "tok".into()
            })
        );
    }

    #[test]
    fn error_line_gives_code_and_params() {
        let line = r#"TEZ_ERROR {"code": "library.locked", "params": {"pid": 42}}"#;
        assert_eq!(
            parse_handshake(line, "tok"),
            Some(BackendStatus::Failed {
                code: "library.locked".into(),
                params: json!({"pid": 42})
            })
        );
    }

    #[test]
    fn other_or_broken_lines_are_ignored() {
        assert_eq!(parse_handshake("hello", "tok"), None);
        assert_eq!(parse_handshake("TEZ_READY not-json", "tok"), None);
        assert_eq!(parse_handshake("TEZ_READY {\"port\": 70000}", "tok"), None);
        assert_eq!(parse_handshake("TEZ_ERROR {\"params\": {}}", "tok"), None);
    }

    #[test]
    fn status_serializes_for_the_ui() {
        let ready = serde_json::to_value(BackendStatus::Ready {
            port: 1,
            token: "t".into(),
        })
        .unwrap();
        assert_eq!(ready, json!({"status": "ready", "port": 1, "token": "t"}));
        let starting = serde_json::to_value(BackendStatus::Starting).unwrap();
        assert_eq!(starting, json!({"status": "starting"}));
        let choose = serde_json::to_value(BackendStatus::ChooseLibrary).unwrap();
        assert_eq!(choose, json!({"status": "choose_library"}));
    }

    #[test]
    fn a_failed_restore_gives_the_backends_error_code() {
        let error = restore_error("log line\ntez-backend: backup.invalid: reason bad zip\n");
        assert_eq!(error.code, "backup.invalid");
        assert_eq!(error.params, json!({"reason": "reason bad zip"}));

        let json = "tez-backend: backup.damaged: entry x.zip\n\
                    TEZ_ERROR {\"code\": \"backup.damaged\", \"params\": {\"entry\": \"x.zip\"}}\n";
        let error = restore_error(json);
        assert_eq!(error.code, "backup.damaged");
        assert_eq!(error.params, json!({"entry": "x.zip"}));

        let unknown = restore_error("Traceback (most recent call last):\n  boom");
        assert_eq!(unknown.code, "library.restore_failed");
    }
}
