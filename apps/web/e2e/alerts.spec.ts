// Task 70 acceptance: saved search → alert → the new paper in screening → in the citation graph,
// in one session through the UI. The sources answer from files (ADR 0043), so no test reaches
// the network: the second answer holds one paper the first did not.
import { writeFileSync } from "node:fs";
import path from "node:path";

import { expect, test, type APIRequestContext } from "@playwright/test";

import { backend, openApp } from "./helpers";

function fixtures() {
  const folder = process.env.TEZ_E2E_FIXTURES;
  if (!folder) throw new Error("no source fixtures folder (global setup)");
  return folder;
}

/** What OpenAlex answers next; the other sources have no file and find nothing. */
function openAlexAnswers(records: { title: string; doi: string; year: number }[]) {
  const body = {
    total: records.length,
    records: records.map(({ title, doi, year }) => ({
      title,
      year,
      identifiers: { doi },
      authors: [{ display_name: "Ayşe Yılmaz", family: "Yılmaz", given: "Ayşe" }],
      abstract: `An abstract about ${title.toLowerCase()}.`,
    })),
  };
  writeFileSync(path.join(fixtures(), "openalex.json"), JSON.stringify(body), "utf8");
}

async function graphTitles(request: APIRequestContext, reviewId: string) {
  const { api, headers } = backend();
  const response = await request.get(`${api}/citations/graph?review_id=${reviewId}`, { headers });
  const graph = (await response.json()) as { nodes: { id: string; title: string }[] };
  return graph.nodes;
}

test("a saved search's alert brings a new paper to screening and the graph", async ({
  page,
  request,
}) => {
  test.setTimeout(90_000);
  const stamp = String(Date.now());
  const title = `Alerts ${stamp}`;
  const storks = { title: `Stork nests ${stamp}`, doi: `10.5555/alert.${stamp}.0`, year: 2024 };
  const ibises = { title: `Ibis nests ${stamp}`, doi: `10.5555/alert.${stamp}.1`, year: 2025 };
  openAlexAnswers([storks]);

  // 1. A review through the wizard: the screens work on the active review.
  await openApp(page, "/review");
  await page.getByRole("button", { name: "New review" }).click();
  const wizard = page.getByRole("dialog", { name: "New review" });
  await wizard.getByRole("textbox", { name: "Title" }).fill(title);
  await wizard.getByRole("button", { name: "Next" }).click();
  await wizard.getByRole("textbox", { name: "Research question 1" }).fill("Where do they nest?");
  await wizard.getByRole("button", { name: "Create review" }).click();
  await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();

  // 2. A search from the search screen; its one paper goes to the review.
  await page.evaluate(() => {
    window.location.hash = "/search";
  });
  await page.getByRole("textbox", { name: "Search query" }).fill(`nests ${stamp}`);
  await page.getByRole("button", { name: "Search", exact: true }).click();
  const results = page.getByRole("region", { name: "Results" });
  await page.getByRole("checkbox", { name: `Select: ${storks.title}` }).check();
  await page.getByRole("button", { name: "Add to review (1)" }).click();
  await expect(page.getByText("1 added, 0 already there")).toBeVisible();

  // 3. Its query saved, with a new-paper alert.
  await page.getByRole("button", { name: "Save query" }).click();
  await page.getByRole("textbox", { name: "Search name" }).fill(`Nests ${stamp}`);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText(`Saved as “Nests ${stamp}”`)).toBeVisible();
  // The box follows the saved state: it turns on once the backend has it.
  const alert = page.getByRole("checkbox", { name: "New-paper alert" });
  await alert.click();
  await expect(alert).toBeChecked();

  // 4. A week later the source has one more paper: "Check now" runs the alert in the worker.
  openAlexAnswers([storks, ibises]);
  await page.getByRole("button", { name: "Check now" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Checking the sources" })).toBeVisible();
  const sidebar = page.getByRole("navigation", { name: "Saved searches" });
  const saved = sidebar.getByRole("button", { name: new RegExp(`Nests ${stamp}`) });
  await expect(saved.getByLabel("1 new paper")).toBeVisible({ timeout: 30_000 });

  // 5. The alert's results: only the new paper is marked, and it goes to the review.
  await saved.click();
  const rows = results.getByRole("listitem");
  await expect(rows.filter({ hasText: ibises.title })).toContainText("New");
  await expect(rows.filter({ hasText: storks.title })).not.toContainText("New");
  // The paper picked from the first search stays picked: it is already in the review.
  await page.getByRole("checkbox", { name: `Select: ${ibises.title}` }).check();
  await page.getByRole("button", { name: "Add to review (2)" }).click();
  await expect(page.getByText("1 added, 1 already there")).toBeVisible();
  // The citation graph is drawn from the library: both papers are kept there too.
  await page.getByRole("button", { name: "Add to library (2)" }).click();
  await expect(page.getByText("2 added, 0 already there")).toBeVisible();

  // 6. Screening: both papers wait at title and abstract; both are included by keyboard.
  await page.evaluate(() => {
    window.location.hash = "/screening?stage=title_abstract";
  });
  const heading = page.locator("main main h1");
  for (let left = 2; left > 0; left -= 1) {
    await expect(heading).toHaveText(new RegExp(`(Stork|Ibis) nests ${stamp}`));
    await page.keyboard.press("i");
  }
  await expect(page.getByText("No records left in this view.")).toBeVisible();

  // 7. The citation graph of the review's included papers holds the alert's paper.
  const { api, headers } = backend();
  const reviews = (await (await request.get(`${api}/reviews`, { headers })).json()) as {
    id: string;
    title: string;
  }[];
  const reviewId = reviews.find((review) => review.title === title)?.id ?? "";
  const nodes = await graphTitles(request, reviewId);
  expect(nodes.map((node) => node.title).sort()).toEqual([ibises.title, storks.title]);
  await page.evaluate(() => {
    window.location.hash = "/graph";
  });
  await page.getByRole("checkbox", { name: /Only papers included in the review/ }).check();
  await expect(page.getByText("2 papers · 0 citations")).toBeVisible();
  const ibisId = nodes.find((node) => node.title === ibises.title)?.id ?? "";
  await expect
    .poll(() =>
      page.evaluate(
        (id) =>
          (
            window as unknown as {
              __tezGraph?: { getGraph: () => { hasNode: (key: string) => boolean } };
            }
          ).__tezGraph
            ?.getGraph()
            .hasNode(id) ?? false,
        ibisId,
      ),
    )
    .toBe(true);
});
