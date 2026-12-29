// Saved API searches and new-paper alerts (Task 62). "Save query" names the open search's
// query; its alert runs it again in the worker every N days (weekly by default). The search
// sidebar lists saved searches with the number of new papers not yet looked at; opening one
// shows its latest results, where new papers are marked and wait for "Add to review". Below
// them, saved external searches due for a new export (Task 63): one opens its import dialog.
// "Check now" runs a saved search's alert at once, whatever its due date (Task 70).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, Bookmark, Clock, RefreshCw } from "lucide-react";
import { useState, type SyntheticEvent } from "react";
import { useTranslation } from "react-i18next";

import type { components } from "@/api/schema";
import { useApi } from "@/app/backend";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useActiveReview } from "@/features/reviews/store";
import { unwrap } from "@/lib/api/query";
import { cn } from "@/lib/cn";

import { useExternalSearches } from "./api";
import { useSearchView } from "./store";

export type SavedSearchView = components["schemas"]["SavedSearchView"];
type SavedSearchUpdate = components["schemas"]["SavedSearchUpdate"];

export const frequencyChoices = [1, 7, 30] as const;

const savedKey = (reviewId: string) => ["searches", "saved", reviewId] as const;

export function useSavedSearches(reviewId: string | undefined) {
  const api = useApi();
  return useQuery({
    queryKey: savedKey(reviewId ?? ""),
    enabled: reviewId !== undefined,
    queryFn: async () =>
      unwrap(
        await api.GET("/searches/saved", { params: { query: { review_id: reviewId ?? "" } } }),
      ),
  });
}

function useUpdateSaved(reviewId: string) {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ queryId, body }: { queryId: string; body: SavedSearchUpdate }) =>
      unwrap(
        await api.PATCH("/searches/queries/{query_id}", {
          params: { path: { query_id: queryId } },
          body,
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: savedKey(reviewId) }),
  });
}

function useMarkSeen(reviewId: string) {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (queryId: string) =>
      unwrap(
        await api.POST("/searches/queries/{query_id}/seen", {
          params: { path: { query_id: queryId } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: savedKey(reviewId) }),
  });
}

function useCheckNow() {
  const api = useApi();
  return useMutation({
    mutationFn: async (queryId: string) =>
      unwrap(
        await api.POST("/searches/queries/{query_id}/check", {
          params: { path: { query_id: queryId } },
        }),
      ),
  });
}

/** The search screen's sidebar: saved searches, each with its new-paper badge. */
export function SearchSidebar() {
  const { t } = useTranslation();
  const review = useActiveReview();
  const saved = useSavedSearches(review?.id);
  const seen = useMarkSeen(review?.id ?? "");
  const { activeSearchId, openSearch, setTab, importExternal } = useSearchView();
  if (!review) return null;

  return (
    <nav aria-label={t("search.saved.title")} className="space-y-1 p-3">
      <h2 className="px-2 text-label text-fg-muted uppercase">{t("search.saved.title")}</h2>
      {saved.data?.length === 0 && (
        <p className="px-2 text-meta text-fg-muted">{t("search.saved.none")}</p>
      )}
      <ul>
        {saved.data?.map((search) => (
          <li key={search.query_id}>
            <button
              type="button"
              disabled={search.latest_search_id === null}
              aria-current={search.latest_search_id === activeSearchId ? "true" : undefined}
              className={cn(
                "flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-ui hover:bg-hovered",
                search.latest_search_id === activeSearchId && "bg-primary-soft text-primary",
              )}
              onClick={() => {
                if (search.latest_search_id === null) return;
                openSearch(search.latest_search_id);
                setTab("results");
                if (search.new_count > 0) seen.mutate(search.query_id);
              }}
            >
              {search.alert_enabled ? (
                <BellRing aria-hidden className="size-3.5 shrink-0" />
              ) : (
                <Bookmark aria-hidden className="size-3.5 shrink-0" />
              )}
              <span className="min-w-0 flex-1 truncate">{search.name}</span>
              {search.new_count > 0 && (
                <span
                  className="rounded-full bg-primary px-1.5 text-meta text-fg-on-accent"
                  aria-label={t("search.saved.newCount", { count: search.new_count })}
                >
                  {search.new_count}
                </span>
              )}
            </button>
          </li>
        ))}
      </ul>
      <ExternalReminders reviewId={review.id} onImport={importExternal} />
    </nav>
  );
}

/** Saved external searches whose last search is older than the review's threshold. */
function ExternalReminders({
  reviewId,
  onImport,
}: {
  reviewId: string;
  onImport: (savedSearchId: string) => void;
}) {
  const { t } = useTranslation();
  const external = useExternalSearches(reviewId);
  const due = external.data?.filter((search) => search.reminder_due) ?? [];
  if (due.length === 0) return null;

  return (
    <section aria-label={t("search.external.reminders")} className="pt-3">
      <h2 className="px-2 text-label text-fg-muted uppercase">{t("search.external.reminders")}</h2>
      <ul>
        {due.map((search) => (
          <li key={search.id}>
            <button
              type="button"
              className="flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left text-ui hover:bg-hovered"
              onClick={() => {
                onImport(search.id);
              }}
            >
              <Clock aria-hidden className="mt-0.5 size-3.5 shrink-0 text-warning" />
              <span className="min-w-0 flex-1">
                <span className="block truncate">
                  {search.name === search.query
                    ? search.source
                    : `${search.source} · ${search.name}`}
                </span>
                <span className="block text-meta text-fg-muted">
                  {t("search.external.lastSearched", { count: search.days_since_search })}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Beside the open search: save its query, and turn its new-paper alert on or off. */
export function SaveQueryControls({
  reviewId,
  queryId,
  queryText,
}: {
  reviewId: string;
  queryId: string;
  queryText: string;
}) {
  const { t } = useTranslation();
  const saved = useSavedSearches(reviewId);
  const update = useUpdateSaved(reviewId);
  const check = useCheckNow();
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState(queryText);
  const current = saved.data?.find((search) => search.query_id === queryId);

  if (!current) {
    if (!naming) {
      return (
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            setName(queryText);
            setNaming(true);
          }}
        >
          <Bookmark aria-hidden />
          {t("search.saved.save")}
        </Button>
      );
    }
    const submit = (event: SyntheticEvent) => {
      event.preventDefault();
      if (!name.trim()) return;
      update.mutate(
        { queryId, body: { name: name.trim(), saved: true } },
        {
          onSuccess: () => {
            setNaming(false);
          },
        },
      );
    };
    return (
      <form className="flex items-center gap-2" onSubmit={submit}>
        <Input
          aria-label={t("search.saved.name")}
          className="h-7 w-56"
          value={name}
          autoFocus
          onChange={(event) => {
            setName(event.target.value);
          }}
        />
        <Button size="sm" type="submit" disabled={!name.trim() || update.isPending}>
          {t("library.save")}
        </Button>
      </form>
    );
  }

  return (
    <div className="flex items-center gap-2 text-meta">
      <span className="text-fg-muted">{t("search.saved.savedAs", { name: current.name })}</span>
      <label className="flex items-center gap-1">
        <input
          type="checkbox"
          className="size-4"
          checked={current.alert_enabled}
          disabled={update.isPending}
          onChange={(event) => {
            update.mutate({ queryId, body: { alert_enabled: event.target.checked } });
          }}
        />
        {t("search.saved.alert")}
      </label>
      {current.alert_enabled && (
        <select
          aria-label={t("search.saved.frequency")}
          className="h-7 rounded-sm border border-line bg-surface px-1"
          value={current.frequency_days}
          onChange={(event) => {
            update.mutate({ queryId, body: { frequency_days: Number(event.target.value) } });
          }}
        >
          {frequencyChoices.map((days) => (
            <option key={days} value={days}>
              {t("search.saved.every", { count: days })}
            </option>
          ))}
        </select>
      )}
      {check.isSuccess ? (
        <span role="status" className="text-fg-muted">
          {t("search.saved.checking")}
        </span>
      ) : (
        <Button
          size="sm"
          variant="ghost"
          disabled={check.isPending}
          onClick={() => {
            check.mutate(queryId);
          }}
        >
          <RefreshCw aria-hidden />
          {t("search.saved.checkNow")}
        </Button>
      )}
    </div>
  );
}
