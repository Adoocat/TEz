// Saved searches of databases without an open API (Task 27): the database and the query the
// user runs on its site. "Open site" opens it in the browser and copies the query; each new
// export is imported against the saved search, which says how many records are new. Once the
// last search is older than the review's threshold, the search is due for a new export and
// the search sidebar reminds the user (Task 63).
import { Clock, Copy, ExternalLink, FileUp } from "lucide-react";
import { useState, type SyntheticEvent } from "react";
import { useTranslation } from "react-i18next";

import { useBackend } from "@/app/backend";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  databaseNamed,
  databaseSite,
  defaultDatabase,
  knownDatabases,
} from "@/features/imports/databases";
import { ImportDialog } from "@/features/imports/ImportDialog";
import { useReviews } from "@/features/reviews/api";

import {
  useExternalSearches,
  useSaveExternalSearch,
  useSetExternalReminder,
  type ExternalSearchView,
} from "./api";
import { useSearchView } from "./store";

const OTHER = "other";

// The reminder thresholds offered, in days; "off" is none.
export const reminderChoices = [14, 30, 60, 90, 180] as const;
const OFF = "off";

export function ExternalSearches({
  reviewId,
  onShowResults,
}: {
  reviewId: string;
  onShowResults: (searchId: string) => void;
}) {
  const { t } = useTranslation();
  const saved = useExternalSearches(reviewId);
  const { importingExternalId, importExternal } = useSearchView();

  return (
    <div className="min-h-0 flex-1 space-y-4 overflow-auto px-4 pb-4">
      <p className="max-w-prose text-meta text-fg-muted">{t("search.external.intro")}</p>
      <ReminderSetting reviewId={reviewId} />
      <SaveForm reviewId={reviewId} />
      {saved.isSuccess && saved.data.length === 0 && (
        <p className="text-ui text-fg-muted">{t("search.external.empty")}</p>
      )}
      {saved.data && saved.data.length > 0 && (
        <ul
          aria-label={t("search.external.listLabel")}
          className="divide-y divide-line rounded-md border border-line bg-raised"
        >
          {saved.data.map((search) => (
            <SavedSearch
              key={search.id}
              search={search}
              onImport={() => {
                importExternal(search.id);
              }}
            />
          ))}
        </ul>
      )}
      <ImportDialog
        reviewId={reviewId}
        open={importingExternalId !== null}
        savedSearchId={importingExternalId}
        onOpenChange={(open) => {
          if (!open) importExternal(null);
        }}
        onShowResults={onShowResults}
      />
    </div>
  );
}

/** The review's threshold: remind once a saved search's last search is this many days old. */
function ReminderSetting({ reviewId }: { reviewId: string }) {
  const { t } = useTranslation();
  const reviews = useReviews();
  const setReminder = useSetExternalReminder(reviewId);
  const review = reviews.data?.find((r) => r.id === reviewId);
  if (!review) return null;
  const days = review.external_reminder_days ?? null;
  const choices: number[] = Array.from(reminderChoices);
  if (days !== null && !choices.includes(days)) choices.push(days);
  choices.sort((x, y) => x - y);

  return (
    <label className="flex items-center gap-2 text-meta text-fg-muted">
      <Clock aria-hidden className="size-3.5" />
      {t("search.external.remindAfter")}
      <select
        className="h-7 rounded-sm border border-line bg-surface px-1 text-fg"
        value={days === null ? OFF : String(days)}
        disabled={setReminder.isPending}
        onChange={(event) => {
          const value = event.target.value;
          setReminder.mutate(value === OFF ? null : Number(value));
        }}
      >
        <option value={OFF}>{t("search.external.reminderOff")}</option>
        {choices.map((choice) => (
          <option key={choice} value={choice}>
            {t("search.external.reminderDays", { count: choice })}
          </option>
        ))}
      </select>
    </label>
  );
}

function SaveForm({ reviewId }: { reviewId: string }) {
  const { t } = useTranslation();
  const save = useSaveExternalSearch(reviewId);
  const [database, setDatabase] = useState<string>(defaultDatabase);
  const [otherDatabase, setOtherDatabase] = useState("");
  const [query, setQuery] = useState("");
  const source = database === OTHER ? otherDatabase.trim() : database;
  const guide = databaseNamed(source);

  function submit(event: SyntheticEvent) {
    event.preventDefault();
    if (!source || !query.trim()) return;
    save.mutate(
      { review_id: reviewId, source, query: query.trim(), name: null },
      {
        onSuccess: () => {
          setQuery("");
        },
      },
    );
  }

  return (
    <form
      onSubmit={submit}
      className="flex flex-wrap items-end gap-2 rounded-md border border-line bg-raised p-3"
    >
      <label className="space-y-1">
        <span className="block text-meta text-fg-muted">{t("imports.database")}</span>
        <select
          className="h-8 rounded-md border border-line-strong bg-raised px-2 text-ui text-fg"
          value={database}
          onChange={(event) => {
            setDatabase(event.target.value);
          }}
        >
          {knownDatabases.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
          <option value={OTHER}>{t("imports.otherDatabase")}</option>
        </select>
      </label>
      {database === OTHER && (
        <label className="space-y-1">
          <span className="block text-meta text-fg-muted">{t("imports.otherDatabaseName")}</span>
          <Input
            maxLength={64}
            value={otherDatabase}
            onChange={(event) => {
              setOtherDatabase(event.target.value);
            }}
          />
        </label>
      )}
      <label className="min-w-64 flex-1 space-y-1">
        <span className="block text-meta text-fg-muted">{t("search.external.query")}</span>
        <Input
          className="font-mono"
          maxLength={4000}
          placeholder={t("imports.queryPlaceholder")}
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
          }}
        />
      </label>
      <Button type="submit" disabled={!source || !query.trim() || save.isPending}>
        {t("search.external.save")}
      </Button>
      {guide && (
        <p className="basis-full text-meta text-fg-muted">
          <span className="font-medium text-fg">{t("search.external.howToExport")}</span>{" "}
          {t(`search.external.guides.${guide.key}`)}
        </p>
      )}
      {save.isError && (
        <p role="alert" className="basis-full text-meta text-danger">
          {t("search.external.saveFailed")}
        </p>
      )}
    </form>
  );
}

function SavedSearch({ search, onImport }: { search: ExternalSearchView; onImport: () => void }) {
  const { t, i18n } = useTranslation();
  const { platform } = useBackend();
  const [copied, setCopied] = useState(false);
  const site = databaseSite(search.source);
  const day = (iso: string) =>
    new Date(iso).toLocaleDateString(i18n.language, { dateStyle: "medium", timeZone: "UTC" });

  async function copyQuery() {
    await navigator.clipboard.writeText(search.query);
    setCopied(true);
  }

  return (
    <li className="space-y-1 px-3 py-2">
      <div className="flex flex-wrap items-baseline gap-2">
        <span className="text-ui font-medium">{search.source}</span>
        {search.name !== search.query && (
          <span className="text-meta text-fg-muted">{search.name}</span>
        )}
      </div>
      <p className="font-mono text-meta break-all">{search.query}</p>
      <p className="text-meta text-fg-muted">
        {search.imports === 0 || search.last_searched_at === null
          ? t("search.external.notImported")
          : t("search.external.imported", {
              count: search.imports,
              date: day(search.last_searched_at),
              records: (search.last_retrieved ?? 0).toLocaleString(i18n.language),
            })}
      </p>
      {search.reminder_due && (
        <p className="flex items-center gap-1 text-meta text-warning">
          <Clock aria-hidden className="size-3.5" />
          {t("search.external.due", { count: search.days_since_search })}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2 pt-1">
        {site && (
          <Button
            size="sm"
            onClick={() => {
              void copyQuery().then(() => platform.openExternal(site));
            }}
          >
            <ExternalLink />
            {t("search.external.openSite")}
          </Button>
        )}
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            void copyQuery();
          }}
        >
          <Copy />
          {t("search.external.copyQuery")}
        </Button>
        <Button size="sm" variant="ghost" onClick={onImport}>
          <FileUp />
          {t("search.external.importNew")}
        </Button>
        {copied && (
          <span role="status" className="text-meta text-fg-muted">
            {t("search.external.copied")}
          </span>
        )}
      </div>
    </li>
  );
}
