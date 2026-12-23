import { useMutation, useQuery } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { useApi } from "@/app/backend";
import { unwrap } from "@/lib/api/query";

export type CitationGraph = components["schemas"]["CitationGraph"];
export type GraphNode = components["schemas"]["GraphNode"];

export interface GraphFilters {
  yearFrom: number | null;
  yearTo: number | null;
  collectionId: string | null;
  /** Only the papers included in the active review. */
  includedOnly: boolean;
}

export const citationKeys = {
  all: ["citations"] as const,
  graph: (filters: GraphFilters, reviewId: string | null) =>
    ["citations", "graph", filters, reviewId] as const,
};

/** The library papers passing the filters and the citations among them (Task 60). */
export function useCitationGraph(filters: GraphFilters, reviewId: string | null) {
  const api = useApi();
  const review = filters.includedOnly ? reviewId : null;
  return useQuery({
    queryKey: citationKeys.graph(filters, review),
    queryFn: async () =>
      unwrap(
        await api.GET("/citations/graph", {
          params: {
            query: {
              ...(filters.yearFrom !== null && { year_from: filters.yearFrom }),
              ...(filters.yearTo !== null && { year_to: filters.yearTo }),
              ...(filters.collectionId !== null && { collection_id: filters.collectionId }),
              ...(review !== null && { review_id: review }),
            },
          },
        }),
      ),
    // The review is needed before "only included" can mean anything.
    enabled: !filters.includedOnly || reviewId !== null,
  });
}

/** Looks up every library paper's citations again, in the worker. */
export function useRefreshCitations() {
  const api = useApi();
  return useMutation({
    mutationFn: async () => unwrap(await api.POST("/citations/refresh")),
  });
}
