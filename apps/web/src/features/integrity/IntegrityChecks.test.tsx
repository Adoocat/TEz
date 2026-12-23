// Task 64: what the retraction check found, where it matters. The export screen lists flagged
// library papers and can check again; the review panel warns about retracted included studies.
// The check itself (Crossref, OpenAlex, sticky flags) is the backend's: test_integrity.py.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "@/app/App";
import { useLayoutStore } from "@/app/layout/uiStore";
import { useJobsStore } from "@/features/jobs/store";
import { useLibraryView } from "@/features/library/store";
import { useActiveReviewStore } from "@/features/reviews/store";
import { fakeBackend, readyPlatform, review } from "@/test/fakeBackend";

beforeEach(() => {
  localStorage.clear();
  useJobsStore.setState({ jobs: {} });
  useLayoutStore.setState({ sidebarOpen: false, inspectorOpen: false });
  useActiveReviewStore.setState({ activeReviewId: null });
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

const flagged = {
  last_checked_at: "2026-12-20T10:00:00Z",
  papers: [
    {
      paper_id: "linc",
      title: "Downregulation of LINC",
      year: 2019,
      doi: "10.1177/1758835919874651",
      retraction_status: "retracted" as const,
      notices: [
        {
          kind: "retraction" as const,
          doi: "10.1177/17588359211061903",
          title: "Retraction notice",
        },
      ],
    },
    {
      paper_id: "vaccine",
      title: "Virus-like nanoparticle vaccine",
      year: 2016,
      doi: null,
      retraction_status: "none" as const,
      notices: [{ kind: "correction" as const, doi: null, title: "Correction: vaccine" }],
    },
  ],
};

describe("retraction check", () => {
  it("lists flagged papers on the export screen and checks again on request", async () => {
    window.location.hash = "#/export";
    const backend = fakeBackend({ language: "en" });
    backend.integrity = { "": flagged };
    render(<App platform={readyPlatform} fetch={backend.fetch} />);

    const section = await screen.findByRole("region", { name: "Retraction check" });
    const list = await within(section).findByRole("list");
    const items = within(list).getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Downregulation of LINC (2019)");
    expect(items[0]).toHaveTextContent("Retracted · Retraction notice");
    expect(items[1]).toHaveTextContent("Corrected · Correction: vaccine");

    await userEvent.click(within(section).getByRole("button", { name: "Check now" }));
    expect(await within(section).findByRole("status")).toHaveTextContent(
      "Checking in the background.",
    );
    expect(backend.integrityChecks).toBe(1);

    await userEvent.click(within(list).getByRole("button", { name: /Downregulation of LINC/ }));
    expect(window.location.hash).toBe("#/library");
    expect(useLibraryView.getState().selectedPaperId).toBe("linc");
  });

  it("says when nothing is flagged and when no check has run", async () => {
    window.location.hash = "#/export";
    const backend = fakeBackend({ language: "en" });
    render(<App platform={readyPlatform} fetch={backend.fetch} />);

    const section = await screen.findByRole("region", { name: "Retraction check" });
    expect(await within(section).findByText(/Not checked yet/)).toBeInTheDocument();
  });

  it("warns in the review panel about retracted included studies only", async () => {
    window.location.hash = "#/review";
    useActiveReviewStore.setState({ activeReviewId: "review-1" });
    const backend = fakeBackend({ language: "en" });
    backend.reviews = [review({ id: "review-1" })];
    backend.integrity = { "review-1": flagged };
    render(<App platform={readyPlatform} fetch={backend.fetch} />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(
      "1 included study was retracted or is under an expression of concern.",
    );
    expect(alert).toHaveTextContent("Downregulation of LINC");
    expect(alert).not.toHaveTextContent("Virus-like");
  });
});
