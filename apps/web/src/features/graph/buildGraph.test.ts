// Task 60: what the citation graph draws. Sizes follow library citations, colours follow
// clusters found on the fly, the most cited papers keep their labels.
import { describe, expect, it } from "vitest";

import type { CitationGraph } from "./api";
import { ALWAYS_LABELLED, buildGraph, nodeSize, type Palette } from "./buildGraph";

const palette: Palette = {
  clusters: ["#111111", "#222222"],
  muted: "#999999",
  edge: "#cccccc",
  selected: "#000000",
  label: "#000000",
};

function node(id: string, citedBy = 0) {
  return { id, title: `Paper ${id}`, label: `${id} 2024`, year: 2024, cited_by: citedBy };
}

/** Two groups citing within themselves, one bridge between them, and a lone paper. */
const twoGroups: CitationGraph = {
  nodes: [
    node("a1", 3),
    node("a2", 1),
    node("a3", 1),
    node("a4"),
    node("b1", 2),
    node("b2", 1),
    node("b3"),
    node("lone"),
  ],
  edges: [
    { source: "a2", target: "a1" },
    { source: "a3", target: "a1" },
    { source: "a4", target: "a1" },
    { source: "a4", target: "a2" },
    { source: "a4", target: "a3" },
    { source: "b2", target: "b1" },
    { source: "b3", target: "b1" },
    { source: "b3", target: "b2" },
    { source: "a3", target: "b1" },
    { source: "a3", target: "missing" },
  ],
};

describe("buildGraph", () => {
  it("keeps every paper and the citations between them, arrows from citing to cited", () => {
    const { graph } = buildGraph(twoGroups, palette);
    expect(graph.order).toBe(8);
    expect(graph.size).toBe(9); // the citation of a paper not shown is left out
    expect(graph.hasDirectedEdge("a2", "a1")).toBe(true);
    expect(graph.hasDirectedEdge("a1", "a2")).toBe(false);
  });

  it("sizes papers by their citations in the library", () => {
    const { graph } = buildGraph(twoGroups, palette);
    expect(graph.getNodeAttribute("a1", "size")).toBe(nodeSize(3));
    expect(nodeSize(3)).toBeGreaterThan(nodeSize(1));
    expect(nodeSize(1)).toBeGreaterThan(nodeSize(0));
    expect(nodeSize(10_000)).toBe(28);
  });

  it("colours the clusters it finds, and leaves a lone paper muted", () => {
    const { graph, clusters } = buildGraph(twoGroups, palette);
    expect(clusters.map((c) => c.size)).toEqual([4, 3]);
    expect(clusters.map((c) => c.color)).toEqual(["#111111", "#222222"]);
    const colourOf = (id: string) => graph.getNodeAttribute(id, "color");
    expect(new Set(["a1", "a2", "a3", "a4"].map(colourOf))).toEqual(new Set(["#111111"]));
    expect(new Set(["b1", "b2", "b3"].map(colourOf))).toEqual(new Set(["#222222"]));
    expect(colourOf("lone")).toBe("#999999");
    // The same graph gives the same clusters every time.
    expect(buildGraph(twoGroups, palette).clusters).toEqual(clusters);
  });

  it("labels the most cited papers at any zoom", () => {
    const many: CitationGraph = {
      nodes: Array.from({ length: 30 }, (_, i) => node(`p${String(i).padStart(2, "0")}`, i)),
      edges: [],
    };
    const { graph } = buildGraph(many, palette);
    const central = graph.filterNodes((_, attributes) => attributes.central);
    expect(central).toHaveLength(ALWAYS_LABELLED);
    expect(central).toContain("p29");
    expect(central).not.toContain("p00"); // never cited
  });
});
