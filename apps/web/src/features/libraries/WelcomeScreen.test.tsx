// Task 75: the welcome screen and choosing a library in the desktop app.
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "@/app/App";
import type { BackendState, LibraryManager, Platform } from "@/lib/platform";
import { fakeBackend, platformWith } from "@/test/fakeBackend";

function fakeLibraries(overrides: Partial<LibraryManager> = {}) {
  const manager = {
    list: vi.fn<LibraryManager["list"]>(() =>
      Promise.resolve({
        current: null,
        recent: [
          { path: "C:/Lab/TEz Library", exists: true },
          { path: "E:/USB/Old Library", exists: false },
        ],
      }),
    ),
    open: vi.fn<LibraryManager["open"]>(() => Promise.resolve()),
    close: vi.fn<LibraryManager["close"]>(() => Promise.resolve()),
    forget: vi.fn<LibraryManager["forget"]>(() => Promise.resolve()),
    restore: vi.fn<LibraryManager["restore"]>(() => Promise.resolve()),
    pickFolder: vi.fn<LibraryManager["pickFolder"]>(() => Promise.resolve(null)),
    pickBackup: vi.fn<LibraryManager["pickBackup"]>(() => Promise.resolve(null)),
    ...overrides,
  };
  return manager;
}

function desktop(state: BackendState, libraries: LibraryManager): Platform {
  return { ...platformWith(state), kind: "tauri", libraries };
}

beforeEach(() => {
  localStorage.clear();
  window.location.hash = "";
});

describe("the welcome screen", () => {
  it("shows when no library is open, says the data stays local, and lists recent ones", async () => {
    const libraries = fakeLibraries();
    render(<App platform={desktop({ status: "choose_library" }, libraries)} />);

    expect(screen.getByRole("heading", { name: "Welcome to TEz" })).toBeInTheDocument();
    expect(screen.getByText(/stays on this computer/)).toBeInTheDocument();
    const open = await screen.findByRole("button", { name: "Open TEz Library" });
    expect(screen.getByRole("button", { name: "Open Old Library" })).toBeDisabled();
    expect(screen.getByText("not found")).toBeInTheDocument();

    await userEvent.click(open);
    expect(libraries.open).toHaveBeenCalledWith("C:/Lab/TEz Library");
  });

  it("creates a library in the folder picked, and does nothing when the picker is cancelled", async () => {
    const pickFolder = vi
      .fn<LibraryManager["pickFolder"]>()
      .mockResolvedValueOnce(null)
      .mockResolvedValueOnce("C:/Thesis");
    const libraries = fakeLibraries({ pickFolder });
    render(<App platform={desktop({ status: "choose_library" }, libraries)} />);

    const create = screen.getByRole("button", { name: /New library/ });
    await userEvent.click(create);
    expect(libraries.open).not.toHaveBeenCalled();
    await userEvent.click(create);

    await waitFor(() => {
      expect(libraries.open).toHaveBeenCalledWith("C:/Thesis", { create: true });
    });
    expect(pickFolder).toHaveBeenCalledWith("Folder for the new library");
  });

  it("opens an existing library from the folder picker", async () => {
    const libraries = fakeLibraries({ pickFolder: () => Promise.resolve("D:/Shared/Lab") });
    render(<App platform={desktop({ status: "choose_library" }, libraries)} />);

    await userEvent.click(screen.getByRole("button", { name: /Open a library/ }));

    await waitFor(() => {
      expect(libraries.open).toHaveBeenCalledWith("D:/Shared/Lab");
    });
  });

  it("restores a backup into a new folder, and explains a damaged one", async () => {
    const restore = vi
      .fn<LibraryManager["restore"]>()
      .mockRejectedValueOnce({ code: "backup.damaged", params: { entry: "library.sqlite" } })
      .mockResolvedValueOnce(undefined);
    const libraries = fakeLibraries({
      restore,
      pickBackup: () => Promise.resolve("C:/Backups/TEz-backup-20261201T090000Z.zip"),
      pickFolder: () => Promise.resolve("C:/Restored"),
    });
    render(<App platform={desktop({ status: "choose_library" }, libraries)} />);
    const button = screen.getByRole("button", { name: /Restore from backup/ });

    await userEvent.click(button);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The backup is damaged (library.sqlite); nothing was restored.",
    );

    await userEvent.click(button);
    await waitFor(() => {
      expect(restore).toHaveBeenLastCalledWith(
        "C:/Backups/TEz-backup-20261201T090000Z.zip",
        "C:/Restored",
      );
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("takes a library off the recent list", async () => {
    const libraries = fakeLibraries();
    render(<App platform={desktop({ status: "choose_library" }, libraries)} />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Remove Old Library from the list" }),
    );

    expect(libraries.forget).toHaveBeenCalledWith("E:/USB/Old Library");
    await waitFor(() => {
      expect(libraries.list).toHaveBeenCalledTimes(2);
    });
  });
});

describe("a library that cannot be opened", () => {
  it("is explained, with a way back to the welcome screen (rule 5)", async () => {
    const libraries = fakeLibraries();
    const broken = desktop(
      {
        status: "failed",
        error: {
          code: "library.corrupt",
          params: { path: "C:/Lab", reason: "file is not a database" },
        },
      },
      libraries,
    );
    render(<App platform={broken} />);

    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("database cannot be read (file is not a database)");
    expect(alert).toHaveTextContent("Restore from backup");

    await userEvent.click(screen.getByRole("button", { name: "Choose another library" }));
    expect(libraries.close).toHaveBeenCalled();
  });

  it("offers no library choice in a browser, where tez serve picked the library", () => {
    render(
      <App platform={platformWith({ status: "failed", error: { code: "library.locked" } })} />,
    );

    expect(screen.queryByRole("button", { name: "Choose another library" })).toBeNull();
  });
});

describe("changing the library from inside the app", () => {
  it("goes back to the welcome screen from Settings → Library", async () => {
    window.location.hash = "#/settings/library";
    const libraries = fakeLibraries();
    const backend = fakeBackend();
    const ready = desktop(
      { status: "ready", connection: { baseUrl: "http://test", token: "test-token" } },
      libraries,
    );
    render(<App platform={ready} fetch={backend.fetch} />);

    await userEvent.click(await screen.findByRole("button", { name: "Change library…" }));

    expect(libraries.close).toHaveBeenCalled();
  });
});
