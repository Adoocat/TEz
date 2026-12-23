// The inspector's Citations tab (Task 61): a paper's references and the papers citing it, as
// the web sources and the library's kept edges know them. A library paper's row opens it; the
// rest are marked "not in library". From a paper included in the active review, a snowballing
// round (Task 36) takes all of them into screening, logged as a search run.
import type { TFunction } from "i18next";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { useLibraryView } from "@/features/library/store";
import { useActiveReview } from "@/features/reviews/store";
import { citationSources, directions, useSeeds, useStartRound } from "@/features/snowballing/api";
import { ApiError } from "@/lib/api/query";

import { usePaperCitations, type CitationRow } from "./api";

function errorText(t: TFunction, error: unknown): string {
  const code = error instanceof ApiError ? error.code : "unknown";
  const params = error instanceof ApiError ? error.params : {};
  return t(`errors.${code}`, { ...params, defaultValue: t("errors.unknown") });
}

export function PaperCitationsTab({ paperId }: { paperId: string }) {
  const { t } = useTranslation();
  const citations = usePaperCitations(paperId);

  if (citations.isPending) {
    return <p className="text-meta text-fg-muted">{t("citations.loading")}</p>;
  }
  if (citations.isError) {
    return (
      <p role="alert" className="text-meta text-danger">
        {errorText(t, citations.error)}
      </p>
    );
  }
  const { references, cited_by: citedBy, errors } = citations.data;
  return (
    <div className="space-y-4">
      {errors.map((failure) => (
        <p key={failure.source} className="text-meta text-fg-muted">
          {t("citations.sourceFailed", {
            source: t(`search.sources.${failure.source}`),
            reason: t(`errors.${failure.code}`, { defaultValue: t("errors.unknown") }),
          })}
        </p>
      ))}
      <SnowballFromPaper paperId={paperId} />
      <RowList title={t("citations.references", { count: references.length })} rows={references} />
      <RowList title={t("citations.citedBy", { count: citedBy.length })} rows={citedBy} />
    </div>
  );
}

function RowList({ title, rows }: { title: string; rows: CitationRow[] }) {
  const { t } = useTranslation();
  const { selectPaper } = useLibraryView();
  return (
    <section aria-label={title} className="space-y-1">
      <h3 className="text-label uppercase text-fg-muted">{title}</h3>
      {rows.length === 0 ? (
        <p className="text-meta text-fg-muted">{t("citations.none")}</p>
      ) : (
        <ul className="divide-y divide-line">
          {rows.map((row) => {
            const byline = [row.first_author, row.year].filter(Boolean).join(" ");
            const key = row.paper_id ?? row.doi ?? row.title;
            return (
              <li key={key} className="py-1.5">
                {row.paper_id !== null ? (
                  <button
                    type="button"
                    className="block w-full rounded-md text-left text-meta hover:bg-hovered"
                    onClick={() => {
                      selectPaper(row.paper_id);
                    }}
                  >
                    <span className="block text-fg">{row.title}</span>
                    <span className="text-fg-muted">
                      {byline && `${byline} · `}
                      <span className="text-primary">{t("citations.inLibrary")}</span>
                    </span>
                  </button>
                ) : (
                  <div className="text-meta">
                    <span className="block">{row.title}</span>
                    <span className="text-fg-muted">
                      {byline && `${byline} · `}
                      {t("citations.notInLibrary")}
                    </span>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function SnowballFromPaper({ paperId }: { paperId: string }) {
  const review = useActiveReview();
  if (!review) return null;
  return <SnowballButton reviewId={review.id} paperId={paperId} />;
}

function SnowballButton({ reviewId, paperId }: { reviewId: string; paperId: string }) {
  const { t } = useTranslation();
  const seeds = useSeeds(reviewId);
  const start = useStartRound(reviewId);
  const [round, setRound] = useState<number | null>(null);
  const isSeed = seeds.data?.some((seed) => seed.paper_id === paperId) ?? false;

  return (
    <div className="space-y-1">
      <Button
        variant="secondary"
        className="w-full"
        disabled={!isSeed || start.isPending}
        onClick={() => {
          start.mutate(
            { paper_ids: [paperId], directions, sources: [...citationSources] },
            {
              onSuccess: (started) => {
                setRound(started.round);
              },
            },
          );
        }}
      >
        {t("citations.snowball")}
      </Button>
      {!isSeed && seeds.isSuccess && (
        <p className="text-meta text-fg-muted">{t("citations.snowballNeedsIncluded")}</p>
      )}
      {round !== null && (
        <p role="status" className="text-meta text-fg-muted">
          {t("citations.snowballStarted", { round })}
        </p>
      )}
      {start.isError && (
        <p role="alert" className="text-meta text-danger">
          {errorText(t, start.error)}
        </p>
      )}
    </div>
  );
}
