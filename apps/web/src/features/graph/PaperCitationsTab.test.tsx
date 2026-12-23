// Task 61: the inspector's Citations tab. Library papers lead to themselves, the rest are
// marked; a source that cannot answer is named; from an included paper a snowballing round
// starts (the round's search run is the backend's, tested in test_snowballing.py).
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "@/app/App";
import { useLayoutStore } from "@/app/layout/uiStore";
import { useJobsStore } from "@/features/jobs/store";
import { useLibraryView } from "@/features/library/store";
import { useActiveReviewStore } from "@/features/reviews/store";
import { fakeBackend, libraryPaper, paperDetail, readyPlatform, review } from "@/test/fakeBackend";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  localStorage.clear();
  useJobsStore.setState({ jobs: {} });
  useLayoutStore.setState({ sidebarOpen: false, inspectorOpen: true });
  useActiveReviewStore.setState({ activeReviewId: "review-1" });
  useLibraryView.setState({ selectedPaperId: "storks" });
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

function row(title: string, paperId: string | null, year = 2020) {
  return {
    paper_id: paperId,
    title,
    first_author: "Kaya",
    year,
    doi: null,
    sources: ["openalex"],
  };
}

function setUp({ included = true }: { included?: boolean } = {}) {
  window.location.hash = "#/library";
  const backend = fakeBackend({ language: "en" });
  backend.reviews = [review({ id: "review-1" })];
  backend.papers = [
    libraryPaper({ id: "storks", title: "Storks on chimneys" }),
    libraryPaper({ id: "herons", title: "Herons of the delta" }),
  ];
  backend.details = {
    storks: paperDetail({ id: "storks", title: "Storks on chimneys" }),
    herons: paperDetail({ id: "herons", title: "Herons of the delta" }),
  };
  backend.paperCitations = {
    storks: {
      references: [row("Herons of the delta", "herons"), row("Ibises", null, 2019)],
      cited_by: [row("Egrets", null, 2024)],
      errors: [{ source: "semantic_scholar", code: "source.network" }],
    },
  };
  const posted: unknown[] = [];
  const fetch = async (request: Request) => {
    const path = new URL(request.url, "http://test").pathname;
    if (path === "/reviews/review-1/snowball/seeds") {
      return json(
        included
          ? [
              {
                paper_id: "storks",
                title: "Storks on chimneys",
                first_author: "Yılmaz",
                year: 2024,
                origin: "database",
                round: 0,
                included_at: "title_abstract",
                traceable: true,
                followed: [],
              },
            ]
          : [],
      );
    }
    if (path === "/reviews/review-1/snowball" && request.method === "POST") {
      posted.push(await request.json());
      return json({ search_id: "s1", round: 1, job_id: "job-1" }, 202);
    }
    return backend.fetch(request);
  };
  render(<App platform={readyPlatform} fetch={fetch} />);
  return { backend, posted, user: userEvent.setup() };
}

async function openTab(user: ReturnType<typeof userEvent.setup>) {
  const inspector = await screen.findByRole("complementary", { name: "Inspector" });
  await user.click(await within(inspector).findByRole("radio", { name: "Citations" }));
  return inspector;
}

describe("the inspector's Citations tab", () => {
  it("lists references and citing papers, library papers leading to themselves", async () => {
    const { user } = setUp();
    const inspector = await openTab(user);

    const references = await within(inspector).findByRole("region", { name: "References (2)" });
    expect(within(references).getByText("Ibises")).toBeInTheDocument();
    expect(within(references).getByText(/not in library/)).toBeInTheDocument();
    const citedBy = within(inspector).getByRole("region", { name: "Cited by (1)" });
    expect(within(citedBy).getByText("Egrets")).toBeInTheDocument();
    expect(
      within(inspector).getByText(/Semantic Scholar did not answer: The source could not be/),
    ).toBeInTheDocument();

    await user.click(within(references).getByRole("button", { name: /Herons of the delta/ }));
    expect(useLibraryView.getState().selectedPaperId).toBe("herons");
    expect(
      await within(inspector).findByRole("heading", { name: "Herons of the delta" }),
    ).toBeInTheDocument();
    // The tab stays open on the next paper.
    expect(within(inspector).getByRole("radio", { name: "Citations" })).toBeChecked();
  });

  it("starts a snowballing round from an included paper", async () => {
    const { posted, user } = setUp();
    const inspector = await openTab(user);

    const button = await within(inspector).findByRole("button", { name: "Add all to screening" });
    await vi.waitFor(() => {
      expect(button).toBeEnabled();
    });
    await user.click(button);

    expect(await within(inspector).findByRole("status")).toHaveTextContent(
      "Snowballing round 1 started",
    );
    expect(posted).toEqual([
      {
        paper_ids: ["storks"],
        directions: ["backward", "forward"],
        sources: ["openalex", "semantic_scholar"],
        limit: 1000,
        initiated_via: "gui",
      },
    ]);
  });

  it("asks to include the paper before snowballing from it", async () => {
    const { user } = setUp({ included: false });
    const inspector = await openTab(user);

    expect(
      await within(inspector).findByText(/Include this paper in the active review/),
    ).toBeInTheDocument();
    expect(within(inspector).getByRole("button", { name: "Add all to screening" })).toBeDisabled();
  });
});
