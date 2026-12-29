//! TEz desktop shell: hosts the web UI and runs the Python backend as a sidecar (ADR 0001).
//! One instance only: a second launch (`tez <file>`, "Open with", a `tez://` link) hands its
//! arguments to the running window and exits (Task 22, ADR 0017).

mod backend;
#[cfg(windows)]
mod job;
mod libraries;
mod open;

use std::path::PathBuf;

use backend::{Backend, BackendStatus, CommandError};
use libraries::RecentLibrary;
use open::{OpenQueue, OpenRequest};
use serde::Serialize;
use tauri::{AppHandle, Manager, RunEvent, State};
use tauri_plugin_deep_link::DeepLinkExt;

#[tauri::command]
fn backend_status(backend: State<'_, Backend>) -> BackendStatus {
    backend.status()
}

#[derive(Serialize)]
struct LibrariesView {
    current: Option<PathBuf>,
    recent: Vec<RecentLibrary>,
}

/// The library open now and the recent ones, for the welcome screen (Task 75).
#[tauri::command]
fn libraries(app: AppHandle, backend: State<'_, Backend>) -> LibrariesView {
    LibrariesView {
        current: backend.library(),
        recent: backend::libraries(&app).recent(),
    }
}

/// Serve `path` (made first with `create`); the result arrives as `backend-status`. Blocking
/// work (waiting for the old backend to stop) runs off the main thread.
#[tauri::command]
async fn open_library(app: AppHandle, path: PathBuf, create: bool) {
    let path = if create {
        libraries::new_library_path(&path)
    } else {
        path
    };
    let _ = tauri::async_runtime::spawn_blocking(move || backend::open(&app, &path, create)).await;
}

/// Stop serving and show the welcome screen.
#[tauri::command]
async fn close_library(app: AppHandle) {
    let _ = tauri::async_runtime::spawn_blocking(move || backend::close(&app)).await;
}

#[tauri::command]
fn forget_library(app: AppHandle, path: PathBuf) {
    backend::forget(&app, &path);
}

/// Unpack a backup into a new folder, then open it.
#[tauri::command]
async fn restore_library(
    app: AppHandle,
    backup: PathBuf,
    folder: PathBuf,
) -> Result<(), CommandError> {
    let folder = libraries::new_library_path(&folder);
    tauri::async_runtime::spawn_blocking(move || {
        backend::restore(&backup, &folder)?;
        backend::open(&app, &folder, false);
        Ok(())
    })
    .await
    .unwrap_or_else(|error| {
        Err(CommandError {
            code: "library.restore_failed".into(),
            params: serde_json::json!({ "reason": error.to_string() }),
        })
    })
}

/// The requests waiting for the UI: from this launch's arguments, or from later launches.
#[tauri::command]
fn take_open_requests(queue: State<'_, OpenQueue>) -> Vec<OpenRequest> {
    queue.take()
}

fn cwd() -> std::path::PathBuf {
    std::env::current_dir().unwrap_or_default()
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        // First, so a second launch is caught before anything else starts.
        .plugin(tauri_plugin_single_instance::init(|app, argv, cwd| {
            let args: Vec<String> = argv.into_iter().skip(1).collect();
            open::deliver(app, open::classify(&args, std::path::Path::new(&cwd)));
        }))
        .plugin(tauri_plugin_deep_link::init())
        // Outside links (DOI, open-access PDFs) open in the user's browser.
        .plugin(tauri_plugin_opener::init())
        // Folder and file pickers for the welcome screen.
        .plugin(tauri_plugin_dialog::init())
        .manage(Backend::new())
        .manage(OpenQueue::default())
        .invoke_handler(tauri::generate_handler![
            backend_status,
            take_open_requests,
            libraries,
            open_library,
            close_library,
            forget_library,
            restore_library
        ])
        .setup(|app| {
            backend::start(app.handle());
            // This launch's own arguments wait until the UI asks for them.
            let args: Vec<String> = std::env::args().skip(1).collect();
            app.state::<OpenQueue>().push(open::classify(&args, &cwd()));
            // On macOS links arrive as events rather than arguments.
            let handle = app.handle().clone();
            app.deep_link().on_open_url(move |event| {
                let urls: Vec<String> = event.urls().into_iter().map(|u| u.to_string()).collect();
                open::deliver(&handle, open::classify(&urls, &cwd()));
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building TEz");

    app.run(|app, event| {
        if let RunEvent::Exit = event {
            app.state::<Backend>().shut_down();
        }
    });
}
