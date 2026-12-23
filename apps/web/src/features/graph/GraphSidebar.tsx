// The citation graph's filters (design 5.8): years, a collection, the active review's included
// papers; and the most cited papers, a way to the graph's centre without a mouse.
import { useTranslation } from "react-i18next";

import { Input } from "@/components/ui/input";
import { useCollections } from "@/features/library/api";
import { useLibraryView } from "@/features/library/store";
import { useActiveReview } from "@/features/reviews/store";
import { cn } from "@/lib/cn";

import { useCitationGraph } from "./api";
import { useGraphView } from "./store";

const MOST_CITED = 10;

function yearOf(value: string): number | null {
  const year = Number.parseInt(value, 10);
  return Number.isFinite(year) ? year : null;
}

export function GraphSidebar() {
  const { t } = useTranslation();
  const { filters, setFilters } = useGraphView();
  const review = useActiveReview();
  const collections = useCollections();
  const graph = useCitationGraph(filters, review?.id ?? null);
  const { selectedPaperId, selectPaper } = useLibraryView();

  const central = (graph.data?.nodes ?? [])
    .filter((node) => node.cited_by > 0)
    .sort((a, b) => b.cited_by - a.cited_by || a.label.localeCompare(b.label))
    .slice(0, MOST_CITED);

  return (
    <div className="flex flex-col gap-4 p-3">
      <h2 className="text-h3">{t("graph.filters")}</h2>
      <fieldset className="space-y-1">
        <legend className="text-meta font-medium uppercase text-fg-muted">
          {t("graph.years")}
        </legend>
        <div className="flex items-center gap-2">
          <Input
            type="number"
            inputMode="numeric"
            aria-label={t("graph.yearFrom")}
            placeholder={t("graph.yearFrom")}
            value={filters.yearFrom ?? ""}
            onChange={(event) => {
              setFilters({ yearFrom: yearOf(event.target.value) });
            }}
          />
          <span aria-hidden>–</span>
          <Input
            type="number"
            inputMode="numeric"
            aria-label={t("graph.yearTo")}
            placeholder={t("graph.yearTo")}
            value={filters.yearTo ?? ""}
            onChange={(event) => {
              setFilters({ yearTo: yearOf(event.target.value) });
            }}
          />
        </div>
      </fieldset>
      <label className="space-y-1">
        <span className="block text-meta font-medium uppercase text-fg-muted">
          {t("graph.collection")}
        </span>
        <select
          className="h-8 w-full rounded-md border border-line bg-raised px-2 text-ui"
          value={filters.collectionId ?? ""}
          onChange={(event) => {
            setFilters({ collectionId: event.target.value || null });
          }}
        >
          <option value="">{t("graph.allPapers")}</option>
          {(collections.data ?? []).map((collection) => (
            <option key={collection.id} value={collection.id}>
              {collection.name}
            </option>
          ))}
        </select>
      </label>
      <label className="flex items-start gap-2 text-ui">
        <input
          type="checkbox"
          className="mt-1"
          disabled={!review}
          checked={filters.includedOnly}
          onChange={(event) => {
            setFilters({ includedOnly: event.target.checked });
          }}
        />
        <span>
          {t("graph.includedOnly")}
          {review && <span className="block text-meta text-fg-muted">{review.title}</span>}
        </span>
      </label>
      {central.length > 0 && (
        <section className="space-y-1">
          <h3 className="text-meta font-medium uppercase text-fg-muted">{t("graph.mostCited")}</h3>
          <ul>
            {central.map((node) => (
              <li key={node.id}>
                <button
                  type="button"
                  aria-pressed={node.id === selectedPaperId}
                  title={node.title}
                  className={cn(
                    "flex w-full items-center justify-between gap-2 rounded-md px-2 py-1 text-left text-ui hover:bg-hovered",
                    node.id === selectedPaperId && "bg-primary-soft font-medium",
                  )}
                  onClick={() => {
                    selectPaper(node.id);
                  }}
                >
                  <span className="truncate">{node.label}</span>
                  <span className="shrink-0 text-meta text-fg-muted">
                    {t("graph.citedBy", { count: node.cited_by })}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
