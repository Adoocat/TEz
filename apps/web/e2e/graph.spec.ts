// Task 60 acceptance: with 2000 papers and 20,000 citations, panning and zooming the citation
// graph stays smooth (measured here, frames printed for the progress log); a paper picked in
// the graph opens in the inspector, and its PDF in the reader.
import { expect, test, type Page } from "@playwright/test";

import { addPdf, backend, makePdf, openApp } from "./helpers";

interface Graph {
  nodes: { id: string; title: string; label: string; year: number; cited_by: number }[];
  edges: { source: string; target: string }[];
}

/** A made-up graph: clusters of related papers, the older and much cited ones cited more. */
function bigGraph(papers: number, citations: number): Graph {
  let seed = 2026;
  const random = () => {
    seed = (seed * 1664525 + 1013904223) % 4294967296;
    return seed / 4294967296;
  };
  const ids = Array.from({ length: papers }, (_, i) => `p${String(i)}`);
  const seen = new Set<string>();
  const edges: Graph["edges"] = [];
  const citedBy = new Array<number>(papers).fill(0);
  while (edges.length < citations) {
    const source = Math.floor(random() * papers);
    const cluster = source % 12;
    const target = (Math.floor(random() * random() * (papers / 12)) * 12 + cluster) % papers;
    const key = `${String(source)}>${String(target)}`;
    if (source === target || seen.has(key)) continue;
    seen.add(key);
    citedBy[target] = (citedBy[target] ?? 0) + 1;
    edges.push({ source: ids[source] ?? "", target: ids[target] ?? "" });
  }
  return {
    nodes: ids.map((id, i) => ({
      id,
      title: `Paper ${id}`,
      label: `Author${String(i % 97)} ${String(2000 + (i % 25))}`,
      year: 2000 + (i % 25),
      cited_by: citedBy[i] ?? 0,
    })),
    edges,
  };
}

// Headless Chromium draws WebGL in software (SwiftShader) unless told to use the GPU; a
// smoothness figure from software drawing says nothing about the app.
test.use({ launchOptions: { args: ["--enable-gpu", "--use-angle=d3d11"] } });

async function drawsInSoftware(page: Page) {
  return page.evaluate(() => {
    const gl = document.createElement("canvas").getContext("webgl2");
    const info = gl?.getExtension("WEBGL_debug_renderer_info");
    const renderer = info ? String(gl?.getParameter(info.UNMASKED_RENDERER_WEBGL)) : "";
    return renderer === "" || /swiftshader|llvmpipe|software/i.test(renderer);
  });
}

async function serveGraph(page: Page, graph: Graph) {
  await page.route("**/citations/graph*", (route) => route.fulfill({ json: graph }));
}

async function settled(page: Page) {
  await expect(page.getByTestId("citation-graph")).toHaveAttribute("data-settled", "true", {
    timeout: 20_000,
  });
}

/** Where a paper is on the screen, from the positions the graph draws with. */
async function placeOf(page: Page, paperId: string) {
  return page.evaluate((id) => {
    const sigma = (
      window as unknown as {
        __tezGraph: {
          getGraph: () => { getNodeAttributes: (key: string) => { x: number; y: number } };
          graphToViewport: (p: { x: number; y: number }) => { x: number; y: number };
        };
      }
    ).__tezGraph;
    const at = sigma.getGraph().getNodeAttributes(id);
    const point = sigma.graphToViewport({ x: at.x, y: at.y });
    const box = document.querySelector("[data-testid=citation-graph]")?.getBoundingClientRect();
    return { x: (box?.left ?? 0) + point.x, y: (box?.top ?? 0) + point.y };
  }, paperId);
}

test("2000 papers and 20,000 citations pan and zoom smoothly", async ({ page }) => {
  test.setTimeout(90_000);
  await serveGraph(page, bigGraph(2000, 20_000));
  await openApp(page, "/graph");
  await expect(page.getByText("2000 papers · 20000 citations")).toBeVisible({ timeout: 20_000 });
  await settled(page);

  const canvas = await page.getByTestId("citation-graph").boundingBox();
  if (!canvas) throw new Error("no graph on the screen");
  const centre = { x: canvas.x + canvas.width / 2, y: canvas.y + canvas.height / 2 };

  // Count frames while zooming in and out with the wheel and panning with the mouse.
  await page.evaluate(() => {
    const frames: number[] = [];
    (window as unknown as { __frames: number[] }).__frames = frames;
    const tick = (time: number) => {
      frames.push(time);
      if (frames.length < 100_000) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  await page.mouse.move(centre.x, centre.y);
  for (let i = 0; i < 6; i += 1) {
    await page.mouse.wheel(0, -240);
    await page.waitForTimeout(80);
  }
  await page.mouse.down();
  for (let i = 0; i < 30; i += 1) {
    await page.mouse.move(centre.x + i * 6, centre.y + i * 3);
  }
  await page.mouse.up();
  for (let i = 0; i < 6; i += 1) {
    await page.mouse.wheel(0, 240);
    await page.waitForTimeout(80);
  }
  const frames = await page.evaluate(() => (window as unknown as { __frames: number[] }).__frames);
  const gaps = frames.slice(1).map((time, i) => time - (frames[i] ?? time));
  gaps.sort((a, b) => a - b);
  const median = gaps[Math.floor(gaps.length / 2)] ?? Infinity;
  const p95 = gaps[Math.floor(gaps.length * 0.95)] ?? Infinity;
  console.log(
    `graph 2000/20000: ${String(gaps.length)} frames, median ${median.toFixed(1)} ms, p95 ${p95.toFixed(1)} ms`,
  );
  // A machine without a GPU (CI) draws in software: the figures are printed, not judged.
  test.skip(
    await drawsInSoftware(page),
    "WebGL is drawn in software here: frame times say nothing",
  );
  // Smooth: frames at the display's 60 fps, few slower ones (labels come back after a move).
  expect(median).toBeLessThan(20);
  expect(p95).toBeLessThan(50);
});

test("a paper picked in the graph opens in the inspector and its PDF in the reader", async ({
  page,
  request,
}) => {
  const attachmentId = await addPdf(request, "graph-paper.pdf", makePdf(2, "Graph paper"));
  const { api, headers } = backend();
  const attachment = (await (
    await request.get(`${api}/attachments/${attachmentId}`, { headers })
  ).json()) as { paper_id: string };
  // The real paper among two made-up ones that cite it.
  await serveGraph(page, {
    nodes: [
      {
        id: attachment.paper_id,
        title: "Graph paper",
        label: "Graph 2026",
        year: 2026,
        cited_by: 2,
      },
      { id: "x1", title: "One", label: "One 2026", year: 2026, cited_by: 0 },
      { id: "x2", title: "Two", label: "Two 2026", year: 2026, cited_by: 0 },
    ],
    edges: [
      { source: "x1", target: attachment.paper_id },
      { source: "x2", target: attachment.paper_id },
    ],
  });
  await openApp(page, "/graph");
  await settled(page);

  const place = await placeOf(page, attachment.paper_id);
  await page.mouse.click(place.x, place.y);

  const inspector = page.getByRole("complementary", { name: "Inspector" });
  await expect(inspector.getByText(/graph[- ]paper/i).first()).toBeVisible();
  await inspector.getByRole("button", { name: "Open PDF" }).click();
  await expect(page.getByRole("document", { name: "graph-paper.pdf" })).toBeVisible();
  await expect(page.getByText("of 2")).toBeVisible();
});
