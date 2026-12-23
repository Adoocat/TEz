// WebGL needs colour values, not CSS variables: read the design tokens, and read them again
// when the theme changes.
import { useEffect, useMemo, useState } from "react";

import type { Palette } from "./buildGraph";

const CLUSTER_TOKENS = ["blue", "green", "purple", "pink", "yellow"].map(
  (name) => `--color-highlight-${name}`,
);

function token(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

function useTheme(): string | undefined {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  useEffect(() => {
    const observer = new MutationObserver(() => {
      setTheme(document.documentElement.dataset.theme);
    });
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    return () => {
      observer.disconnect();
    };
  }, []);
  return theme;
}

export function useGraphPalette(): Palette {
  const theme = useTheme();
  return useMemo(
    () => ({
      clusters: CLUSTER_TOKENS.map((name) => token(name, "#60a5fa")),
      muted: token("--color-text-muted", "#78716c"),
      edge: token("--color-border-strong", "#c4c6cf"),
      selected: token("--color-accent-default", "#1e3a5f"),
      label: token("--color-text-primary", "#1c1917"),
    }),
    // The theme is why the tokens are read again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [theme],
  );
}
