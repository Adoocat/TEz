// What the search screen is looking at. Kept outside the page so it survives moving to
// another section and back; the data itself stays in TanStack Query.
import { create } from "zustand";

export type SearchTab = "results" | "history" | "external";

interface SearchViewState {
  activeSearchId: string | null;
  selectedPaperId: string | null;
  // Which view of the search screen is open; the sidebar switches it (Task 62).
  tab: SearchTab;
  // The saved external search whose new export is being imported (Task 63's reminder opens it).
  importingExternalId: string | null;
  openSearch: (searchId: string) => void;
  selectPaper: (paperId: string | null) => void;
  setTab: (tab: SearchTab) => void;
  importExternal: (savedSearchId: string | null) => void;
}

export const useSearchView = create<SearchViewState>()((set) => ({
  activeSearchId: null,
  selectedPaperId: null,
  tab: "results",
  importingExternalId: null,
  openSearch: (searchId) => {
    set({ activeSearchId: searchId, selectedPaperId: null });
  },
  selectPaper: (paperId) => {
    set({ selectedPaperId: paperId });
  },
  setTab: (tab) => {
    set({ tab });
  },
  importExternal: (savedSearchId) => {
    set(
      savedSearchId === null
        ? { importingExternalId: null }
        : { importingExternalId: savedSearchId, tab: "external" },
    );
  },
}));
