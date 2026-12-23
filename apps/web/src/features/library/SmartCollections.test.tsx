// Task 69: smart collections. The filter bar's new filters (date added, retractions), saving
// the filters on screen, and the sidebar list that opens, renames and deletes them. Which
// papers a saved filter keeps is the backend's (tests/unit/test_smart_collections.py).
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "@/app/App";
import { useLayoutStore } from "@/app/layout/uiStore";
import { useJobsStore } from "@/features/jobs/store";
import { useActiveReviewStore } from "@/features/reviews/store";
import { fakeBackend, libraryPaper, readyPlatform } from "@/test/fakeBackend";

import { applyFilters, noLibraryFilters } from "./filters";
import { useLibraryView } from "./store";

beforeEach(() => {
  localStorage.clear();
  useJobsStore.setState({ jobs: {} });
  useLayoutStore.setState({ sidebarOpen: true, inspectorOpen: false });
  useActiveReviewStore.setState({ activeReviewId: null });
  useLibraryView.setState({ scope: { kind: "all" }, selectedPaperId: null });
  window.location.hash = "#/library";
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(600);
  vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(900);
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

describe("the new library filters", () => {
  const now = new Date("2026-12-23T12:00:00Z");
  const rows = [
    libraryPaper({ id: "new", added_at: "2026-12-20T10:00:00Z" }),
    libraryPaper({ id: "old", added_at: "2026-09-01T10:00:00Z" }),
    libraryPaper({ id: "pulled", added_at: null, retraction_status: "retracted" }),
    libraryPaper({ id: "concern", retraction_status: "expression_of_concern" }),
  ];
  const ids = (filters: Partial<typeof noLibraryFilters>) =>
    applyFilters(rows, { ...noLibraryFilters, ...filters }, null, now).map((row) => row.id);

  it("keeps papers added in the last days", () => {
    expect(ids({ addedWithinDays: 30 })).toEqual(["new"]);
  });

  it("keeps retracted and flagged papers", () => {
    expect(ids({ retractedOnly: true })).toEqual(["pulled", "concern"]);
  });
});

function withLibrary() {
  const backend = fakeBackend({ language: "en" });
  backend.tags = [{ id: "survey", name: "survey", color: "blue", paper_count: 1 }];
  backend.papers = [
    libraryPaper({ id: "p1", title: "First paper", year: 2023, tag_ids: ["survey"] }),
    libraryPaper({ id: "p2", title: "Second paper", year: 2015 }),
  ];
  backend.smartCollections = [
    {
      id: "recent",
      name: "Recent surveys",
      filter_version: 1,
      filter: {
        year_from: 2020,
        year_to: null,
        reading_status: null,
        tag_id: "survey",
        pdf: "any",
        publication_type: null,
        added_within_days: null,
        retracted_only: false,
      },
      paper_count: 1,
      error_code: null,
    },
    {
      id: "future",
      name: "From the future",
      filter_version: 2,
      filter: null,
      paper_count: null,
      error_code: "smart_collection.filter_unreadable",
    },
  ];
  backend.smartPapers = { recent: ["p1"] };
  render(<App platform={readyPlatform} fetch={backend.fetch} />);
  return { backend, user: userEvent.setup() };
}

function sidebar() {
  return screen.getByRole("navigation", { name: "Library" });
}

describe("smart collections", () => {
  it("are listed with their counts and open as the list", async () => {
    const { user } = withLibrary();
    await screen.findByText("Second paper");

    const nav = sidebar();
    expect(await within(nav).findByRole("button", { name: "Recent surveys" })).toBeInTheDocument();
    expect(within(nav).getByText(/made by a newer TEz/)).toBeInTheDocument();

    await user.click(within(nav).getByRole("button", { name: "Recent surveys" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Recent surveys" }),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.queryByText("Second paper")).not.toBeInTheDocument();
    });
    expect(screen.getByText("First paper")).toBeInTheDocument();
  });

  it("saves the filters on screen under a name and opens it", async () => {
    const { backend, user } = withLibrary();
    await screen.findByText("Second paper");
    const filters = screen.getByRole("group", { name: "Filters" });

    await user.selectOptions(within(filters).getByRole("combobox", { name: "Added" }), "30");
    await user.click(within(filters).getByRole("checkbox", { name: "Retracted or flagged" }));
    await user.click(within(filters).getByRole("button", { name: "Save as smart collection" }));
    await user.type(
      within(filters).getByRole("textbox", { name: "Smart collection name" }),
      "Pulled lately{Enter}",
    );

    await waitFor(() => {
      expect(useLibraryView.getState().scope).toEqual({ kind: "smart", id: "smart-3" });
    });
    const posted = backend.requests.find(
      (r) => r.method === "POST" && r.path === "/smart-collections",
    );
    expect(posted?.body).toEqual({
      name: "Pulled lately",
      filter: {
        year_from: null,
        year_to: null,
        reading_status: null,
        tag_id: null,
        pdf: "any",
        publication_type: null,
        added_within_days: 30,
        retracted_only: true,
      },
    });
  });

  it("deletes one after asking, and goes back to all papers", async () => {
    const { backend, user } = withLibrary();
    await screen.findByText("Second paper");
    const nav = sidebar();
    await user.click(await within(nav).findByRole("button", { name: "Recent surveys" }));

    await user.click(within(nav).getByRole("button", { name: "Delete Recent surveys" }));
    await user.click(await screen.findByRole("button", { name: "Delete" }));

    await waitFor(() => {
      expect(useLibraryView.getState().scope).toEqual({ kind: "all" });
    });
    expect(
      backend.requests.some((r) => r.method === "DELETE" && r.path === "/smart-collections/recent"),
    ).toBe(true);
  });
});
