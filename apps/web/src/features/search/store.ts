// What the search screen is looking at. Kept outside the page so it survives moving to
// another section and back; the data itself stays in TanStack Query.
import { create } from "zustand";

export type SearchTab = "results" | "history" | "external";

interface SearchViewState {
  activeSearchId: string | null;
  selectedPaperId: string | null;
  // Which view of the search screen is open; the sidebar switches it (Task 62).
  tab: SearchTab;
  openSearch: (searchId: string) => void;
  selectPaper: (paperId: string | null) => void;
  setTab: (tab: SearchTab) => void;
}

export const useSearchView = create<SearchViewState>()((set) => ({
  activeSearchId: null,
  selectedPaperId: null,
  tab: "results",
  openSearch: (searchId) => {
    set({ activeSearchId: searchId, selectedPaperId: null });
  },
  selectPaper: (paperId) => {
    set({ selectedPaperId: paperId });
  },
  setTab: (tab) => {
    set({ tab });
  },
}));
