// The citation graph as graphology holds it for drawing (Task 60): node size from library
// citations, colour from the Louvain cluster (derived here, never stored), the most cited
// papers always labelled. Positions start on a spiral; the layout moves them in a worker.
import Graph from "graphology";
import louvain from "graphology-communities-louvain";

import type { CitationGraph } from "./api";

export interface NodeAttributes {
  x: number;
  y: number;
  size: number;
  color: string;
  /** The cluster's colour, which a selection only lends out. */
  baseColor: string;
  label: string;
  /** Among the most cited: labelled at any zoom. */
  central: boolean;
  forceLabel: boolean;
  zIndex: number;
  cluster: number | null;
  [key: string]: unknown;
}

export interface Cluster {
  id: number;
  size: number;
  color: string;
}

export interface BuiltGraph {
  graph: Graph<NodeAttributes>;
  /** Clusters of two papers or more, largest first; a lone paper has none. */
  clusters: Cluster[];
}

export interface Palette {
  clusters: string[];
  /** For papers in no cluster. */
  muted: string;
  edge: string;
  /** The selected paper. */
  selected: string;
  label: string;
}

/** How many of the most cited papers keep their label at any zoom. */
export const ALWAYS_LABELLED = 12;
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));

export function nodeSize(citedBy: number): number {
  return Math.min(4 + 2.5 * Math.sqrt(citedBy), 28);
}

export function buildGraph(data: CitationGraph, palette: Palette): BuiltGraph {
  const graph = new Graph<NodeAttributes>({ type: "directed", allowSelfLoops: false });
  const labelled = new Set(
    data.nodes
      .filter((node) => node.cited_by > 0)
      .sort((a, b) => b.cited_by - a.cited_by || a.id.localeCompare(b.id))
      .slice(0, ALWAYS_LABELLED)
      .map((node) => node.id),
  );
  data.nodes.forEach((node, index) => {
    const radius = Math.sqrt(index + 1);
    graph.addNode(node.id, {
      x: radius * Math.cos(index * GOLDEN_ANGLE),
      y: radius * Math.sin(index * GOLDEN_ANGLE),
      size: nodeSize(node.cited_by),
      color: palette.muted,
      baseColor: palette.muted,
      label: node.label,
      central: labelled.has(node.id),
      forceLabel: labelled.has(node.id),
      zIndex: 0,
      cluster: null,
    });
  });
  for (const edge of data.edges) {
    if (
      graph.hasNode(edge.source) &&
      graph.hasNode(edge.target) &&
      !graph.hasEdge(edge.source, edge.target)
    ) {
      graph.addDirectedEdge(edge.source, edge.target, { color: palette.edge, size: 1 });
    }
  }
  return { graph, clusters: colourClusters(graph, palette) };
}

function colourClusters(graph: Graph<NodeAttributes>, palette: Palette): Cluster[] {
  if (graph.size === 0) return [];
  const communities = louvain(graph, { rng: seededRandom(2026) });
  const members = new Map<number, string[]>();
  for (const [node, community] of Object.entries(communities)) {
    members.set(community, [...(members.get(community) ?? []), node]);
  }
  const clusters = [...members.entries()]
    .filter(([, nodes]) => nodes.length > 1)
    .sort((a, b) => b[1].length - a[1].length || a[0] - b[0]);
  return clusters.map(([, nodes], rank) => {
    const color = palette.clusters[rank % palette.clusters.length] ?? palette.muted;
    for (const node of nodes) {
      graph.mergeNodeAttributes(node, { color, baseColor: color, cluster: rank });
    }
    return { id: rank, size: nodes.length, color };
  });
}

/** The same clusters for the same graph, on every visit. */
function seededRandom(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return state / 4294967296;
  };
}
