import { create } from "zustand";

import type { GraphFilters } from "./api";

interface GraphView {
  filters: GraphFilters;
  setFilters: (changes: Partial<GraphFilters>) => void;
}

export const noFilters: GraphFilters = {
  yearFrom: null,
  yearTo: null,
  collectionId: null,
  includedOnly: false,
};

export const useGraphView = create<GraphView>((set) => ({
  filters: noFilters,
  setFilters: (changes) => {
    set((state) => ({ filters: { ...state.filters, ...changes } }));
  },
}));
