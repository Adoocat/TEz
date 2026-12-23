// Task 60: the citation graph screen. Drawing needs WebGL, which jsdom has not: the canvas is
// replaced by a list of what it would draw. Drawing, panning and zooming are measured in
// e2e/graph.spec.ts.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "@/app/App";
import { useLayoutStore } from "@/app/layout/uiStore";
import { useJobsStore } from "@/features/jobs/store";
import { useLibraryView } from "@/features/library/store";
import { fakeBackend, readyPlatform, review } from "@/test/fakeBackend";

import type { BuiltGraph } from "./buildGraph";
import { noFilters, useGraphView } from "./store";

vi.mock("./GraphCanvas", () => ({
  // React 19 hands a function component its ref as a prop; the fake has no controls.
  GraphCanvas: function FakeCanvas({
    built,
    onSelect,
  }: {
    built: BuiltGraph;
    onSelect: (id: string | null) => void;
  }) {
    return (
      <ul aria-label="Drawn papers">
        {built.graph.mapNodes((node, attributes) => (
          <li key={node}>
            <button
              type="button"
              onClick={() => {
                onSelect(node);
              }}
            >
              {attributes.label}
            </button>
          </li>
        ))}
      </ul>
    );
  },
}));

beforeEach(() => {
  localStorage.clear();
  useJobsStore.setState({ jobs: {} });
  useLayoutStore.setState({ sidebarOpen: true, inspectorOpen: true });
  useGraphView.setState({ filters: noFilters });
  useLibraryView.setState({ selectedPaperId: null });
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
  vi.unstubAllGlobals();
});

function setUp(configure: (backend: ReturnType<typeof fakeBackend>) => void = () => undefined) {
  window.location.hash = "#/graph";
  const backend = fakeBackend({ language: "en" });
  backend.citationGraph = {
    nodes: [
      { id: "storks", title: "Storks on chimneys", label: "Yılmaz 2019", year: 2019, cited_by: 2 },
      { id: "herons", title: "Herons", label: "Kaya 2021", year: 2021, cited_by: 1 },
      { id: "egrets", title: "Egrets", label: "Demir 2024", year: 2024, cited_by: 0 },
    ],
    edges: [
      { source: "herons", target: "storks" },
      { source: "egrets", target: "storks" },
      { source: "egrets", target: "herons" },
    ],
  };
  configure(backend);
  render(<App platform={readyPlatform} fetch={backend.fetch} />);
  return { backend, user: userEvent.setup() };
}

describe("citation graph", () => {
  it("draws the library's papers and citations, with counts and the most cited", async () => {
    setUp();

    const drawn = await screen.findByRole("list", { name: "Drawn papers" });
    expect(
      within(drawn)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["Yılmaz 2019", "Kaya 2021", "Demir 2024"]);
    expect(screen.getByText("3 papers · 3 citations")).toBeInTheDocument();
    const mostCited = screen.getByRole("heading", { name: "Most cited in the library" });
    const section = mostCited.parentElement;
    if (!section) throw new Error("the list has no section");
    const list = within(section).getAllByRole("button");
    expect(list.map((b) => b.textContent)).toEqual([
      "Yılmaz 20192 citations",
      "Kaya 20211 citation",
    ]);
  });

  it("opens a picked paper in the inspector", async () => {
    const { backend, user } = setUp();
    const drawn = await screen.findByRole("list", { name: "Drawn papers" });

    await user.click(within(drawn).getByRole("button", { name: "Kaya 2021" }));

    expect(useLibraryView.getState().selectedPaperId).toBe("herons");
    await waitFor(() => {
      expect(backend.requests.some((r) => r.path === "/papers/herons")).toBe(true);
    });
  });

  it("asks for the papers passing the filters", async () => {
    const { backend, user } = setUp((b) => {
      b.reviews = [review({ id: "r1", title: "Stork SLR" })];
      b.collections = [
        {
          id: "c1",
          name: "Thesis",
          parent_id: null,
          sort_order: 0,
          is_system: false,
          paper_count: 2,
        },
      ];
    });
    await screen.findByRole("list", { name: "Drawn papers" });

    await user.type(screen.getByRole("spinbutton", { name: "From" }), "2020");
    await user.selectOptions(screen.getByRole("combobox", { name: "Collection" }), "c1");
    await user.click(screen.getByRole("checkbox", { name: /Only papers included/ }));

    await waitFor(() => {
      const last = new URLSearchParams(backend.citationGraphQueries.at(-1));
      expect(Object.fromEntries(last)).toEqual({
        year_from: "2020",
        collection_id: "c1",
        review_id: "r1",
      });
    });
  });

  it("says when there are no citations yet, and looks them up again on request", async () => {
    const { backend, user } = setUp((b) => {
      b.citationGraph = { ...b.citationGraph, edges: [] };
    });

    expect(await screen.findByText("No citations between these papers yet.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Look up citations again" }));

    expect(await screen.findByRole("status")).toHaveTextContent(/looked up in the background/);
    expect(
      backend.requests.some((r) => r.method === "POST" && r.path === "/citations/refresh"),
    ).toBe(true);
  });
});
