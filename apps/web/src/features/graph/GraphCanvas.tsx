// The citation graph drawn with Sigma (WebGL) and laid out by ForceAtlas2 in a Web Worker, so
// 2000 papers and 20,000 citations pan and zoom smoothly (Task 60). Arrows point from the
// citing paper to the cited one. A click on a paper selects it; on the background, clears it.
import FA2Layout from "graphology-layout-forceatlas2/worker";
import forceAtlas2 from "graphology-layout-forceatlas2";
import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import Sigma, { DEFAULT_STYLES, type Camera } from "sigma";
import { extremityArrow, layerPlain, pathLine } from "sigma/rendering";

import type { BuiltGraph, Palette } from "./buildGraph";

export interface GraphControls {
  zoomIn: () => void;
  zoomOut: () => void;
  fit: () => void;
}

interface Props {
  built: BuiltGraph;
  palette: Pick<Palette, "selected" | "label">;
  selectedId: string | null;
  onSelect: (paperId: string | null) => void;
  label: string;
}

/** The paper drawn under a point of the canvas (CSS pixels), if any. */
export function nearestNode(
  renderer: Pick<Sigma, "graphToViewport" | "getNodeDisplayData">,
  graph: BuiltGraph["graph"],
  x: number,
  y: number,
): string | null {
  let found: string | null = null;
  let best = Infinity;
  graph.forEachNode((node, attributes) => {
    const at = renderer.graphToViewport({ x: attributes.x, y: attributes.y });
    const distance = Math.hypot(at.x - x, at.y - y);
    // Node sizes are screen pixels; a small paper is still easy to hit.
    const size = renderer.getNodeDisplayData(node)?.size ?? attributes.size;
    if (distance <= Math.max(size, 6) + 2 && distance < best) {
      best = distance;
      found = node;
    }
  });
  return found;
}

const NAMED_NEIGHBOURS = 12;

// Long enough to settle a few thousand papers; the worker keeps the page responsive meanwhile.
function layoutMillis(order: number): number {
  return Math.min(1500 + order * 2, 6000);
}

export const GraphCanvas = forwardRef<GraphControls, Props>(function GraphCanvas(
  { built, palette, selectedId, onSelect, label },
  ref,
) {
  const container = useRef<HTMLDivElement>(null);
  const sigma = useRef<{ getCamera: () => Camera } | null>(null);
  const select = useRef(onSelect);
  select.current = onSelect;

  useImperativeHandle(ref, () => ({
    zoomIn: () => void sigma.current?.getCamera().zoomIn({ duration: 200 }),
    zoomOut: () => void sigma.current?.getCamera().zoomOut({ duration: 200 }),
    fit: () => void sigma.current?.getCamera().reset({ duration: 200 }),
  }));

  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const { graph } = built;
    const renderer = new Sigma(graph, element, {
      styles: {
        ...DEFAULT_STYLES,
        nodes: {
          ...DEFAULT_STYLES.nodes,
          // The most cited and the selected paper's neighbourhood are always named; the rest
          // as zooming in makes room.
          labelVisibility: (attributes, state) =>
            state.isHovered || attributes.forceLabel ? "visible" : "auto",
          labelColor: palette.label,
          labelSize: 12,
        },
      },
      settings: {
        labelRenderedSizeThreshold: 6,
        hideLabelsOnMove: true,
        minCameraRatio: 0.02,
        maxCameraRatio: 4,
        stagePadding: 24,
      },
      primitives: {
        edges: {
          paths: [pathLine()],
          extremities: [extremityArrow()],
          layers: [layerPlain()],
          defaultHead: "arrow",
        },
      },
    });
    sigma.current = renderer;
    // Sigma 4.1's own picking misses on displays scaled other than 100% (it reads its picking
    // buffer as if the canvas were scaled), so a click finds the nearest paper here, from the
    // positions sigma draws with. A drag (panning) is not a click.
    let pressed: { x: number; y: number } | null = null;
    const onDown = (event: PointerEvent) => {
      pressed = { x: event.clientX, y: event.clientY };
    };
    const onUp = (event: PointerEvent) => {
      if (!pressed || Math.hypot(event.clientX - pressed.x, event.clientY - pressed.y) > 4) return;
      const box = element.getBoundingClientRect();
      select.current(
        nearestNode(renderer, graph, event.clientX - box.left, event.clientY - box.top),
      );
    };
    element.addEventListener("pointerdown", onDown);
    element.addEventListener("pointerup", onUp);
    // On a display scaled other than 100%, sigma 4.1 first sizes its canvas in CSS pixels
    // but draws in device pixels: the graph comes out enlarged and off centre. Sizing again
    // once laid out, and whenever the panel changes size, puts it right.
    const resized = new ResizeObserver(() => {
      renderer.resize(true);
      renderer.refresh();
    });
    resized.observe(element);
    if (import.meta.env.DEV) {
      // End-to-end tests find a paper's place on the screen through this.
      (window as unknown as { __tezGraph?: unknown }).__tezGraph = renderer;
    }

    let layout: FA2Layout | null = null;
    let timer: number | undefined;
    if (graph.order > 1) {
      layout = new FA2Layout(graph, {
        settings: {
          ...forceAtlas2.inferSettings(graph),
          // Room between clusters, so their labels can be read.
          scalingRatio: 12,
          barnesHutOptimize: graph.order > 300,
        },
      });
      layout.start();
      timer = window.setTimeout(() => {
        layout?.stop();
        element.dataset.settled = "true";
      }, layoutMillis(graph.order));
    } else {
      element.dataset.settled = "true";
    }
    return () => {
      element.removeEventListener("pointerdown", onDown);
      element.removeEventListener("pointerup", onUp);
      resized.disconnect();
      window.clearTimeout(timer);
      layout?.kill();
      renderer.kill();
      sigma.current = null;
      delete element.dataset.settled;
    };
    // The label colour is read when drawing starts; a theme change rebuilds the graph anyway.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [built]);

  // The selected paper takes the selection colour; it and its neighbours keep their labels.
  useEffect(() => {
    const { graph } = built;
    const chosen = selectedId !== null && graph.hasNode(selectedId) ? selectedId : null;
    // Its neighbours are named too, unless there are so many their names would pile up.
    const neighbours = chosen ? graph.neighbors(chosen) : [];
    const near = new Set(neighbours.length <= NAMED_NEIGHBOURS ? neighbours : []);
    graph.forEachNode((node, attributes) => {
      graph.mergeNodeAttributes(node, {
        color: node === chosen ? palette.selected : attributes.baseColor,
        forceLabel: node === chosen || near.has(node) || attributes.central,
        zIndex: node === chosen ? 2 : near.has(node) ? 1 : 0,
      });
    });
  }, [built, selectedId, palette.selected]);

  return (
    <div
      ref={container}
      role="img"
      aria-label={label}
      data-testid="citation-graph"
      className="absolute inset-0"
    />
  );
});
