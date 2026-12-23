// The citation graph (design 5.8, Task 60): library papers and who cites whom among them.
// Node size is the paper's citations from the library, colour its cluster (Louvain, derived on
// the fly), arrows point from citing to cited. A selected paper opens in the library inspector,
// where its PDF opens in the reader.
import { useQueryClient } from "@tanstack/react-query";
import { Maximize, Minus, Plus, RefreshCw } from "lucide-react";
import { lazy, Suspense, useMemo, useRef } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { useLibraryView } from "@/features/library/store";
import { useActiveReview } from "@/features/reviews/store";

import { citationKeys, useCitationGraph, useRefreshCitations } from "./api";
import { buildGraph } from "./buildGraph";
import type { GraphControls } from "./GraphCanvas";
import { useGraphPalette } from "./palette";
import { useGraphView } from "./store";

// Sigma needs WebGL from the moment it loads, and is big: it comes with the screen, not the app.
const GraphCanvas = lazy(() =>
  import("./GraphCanvas").then((module) => ({ default: module.GraphCanvas })),
);

export function GraphPage() {
  const { t } = useTranslation();
  const filters = useGraphView((state) => state.filters);
  const review = useActiveReview();
  const graph = useCitationGraph(filters, review?.id ?? null);
  const palette = useGraphPalette();
  const { selectedPaperId, selectPaper } = useLibraryView();
  const refresh = useRefreshCitations();
  const queryClient = useQueryClient();
  const controls = useRef<GraphControls>(null);

  const built = useMemo(
    () => (graph.data ? buildGraph(graph.data, palette) : null),
    [graph.data, palette],
  );
  const nodes = graph.data?.nodes.length ?? 0;
  const edges = graph.data?.edges.length ?? 0;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2">
        <h1 className="mr-2 text-h2">{t("graph.title")}</h1>
        <div className="flex items-center gap-1">
          <Button
            variant="ghost"
            size="icon"
            aria-label={t("graph.zoomIn")}
            onClick={() => controls.current?.zoomIn()}
          >
            <Plus aria-hidden />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            aria-label={t("graph.zoomOut")}
            onClick={() => controls.current?.zoomOut()}
          >
            <Minus aria-hidden />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            aria-label={t("graph.fit")}
            onClick={() => controls.current?.fit()}
          >
            <Maximize aria-hidden />
          </Button>
        </div>
        <div className="flex-1" />
        <Button
          variant="secondary"
          disabled={refresh.isPending}
          onClick={() => {
            refresh.mutate(undefined, {
              onSuccess: () => void queryClient.invalidateQueries({ queryKey: citationKeys.all }),
            });
          }}
        >
          <RefreshCw aria-hidden />
          {t("graph.refresh")}
        </Button>
      </header>
      {refresh.isSuccess && (
        <p role="status" className="border-b border-line px-4 py-1 text-meta text-fg-muted">
          {t("graph.refreshQueued")}
        </p>
      )}
      <div className="relative min-h-0 flex-1 bg-canvas">
        {built && nodes > 0 && (
          <Suspense fallback={null}>
            <GraphCanvas
              ref={controls}
              built={built}
              palette={palette}
              selectedId={selectedPaperId}
              onSelect={selectPaper}
              label={t("graph.canvas", { nodes, edges })}
            />
          </Suspense>
        )}
        {graph.isSuccess && edges === 0 && (
          <div className="absolute inset-x-0 top-1/3 mx-auto max-w-md rounded-md border border-line bg-raised p-4 text-center">
            <p className="font-medium">
              {nodes === 0 ? t("graph.emptyPapers") : t("graph.emptyEdges")}
            </p>
            {nodes > 0 && <p className="mt-1 text-meta text-fg-muted">{t("graph.emptyHint")}</p>}
          </div>
        )}
      </div>
      <footer className="flex flex-wrap items-center gap-3 border-t border-line px-4 py-1 text-meta text-fg-muted">
        <span>{t("graph.counts", { nodes, edges })}</span>
        {built && built.clusters.length > 0 && (
          <span>{t("graph.clusters", { count: built.clusters.length })}</span>
        )}
        <span className="ml-auto">{t("graph.direction")}</span>
      </footer>
    </div>
  );
}
