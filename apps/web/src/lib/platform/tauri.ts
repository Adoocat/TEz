// Desktop mode. The Rust shell starts the backend (apps/desktop/src-tauri/src/backend.rs),
// passes it a token over stdin and reports its state. The state may change before this
// code subscribes, so subscribe first, then ask for the current state (ADR 0001).
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { open as openDialog } from "@tauri-apps/plugin-dialog";
import { openUrl } from "@tauri-apps/plugin-opener";

import type {
  BackendError,
  BackendState,
  LibraryList,
  LibraryManager,
  OpenRequest,
  Platform,
} from "./types";
import { copyToClipboard, saveTextFile } from "./files";

type ShellStatus =
  | { status: "choose_library" }
  | { status: "starting" }
  | { status: "ready"; port: number; token: string }
  | { status: "failed"; code: string; params: Record<string, unknown> };

export function fromShell(status: ShellStatus): BackendState {
  switch (status.status) {
    case "choose_library":
      return { status: "choose_library" };
    case "starting":
      return { status: "starting" };
    case "ready":
      return {
        status: "ready",
        connection: { baseUrl: `http://127.0.0.1:${String(status.port)}`, token: status.token },
      };
    case "failed": {
      const error: BackendError = { code: status.code, params: status.params };
      return { status: "failed", error };
    }
  }
}

export function isTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

// apps/desktop/src-tauri/src/lib.rs: libraries, open_library, close_library, forget_library,
// restore_library. The pickers are the dialog plugin's (capabilities: dialog:allow-open).
const tauriLibraries: LibraryManager = {
  list: () => invoke<LibraryList>("libraries"),
  open: (path, options) => invoke("open_library", { path, create: options?.create ?? false }),
  close: () => invoke("close_library"),
  forget: (path) => invoke("forget_library", { path }),
  restore: (backup, folder) => invoke("restore_library", { backup, folder }),
  async pickFolder(title) {
    const chosen = await openDialog({ directory: true, multiple: false, title });
    return typeof chosen === "string" ? chosen : null;
  },
  async pickBackup(title) {
    const chosen = await openDialog({
      directory: false,
      multiple: false,
      title,
      filters: [{ name: "TEz backup", extensions: ["zip"] }],
    });
    return typeof chosen === "string" ? chosen : null;
  },
};

export const tauriPlatform: Platform = {
  kind: "tauri",
  connectBackend(onChange) {
    let active = true;
    const unlisten = listen<ShellStatus>("backend-status", (event) => {
      if (active) onChange(fromShell(event.payload));
    });
    void unlisten.then(async () => {
      const current = await invoke<ShellStatus>("backend_status");
      if (active) onChange(fromShell(current));
    });
    return () => {
      active = false;
      void unlisten.then((stop) => {
        stop();
      });
    };
  },
  onOpenRequests(handle) {
    // The event is only a nudge: requests are taken from the shell's queue, so those from
    // start-up and those from a later `tez <file>` arrive the same way, and none twice.
    // Taken requests are always handled, even if this subscription has just been undone: the
    // queue no longer holds them, so dropping them would lose them (React StrictMode
    // subscribes, unsubscribes and subscribes again on start-up).
    const take = async () => {
      const requests = await invoke<OpenRequest[]>("take_open_requests");
      if (requests.length > 0) handle(requests);
    };
    const unlisten = listen("open-requests", () => {
      void take();
    });
    void unlisten.then(take);
    return () => {
      void unlisten.then((stop) => {
        stop();
      });
    };
  },
  // The opener plugin hands the link to the OS default browser. Its permission is limited to
  // http(s) URLs (apps/desktop/src-tauri/capabilities/default.json).
  openExternal: (url) => openUrl(url),
  copyText: copyToClipboard,
  saveFile: saveTextFile,
  libraries: tauriLibraries,
};
