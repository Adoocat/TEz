// Retraction and correction checks (Task 64). The export screen lists the library's flagged
// papers before a bibliography goes out (design 5.10); the review panel warns when a study
// it includes was retracted. The check itself runs in the worker, weekly and on request.
import { useMutation, useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import type { components } from "@/api/schema";
import { useApi } from "@/app/backend";
import { useLayoutStore } from "@/app/layout/uiStore";
import { Button } from "@/components/ui/button";
import { useLibraryView } from "@/features/library/store";
import { unwrap } from "@/lib/api/query";

export type IntegrityReport = components["schemas"]["IntegrityReport"];
type FlaggedPaper = components["schemas"]["FlaggedPaper"];

export const integrityKeys = {
  all: ["integrity"] as const,
  report: (reviewId: string | null) => ["integrity", reviewId ?? ""] as const,
};

export function useIntegrityReport(reviewId: string | null = null) {
  const api = useApi();
  return useQuery({
    queryKey: integrityKeys.report(reviewId),
    queryFn: async () =>
      unwrap(
        await api.GET("/integrity", {
          params: { query: reviewId !== null ? { review_id: reviewId } : {} },
        }),
      ),
  });
}

function useStartCheck() {
  const api = useApi();
  return useMutation({
    mutationFn: async () => unwrap(await api.POST("/integrity/check")),
  });
}

function statusOf(paper: FlaggedPaper): "retracted" | "concern" | "corrected" {
  if (paper.retraction_status === "retracted") return "retracted";
  if (paper.retraction_status === "expression_of_concern") return "concern";
  return "corrected";
}

/** The export screen's "Retraction check" list. */
export function IntegritySection() {
  const { t, i18n } = useTranslation();
  const report = useIntegrityReport();
  const start = useStartCheck();
  const { selectPaper } = useLibraryView();
  const openInspector = useLayoutStore((state) => state.openInspector);
  const navigate = useNavigate();
  const last = report.data?.last_checked_at;

  return (
    <section aria-labelledby="integrity-title" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="integrity-title" className="min-w-0 flex-1 text-h3">
          {t("integrity.title")}
        </h2>
        <Button
          size="sm"
          variant="secondary"
          disabled={start.isPending}
          onClick={() => {
            start.mutate();
          }}
        >
          {t("integrity.checkNow")}
        </Button>
      </div>
      <p className="text-meta text-fg-muted">
        {last
          ? t("integrity.lastChecked", {
              date: new Date(last).toLocaleDateString(i18n.language),
            })
          : t("integrity.neverChecked")}
      </p>
      {start.isSuccess && (
        <p role="status" className="text-meta text-fg-muted">
          {t("integrity.queued")}
        </p>
      )}
      {report.data?.papers.length === 0 && last && (
        <p className="text-meta">{t("integrity.clean")}</p>
      )}
      {report.data && report.data.papers.length > 0 && (
        <ul className="divide-y divide-line rounded-md border border-line bg-raised">
          {report.data.papers.map((paper) => {
            const status = statusOf(paper);
            return (
              <li key={paper.paper_id} className="space-y-0.5 p-2 text-meta">
                <button
                  type="button"
                  className="text-left text-ui hover:underline"
                  onClick={() => {
                    // The export screen has no inspector: the paper opens in the library.
                    selectPaper(paper.paper_id);
                    openInspector();
                    void navigate("/library");
                  }}
                >
                  {paper.title}
                  {paper.year !== null && ` (${String(paper.year)})`}
                </button>
                <p className={status === "corrected" ? "text-fg-muted" : "text-danger"}>
                  {t(`integrity.status.${status}`)}
                  {paper.notices.map((notice) => ` · ${notice.title}`).join("")}
                </p>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

/** The review panel's warning: included studies that were retracted or are of concern. */
export function RetractedIncludedWarning({ reviewId }: { reviewId: string }) {
  const { t } = useTranslation();
  const report = useIntegrityReport(reviewId);
  const flagged = report.data?.papers.filter((paper) => paper.retraction_status !== "none") ?? [];
  if (flagged.length === 0) return null;
  return (
    <div role="alert" className="rounded-md border border-danger p-3 text-meta text-danger">
      <p className="font-medium">{t("integrity.includedRetracted", { count: flagged.length })}</p>
      <ul className="mt-1 list-disc pl-5">
        {flagged.map((paper) => (
          <li key={paper.paper_id}>{paper.title}</li>
        ))}
      </ul>
    </div>
  );
}
