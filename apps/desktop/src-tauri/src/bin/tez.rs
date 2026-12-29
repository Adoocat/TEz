//! `tez`: TEz from a terminal (plan, "Terminal ve sistem entegrasyonu"; Task 72).
//!
//! A console program, because a Windows GUI program cannot write to the terminal it was
//! started from. It does no work itself and only decides where a command goes:
//!
//! - **Headless commands** (`search`, `import`, `add`, `export`, `list`, `jobs`, `backup`,
//!   `prisma`, and global options such as `--library`, `--json`, `--help`) go to the bundled
//!   `tez-backend cli`. Its output and exit code come straight back: `0` done, `1` failed,
//!   `2` partly done.
//! - **Window commands** (`tez`, `tez .`, `tez <folder>`, `tez <file.pdf|.bib|.ris>`, `tez://`
//!   links) start the TEz app with the arguments, paths made absolute. A second launch is
//!   handed to the open window by the single-instance plugin (Task 22). `tez` returns at once,
//!   with `0`.
//! - `tez --version` answers here, without starting Python.
//!
//! In the installed app `tez` is in `bin\` (the only folder put on the PATH), one level
//! below `TEz` and `tez-backend` (Task 73); in a cargo build folder they sit side by side. A
//! debug build runs the backend from the source tree with uv, as the desktop app does.

use std::env;
use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, Stdio};

/// The backend's terminal commands (`tez.cli.main`).
const HEADLESS: &[&str] = &[
    "search", "import", "add", "export", "list", "jobs", "backup", "prisma", "help",
];
const EXIT_FAILED: u8 = 1;

#[derive(Debug, PartialEq)]
enum Route {
    Version,
    Cli(Vec<String>),
    Window(Vec<String>),
}

fn route(args: Vec<String>) -> Route {
    match args.first().map(String::as_str) {
        None => Route::Window(args),
        Some("--version" | "-V") if args.len() == 1 => Route::Version,
        Some(first) if first.starts_with('-') || HEADLESS.contains(&first) => Route::Cli(args),
        Some(_) => Route::Window(args),
    }
}

/// Paths absolute against the caller's folder; links and options as they are.
fn absolute(args: &[String], cwd: &Path) -> Vec<OsString> {
    args.iter()
        .map(|arg| {
            if arg.starts_with('-') || arg.to_ascii_lowercase().starts_with("tez:") {
                OsString::from(arg)
            } else {
                let path = Path::new(arg);
                let joined = if path.is_absolute() {
                    path.to_path_buf()
                } else {
                    cwd.join(path)
                };
                joined.into_os_string()
            }
        })
        .collect()
}

fn exe_name(stem: &str) -> String {
    if cfg!(windows) {
        format!("{stem}.exe")
    } else {
        stem.to_string()
    }
}

/// `stem` in this program's folder, or in the folder above it (the installed `bin\`).
fn beside_me(stem: &str) -> Option<PathBuf> {
    find_beside(&env::current_exe().ok()?, stem)
}

/// `stem` next to `me` or one folder up, never `me` itself: Windows file names ignore case,
/// so `TEz.exe` next to `tez.exe` is `tez.exe`, and starting it would start this program again.
fn find_beside(me: &Path, stem: &str) -> Option<PathBuf> {
    let myself = me.canonicalize().ok();
    let here = me.parent()?;
    let found = [Some(here), here.parent()]
        .into_iter()
        .flatten()
        .map(|folder| folder.join(exe_name(stem)))
        .filter(|path| path.is_file())
        .find(|path| path.canonicalize().ok() != myself);
    found
}

fn fail(message: &str) -> ExitCode {
    eprintln!("tez: {message}");
    ExitCode::from(EXIT_FAILED)
}

fn backend_cli(args: &[String]) -> Command {
    if cfg!(debug_assertions) && beside_me("tez-backend").is_none() {
        let backend = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../backend");
        let mut command = Command::new("uv");
        command
            .args(["run", "--quiet", "--project"])
            .arg(backend)
            .arg("tez-backend");
        command.arg("cli").args(args);
        return command;
    }
    let path = beside_me("tez-backend").unwrap_or_else(|| PathBuf::from(exe_name("tez-backend")));
    let mut command = Command::new(path);
    command.arg("cli").args(args);
    command
}

fn run_cli(args: &[String]) -> ExitCode {
    match backend_cli(args).status() {
        Ok(status) => match status.code() {
            Some(code) => ExitCode::from(u8::try_from(code).unwrap_or(EXIT_FAILED)),
            None => ExitCode::from(EXIT_FAILED),
        },
        Err(error) => fail(&format!("cannot start the TEz backend: {error}")),
    }
}

fn open_window(args: &[String]) -> ExitCode {
    // `TEz` once installed; `tez-desktop` in a cargo build folder.
    let Some(app) = beside_me("TEz").or_else(|| beside_me("tez-desktop")) else {
        return fail("the TEz app was not found next to this program");
    };
    let cwd = env::current_dir().unwrap_or_default();
    match Command::new(app)
        .args(absolute(args, &cwd))
        .current_dir(&cwd)
        // Not the terminal's handles: a script waiting on `tez` would wait for the window.
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
    {
        Ok(_) => ExitCode::SUCCESS,
        Err(error) => fail(&format!("cannot start TEz: {error}")),
    }
}

fn main() -> ExitCode {
    match route(env::args().skip(1).collect()) {
        Route::Version => {
            println!("tez {}", env!("CARGO_PKG_VERSION"));
            ExitCode::SUCCESS
        }
        Route::Cli(args) => run_cli(&args),
        Route::Window(args) => open_window(&args),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn args(list: &[&str]) -> Vec<String> {
        list.iter().map(|s| s.to_string()).collect()
    }

    #[test]
    fn plain_tez_opens_the_window() {
        assert_eq!(route(vec![]), Route::Window(vec![]));
    }

    #[test]
    fn version_answers_here() {
        assert_eq!(route(args(&["--version"])), Route::Version);
        assert_eq!(route(args(&["-V"])), Route::Version);
    }

    #[test]
    fn commands_and_options_go_to_the_backend() {
        for line in [
            &["search", "code review"][..],
            &["list", "--json"],
            &["backup"],
            &["prisma", "-r", "SLR"],
            &["--library", "D:/Lib", "jobs"],
            &["--help"],
            &["--version", "--json"],
        ] {
            assert_eq!(route(args(line)), Route::Cli(args(line)), "{line:?}");
        }
    }

    #[test]
    fn files_folders_and_links_open_the_window() {
        for line in [
            &["."][..],
            &["paper.pdf"],
            &["refs.bib", "more.ris"],
            &["tez://reader/abc?page=4"],
        ] {
            assert_eq!(route(args(line)), Route::Window(args(line)), "{line:?}");
        }
    }

    #[test]
    fn the_app_is_found_one_folder_up_and_never_this_program() {
        let root = env::temp_dir().join(format!("tez-find-{}", std::process::id()));
        let bin = root.join("bin");
        std::fs::create_dir_all(&bin).unwrap();
        let me = bin.join(exe_name("tez"));
        std::fs::write(&me, b"console").unwrap();
        std::fs::write(root.join(exe_name("TEz")), b"app").unwrap();
        std::fs::write(root.join(exe_name("tez-backend")), b"backend").unwrap();

        // On Windows bin\TEz.exe is this very file; the app is the one a folder up.
        let app = find_beside(&me, "TEz").map(|p| std::fs::read(p).unwrap());
        let backend = find_beside(&me, "tez-backend").map(|p| std::fs::read(p).unwrap());
        std::fs::remove_dir_all(&root).unwrap();

        assert_eq!(app.as_deref(), Some(&b"app"[..]));
        assert_eq!(backend.as_deref(), Some(&b"backend"[..]));
    }

    #[test]
    fn paths_become_absolute_and_links_stay() {
        let cwd = Path::new(if cfg!(windows) { "C:\\work" } else { "/work" });
        let out = absolute(&args(&["paper.pdf", "tez://library", "--x"]), cwd);
        assert_eq!(out[0], cwd.join("paper.pdf").into_os_string());
        assert_eq!(out[1], OsString::from("tez://library"));
        assert_eq!(out[2], OsString::from("--x"));
    }
}
