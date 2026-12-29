//! The libraries this user has opened: the last one (opened again at start-up) and a short
//! list of recent ones for the welcome screen (Task 75). Kept in `libraries.json` in the app's
//! config folder; it holds paths only, never anything from inside a library.

use std::fs;
use std::io;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};

const MAX_RECENT: usize = 8;
/// A folder is a library when it holds this file (backend: `library/service.py`).
const DATABASE_FILE: &str = "library.sqlite";

#[derive(Serialize, Deserialize, Default, Clone, Debug, PartialEq)]
pub struct Libraries {
    pub last: Option<PathBuf>,
    pub recent: Vec<PathBuf>,
}

/// A recent library as the welcome screen lists it.
#[derive(Serialize, Clone, Debug, PartialEq)]
pub struct RecentLibrary {
    pub path: PathBuf,
    /// False when the folder was moved, deleted or is on a drive that is not connected.
    pub exists: bool,
}

pub fn is_library(path: &Path) -> bool {
    path.join(DATABASE_FILE).is_file()
}

/// Where a new library goes when the user picks `folder`: the folder itself when it is missing,
/// empty or already a library; otherwise a `TEz Library` folder inside it (picking Documents
/// makes Documents\TEz Library instead of failing with "the folder is not empty").
pub fn new_library_path(folder: &Path) -> PathBuf {
    let empty = fs::read_dir(folder)
        .map(|mut entries| entries.next().is_none())
        .unwrap_or(true);
    if empty || is_library(folder) {
        folder.to_path_buf()
    } else {
        folder.join("TEz Library")
    }
}

/// Windows paths ignore case; elsewhere they do not.
fn same_path(a: &Path, b: &Path) -> bool {
    if cfg!(windows) {
        a.to_string_lossy().to_lowercase() == b.to_string_lossy().to_lowercase()
    } else {
        a == b
    }
}

impl Libraries {
    /// The saved list; a missing or unreadable file is an empty list, never an error.
    pub fn load(file: &Path) -> Self {
        match fs::read_to_string(file) {
            Ok(text) => serde_json::from_str(&text).unwrap_or_else(|error| {
                eprintln!("tez: ignoring {}: {error}", file.display());
                Libraries::default()
            }),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Libraries::default(),
            Err(error) => {
                eprintln!("tez: cannot read {}: {error}", file.display());
                Libraries::default()
            }
        }
    }

    pub fn save(&self, file: &Path) -> io::Result<()> {
        if let Some(folder) = file.parent() {
            fs::create_dir_all(folder)?;
        }
        let text = serde_json::to_string_pretty(self).map_err(io::Error::other)?;
        // Written beside, then moved: a crash never leaves half a file.
        let tmp = file.with_extension("json.tmp");
        fs::write(&tmp, text)?;
        fs::rename(&tmp, file)
    }

    /// `path` was opened: it becomes the last library and the first of the recent ones.
    pub fn remember(&mut self, path: &Path) {
        self.recent.retain(|p| !same_path(p, path));
        self.recent.insert(0, path.to_path_buf());
        self.recent.truncate(MAX_RECENT);
        self.last = Some(path.to_path_buf());
    }

    /// Take `path` off the list (the welcome screen's "remove from list").
    pub fn forget(&mut self, path: &Path) {
        self.recent.retain(|p| !same_path(p, path));
        if self
            .last
            .as_deref()
            .is_some_and(|last| same_path(last, path))
        {
            self.last = None;
        }
    }

    /// The library to open at start-up: the last one, if it is still there.
    pub fn startup(&self) -> Option<PathBuf> {
        self.last.clone().filter(|path| is_library(path))
    }

    pub fn recent(&self) -> Vec<RecentLibrary> {
        self.recent
            .iter()
            .map(|path| RecentLibrary {
                path: path.clone(),
                exists: is_library(path),
            })
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("tez-libs-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn remembering_moves_a_library_to_the_front_once() {
        let mut libs = Libraries::default();
        libs.remember(Path::new("/a"));
        libs.remember(Path::new("/b"));
        libs.remember(Path::new("/a"));
        assert_eq!(libs.recent, vec![PathBuf::from("/a"), PathBuf::from("/b")]);
        assert_eq!(libs.last, Some(PathBuf::from("/a")));
    }

    #[test]
    fn the_list_keeps_the_newest_eight() {
        let mut libs = Libraries::default();
        for i in 0..10 {
            libs.remember(&PathBuf::from(format!("/lib{i}")));
        }
        assert_eq!(libs.recent.len(), MAX_RECENT);
        assert_eq!(libs.recent[0], PathBuf::from("/lib9"));
        assert_eq!(libs.recent[7], PathBuf::from("/lib2"));
    }

    #[test]
    #[cfg(windows)]
    fn windows_paths_match_whatever_their_case() {
        let mut libs = Libraries::default();
        libs.remember(Path::new(r"C:\Users\Me\TEz Library"));
        libs.remember(Path::new(r"c:\users\me\tez library"));
        assert_eq!(libs.recent.len(), 1);
    }

    #[test]
    fn forgetting_the_last_one_means_no_library_at_start_up() {
        let mut libs = Libraries::default();
        libs.remember(Path::new("/a"));
        libs.forget(Path::new("/a"));
        assert_eq!(libs, Libraries::default());
    }

    #[test]
    fn start_up_skips_a_library_that_is_gone() {
        let dir = temp("startup");
        let library = dir.join("Lib");
        fs::create_dir_all(&library).unwrap();
        fs::write(library.join(DATABASE_FILE), b"").unwrap();
        let mut libs = Libraries::default();
        libs.remember(&dir.join("Gone"));
        libs.remember(&library);
        assert_eq!(libs.startup(), Some(library.clone()));
        let listed: Vec<bool> = libs.recent().iter().map(|r| r.exists).collect();
        assert_eq!(listed, vec![true, false]);

        libs.remember(&dir.join("Gone"));
        assert_eq!(libs.startup(), None);
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn a_new_library_goes_inside_a_folder_that_has_other_things() {
        let dir = temp("new");
        assert_eq!(new_library_path(&dir), dir, "empty folder");
        assert_eq!(new_library_path(&dir.join("Missing")), dir.join("Missing"));
        fs::write(dir.join("notes.txt"), b"x").unwrap();
        assert_eq!(new_library_path(&dir), dir.join("TEz Library"));
        fs::write(dir.join(DATABASE_FILE), b"").unwrap();
        assert_eq!(new_library_path(&dir), dir, "already a library");
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn the_list_survives_a_restart_and_a_broken_file_is_ignored() {
        let dir = temp("save");
        let file = dir.join("libraries.json");
        let mut libs = Libraries::default();
        libs.remember(Path::new("/a"));
        libs.save(&file).unwrap();
        assert_eq!(Libraries::load(&file), libs);

        fs::write(&file, b"{not json").unwrap();
        assert_eq!(Libraries::load(&file), Libraries::default());
        assert_eq!(
            Libraries::load(&dir.join("missing.json")),
            Libraries::default()
        );
        fs::remove_dir_all(&dir).unwrap();
    }
}
