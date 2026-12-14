import { useSyncExternalStore } from "react";

// Light / dark theme stored per browser. Charts read the same CSS variables as the page.
const KEY = "prism.theme";
const listeners = new Set<() => void>();

function initial(): "light" | "dark" {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch { /* storage unavailable */ }
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

let theme = initial();
function apply() {
  if (typeof document !== "undefined") document.documentElement.classList.toggle("dark", theme === "dark");
}
apply();

export function setTheme(t: "light" | "dark") {
  theme = t;
  try { localStorage.setItem(KEY, t); } catch { /* ignore */ }
  apply();
  listeners.forEach((f) => f());
}

export function useTheme() {
  return useSyncExternalStore((f) => { listeners.add(f); return () => listeners.delete(f); }, () => theme);
}

/** Resolved colours for charts (ECharts cannot read CSS variables itself). */
export function palette() {
  const css = typeof document !== "undefined" ? getComputedStyle(document.documentElement) : null;
  const v = (n: string, d: string) => (css?.getPropertyValue(n).trim() || d);
  return {
    ink: v("--ink", "#161a23"), muted: v("--muted", "#5d6577"), faint: v("--faint", "#8b93a5"),
    line: v("--line", "#e4e7ee"), line2: v("--line-2", "#eef0f5"), panel: v("--panel", "#fff"), panel2: v("--panel-2", "#f8f9fc"),
    accent: v("--accent", "#5b5bd6"), accent2: v("--accent-2", "#7c6cf2"), good: v("--good", "#14915f"),
    warn: v("--warn", "#b26b00"), bad: v("--bad", "#d23f3f"), info: v("--info", "#2f78d6"),
    series: ["#5b5bd6", "#14b8a6", "#f59e0b", "#ec4899", "#3b82f6", "#84cc16", "#a855f7", "#ef4444"],
    families: { A: "#f59e0b", B: "#14b8a6", C: "#8b5cf6", D: "#3b82f6" } as Record<string, string>,
  };
}

export const FAMILY_COLOR: Record<string, string> = { A: "#f59e0b", B: "#14b8a6", C: "#8b5cf6", D: "#3b82f6" };
export const FAMILY_NAME: Record<string, string> = {
  A: "Sensitivity-pressure", B: "LightGBM + conformal", C: "Deep Sets + GNN", D: "Gaussian process",
};
