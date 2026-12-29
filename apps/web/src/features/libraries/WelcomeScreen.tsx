// The welcome screen (design 4.1, Task 75): shown in the desktop app when no library is open.
// Create a library, open one, pick a recent one, or restore a backup into a new folder. Each
// choice restarts the backend on that library; the outcome arrives through the backend state.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArchiveRestore, FolderOpen, FolderPlus, Lock, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { errorMessage } from "@/i18n";
import type { BackendError, LibraryManager, RecentLibrary } from "@/lib/platform";

const LIST_KEY = ["desktop", "libraries"] as const;

function folderName(path: string): string {
  return path.split(/[\\/]/).filter(Boolean).pop() ?? path;
}

function asBackendError(error: unknown): BackendError {
  if (typeof error === "object" && error !== null && "code" in error) {
    const { code, params } = error as { code: unknown; params?: unknown };
    if (typeof code === "string") {
      return { code, params: (params ?? {}) as Record<string, unknown> };
    }
  }
  return { code: "library.restore_failed", params: { reason: String(error) } };
}

export function WelcomeScreen({ libraries }: { libraries: LibraryManager }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const list = useQuery({ queryKey: LIST_KEY, queryFn: () => libraries.list() });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<BackendError | null>(null);

  async function act(what: string, run: () => Promise<void>) {
    setBusy(what);
    setError(null);
    try {
      await run();
    } catch (failure) {
      setError(asBackendError(failure));
    } finally {
      setBusy(null);
    }
  }

  const create = () =>
    act("create", async () => {
      const folder = await libraries.pickFolder(t("welcome.pickNew"));
      if (folder) await libraries.open(folder, { create: true });
    });
  const openExisting = () =>
    act("open", async () => {
      const folder = await libraries.pickFolder(t("welcome.pickExisting"));
      if (folder) await libraries.open(folder);
    });
  const restore = () =>
    act("restore", async () => {
      const backup = await libraries.pickBackup(t("welcome.pickBackup"));
      if (!backup) return;
      const folder = await libraries.pickFolder(t("welcome.pickRestoreTarget"));
      if (folder) await libraries.restore(backup, folder);
    });
  const forget = (path: string) =>
    act(`forget:${path}`, async () => {
      await libraries.forget(path);
      await queryClient.invalidateQueries({ queryKey: LIST_KEY });
    });

  const recent = list.data?.recent ?? [];
  return (
    <main className="grid h-full place-items-center overflow-auto bg-canvas p-6">
      <div className="w-full max-w-xl space-y-6">
        <header className="space-y-2">
          <h1 className="text-h1 text-fg">{t("welcome.title")}</h1>
          <p className="flex items-center gap-2 text-ui text-fg-muted">
            <Lock aria-hidden className="size-4 shrink-0 text-success" />
            {t("welcome.local")}
          </p>
        </header>

        <div className="grid gap-2 sm:grid-cols-3">
          <Action
            icon={<FolderPlus aria-hidden className="size-5" />}
            label={t("welcome.create")}
            help={t("welcome.createHelp")}
            onClick={() => void create()}
            disabled={busy !== null}
          />
          <Action
            icon={<FolderOpen aria-hidden className="size-5" />}
            label={t("welcome.open")}
            help={t("welcome.openHelp")}
            onClick={() => void openExisting()}
            disabled={busy !== null}
          />
          <Action
            icon={<ArchiveRestore aria-hidden className="size-5" />}
            label={t("welcome.restore")}
            help={t("welcome.restoreHelp")}
            onClick={() => void restore()}
            disabled={busy !== null}
          />
        </div>

        {busy === "restore" && (
          <p role="status" className="text-meta text-fg-muted">
            {t("welcome.restoring")}
          </p>
        )}
        {error && (
          <p role="alert" className="text-meta text-danger">
            {errorMessage(t, { code: error.code, params: error.params ?? {} })}
          </p>
        )}

        <section aria-labelledby="welcome-recent" className="space-y-2">
          <h2 id="welcome-recent" className="text-h3 text-fg">
            {t("welcome.recent")}
          </h2>
          {recent.length === 0 ? (
            <p className="text-meta text-fg-muted">{t("welcome.noRecent")}</p>
          ) : (
            <ul className="divide-y divide-line rounded-lg border border-line bg-raised">
              {recent.map((library) => (
                <RecentRow
                  key={library.path}
                  library={library}
                  disabled={busy !== null}
                  onOpen={() => void act("recent", () => libraries.open(library.path))}
                  onForget={() => void forget(library.path)}
                />
              ))}
            </ul>
          )}
        </section>
      </div>
    </main>
  );
}

function Action({
  icon,
  label,
  help,
  onClick,
  disabled,
}: {
  icon: ReactNode;
  label: string;
  help: string;
  onClick: () => void;
  disabled: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="flex flex-col items-start gap-1 rounded-lg border border-line bg-raised p-4 text-left hover:border-primary focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-60"
    >
      <span className="flex items-center gap-2 text-ui font-medium text-fg">
        {icon}
        {label}
      </span>
      <span className="text-meta text-fg-muted">{help}</span>
    </button>
  );
}

function RecentRow({
  library,
  disabled,
  onOpen,
  onForget,
}: {
  library: RecentLibrary;
  disabled: boolean;
  onOpen: () => void;
  onForget: () => void;
}) {
  const { t } = useTranslation();
  const name = folderName(library.path);
  return (
    <li className="flex items-center gap-3 p-3">
      <div className="min-w-0 flex-1">
        <p className="truncate text-ui text-fg">
          {name}
          {!library.exists && (
            <span className="ml-2 text-meta text-warning">{t("welcome.missing")}</span>
          )}
        </p>
        <p className="truncate font-mono text-code text-fg-muted" title={library.path}>
          {library.path}
        </p>
      </div>
      <Button
        size="sm"
        onClick={onOpen}
        disabled={disabled || !library.exists}
        aria-label={t("welcome.openRecent", { name })}
      >
        {t("welcome.openShort")}
      </Button>
      <Button
        size="sm"
        variant="ghost"
        onClick={onForget}
        disabled={disabled}
        aria-label={t("welcome.forget", { name })}
      >
        <X aria-hidden className="size-4" />
      </Button>
    </li>
  );
}
