// Task 62: saving a search's query, its new-paper alert, and the sidebar that lists saved
// searches with their new-paper badge. Which papers are new and when an alert runs is the
// backend's (tests/unit/test_search_alerts.py).
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "@/app/App";
import { useLayoutStore } from "@/app/layout/uiStore";
import { useJobsStore } from "@/features/jobs/store";
import { useActiveReviewStore } from "@/features/reviews/store";
import {
  fakeBackend,
  overview,
  readyPlatform,
  resultRow,
  review,
  savedSearch,
} from "@/test/fakeBackend";

import { useSearchView } from "./store";

beforeEach(() => {
  localStorage.clear();
  useJobsStore.setState({ jobs: {} });
  useLayoutStore.setState({ sidebarOpen: true, inspectorOpen: false });
  useActiveReviewStore.setState({ activeReviewId: "review-1" });
  useSearchView.setState({
    activeSearchId: null,
    selectedPaperId: null,
    tab: "results",
    importingExternalId: null,
  });
  window.location.hash = "#/search";
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(600);
  vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(800);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {
        return undefined;
      }
      unobserve() {
        return undefined;
      }
      disconnect() {
        return undefined;
      }
    },
  );
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function withOpenSearch(initiatedVia: "gui" | "alert" = "gui") {
  const backend = fakeBackend({ language: "en" });
  backend.reviews.push(review({ id: "review-1" }));
  backend.searchOverview = overview({
    query_id: "query-1",
    query: "wading birds",
    initiated_via: initiatedVia,
  });
  backend.searchResults = [
    resultRow({ paper_id: "herons", title: "Herons of the delta", new: false }),
    resultRow({ paper_id: "ibises", title: "Ibises in winter", new: true }),
  ];
  useSearchView.setState({ activeSearchId: "search-1" });
  return backend;
}

describe("saved searches", () => {
  it("save the open search's query, then turn on its alert", async () => {
    const user = userEvent.setup();
    const backend = withOpenSearch();
    render(<App platform={readyPlatform} fetch={backend.fetch} />);

    await user.click(await screen.findByRole("button", { name: "Save query" }));
    const name = screen.getByRole("textbox", { name: "Search name" });
    await user.clear(name);
    await user.type(name, "Wading birds");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Saved as “Wading birds”")).toBeVisible();
    const sidebar = screen.getByRole("navigation", { name: "Saved searches" });
    expect(within(sidebar).getByRole("button", { name: /Wading birds/ })).toBeVisible();

    await user.click(screen.getByRole("checkbox", { name: "New-paper alert" }));
    await waitFor(() => {
      expect(backend.savedSearches[0]?.alert_enabled).toBe(true);
    });
    await user.selectOptions(
      await screen.findByRole("combobox", { name: "How often" }),
      "Every 30 days",
    );
    await waitFor(() => {
      expect(backend.savedSearches[0]?.frequency_days).toBe(30);
    });
  });

  // Task 70: the alert runs at once, without waiting for its due date.
  it("check a saved search now", async () => {
    const user = userEvent.setup();
    const backend = withOpenSearch();
    backend.savedSearches = [savedSearch({ alert_enabled: true, latest_search_id: "search-1" })];
    render(<App platform={readyPlatform} fetch={backend.fetch} />);

    await user.click(await screen.findByRole("button", { name: "Check now" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Checking the sources now");
    expect(backend.checkedQueries).toEqual(["query-1"]);
  });

  it("show the new-paper badge and clear it when the alert's results are opened", async () => {
    const user = userEvent.setup();
    const backend = withOpenSearch("alert");
    useSearchView.setState({ activeSearchId: null, tab: "history" });
    backend.savedSearches = [
      savedSearch({ alert_enabled: true, new_count: 2, latest_search_id: "search-1" }),
    ];
    render(<App platform={readyPlatform} fetch={backend.fetch} />);

    const sidebar = await screen.findByRole("navigation", { name: "Saved searches" });
    const item = await within(sidebar).findByRole("button", { name: /Wading birds/ });
    expect(within(item).getByLabelText("2 new papers")).toBeVisible();

    await user.click(item);
    expect(backend.seenQueries).toEqual(["query-1"]);
    expect(useSearchView.getState()).toMatchObject({ activeSearchId: "search-1", tab: "results" });
    // An alert's run marks the papers no earlier search returned.
    const list = await screen.findByRole("region", { name: "Results" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows[0]).not.toHaveTextContent("New");
    expect(rows[1]).toHaveTextContent("New");
    await waitFor(() => {
      expect(within(item).queryByLabelText(/new paper/)).toBeNull();
    });
  });

  it("do not mark new papers in a search the user ran", async () => {
    const backend = withOpenSearch("gui");
    render(<App platform={readyPlatform} fetch={backend.fetch} />);

    const list = await screen.findByRole("region", { name: "Results" });
    await within(list).findByText("Ibises in winter");
    expect(list).not.toHaveTextContent(/\bNew\b/);
  });
});
