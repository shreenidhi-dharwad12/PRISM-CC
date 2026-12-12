import { useEffect, useRef, useState, type ReactNode } from "react";
import * as echarts from "echarts";
import { ApiError } from "../api/client";

export const fmt = {
  x: (v: number | null | undefined, d = 2) => (v == null || Number.isNaN(v) ? "—" : `${v.toFixed(d)}x`),
  n: (v: number | null | undefined, d = 3) => (v == null || Number.isNaN(v) ? "—" : v.toFixed(d)),
  pct: (v: number | null | undefined, d = 1) => (v == null || Number.isNaN(v) ? "—" : `${(v * 100).toFixed(d)}%`),
  ms: (v: number | null | undefined) => (v == null ? "—" : `${v < 10 ? v.toFixed(2) : v.toFixed(1)} ms`),
  time: (s: string | null | undefined) => (s ? new Date(s).toLocaleTimeString() : "—"),
  date: (s: string | null | undefined) => (s ? new Date(s).toLocaleString() : "—"),
};

export function Card({ title, right, children, className = "" }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={`card ${className}`}>
      {(title || right) && (
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="font-bold">{title}</div>
          <div className="text-muted text-[12px]">{right}</div>
        </div>
      )}
      {children}
    </div>
  );
}

export function Kpi({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="card">
      <div className="text-muted text-[12px]">{label}</div>
      <div className="my-1 text-[24px] font-bold">{value}</div>
      <div className="text-muted text-[11.5px]">{sub}</div>
    </div>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div className="animate-pulse space-y-2" aria-label="loading">
      {Array.from({ length: rows }).map((_, i) => <div key={i} className="h-4 rounded bg-gray-100" />)}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="py-6 text-center text-muted">{children}</div>;
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const e = error as ApiError;
  return (
    <div className="rounded border border-[#ffcecb] bg-[#ffebe9] p-3 text-bad" role="alert">
      <div>{e?.message ?? String(error)}</div>
      {e?.requestId && <div className="text-[11px] opacity-80">request id {e.requestId}</div>}
      {onRetry && <button className="btn mt-2" onClick={onRetry}>Retry</button>}
    </div>
  );
}

export function Query<T>({ q, empty, children }: { q: { isLoading: boolean; error: unknown; data?: T; refetch: () => void }; empty?: (d: T) => boolean; children: (d: T) => ReactNode }) {
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} onRetry={q.refetch} />;
  if (q.data === undefined) return null;
  if (empty && empty(q.data)) return <Empty>Nothing here yet.</Empty>;
  return <>{children(q.data)}</>;
}

export function StatusTag({ s }: { s: string }) {
  const cls = ["done", "ready", "ok", "Running", "scored", "active"].includes(s) ? "tag-ok"
    : ["running", "queued", "building", "training"].includes(s) ? "tag-info"
    : ["paused", "fallback", "Pending", "draft"].includes(s) ? "tag-warn"
    : ["failed", "cancelled"].includes(s) ? "tag-bad" : "";
  return <span className={`tag ${cls}`}>{s}</span>;
}

export function Chart({ option, height = 220 }: { option: echarts.EChartsOption; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  useEffect(() => {
    if (!ref.current) return;
    chart.current = echarts.init(ref.current, undefined, { renderer: "svg" });
    const ro = new ResizeObserver(() => chart.current?.resize());
    ro.observe(ref.current);
    return () => { ro.disconnect(); chart.current?.dispose(); };
  }, []);
  useEffect(() => { chart.current?.setOption(option, true); }, [option]);
  return <div ref={ref} style={{ height }} />;
}

export function Bar({ value, max = 1, width = 120 }: { value: number | null; max?: number; width?: number }) {
  const w = value == null ? 0 : Math.max(0, Math.min(1, value / max)) * 100;
  return <div className="h-2 overflow-hidden rounded bg-[#eef1f4]" style={{ width }}><div className="h-full bg-accent" style={{ width: `${w}%` }} /></div>;
}

export function useToast() {
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  useEffect(() => { if (msg) { const t = setTimeout(() => setMsg(null), 4000); return () => clearTimeout(t); } }, [msg]);
  const node = msg ? (
    <div className={`fixed bottom-4 right-4 z-50 rounded border px-4 py-2 shadow ${msg.bad ? "border-[#ffcecb] bg-[#ffebe9] text-bad" : "border-line bg-white"}`} role="status">{msg.text}</div>
  ) : null;
  return { node, ok: (text: string) => setMsg({ text }), err: (e: unknown) => setMsg({ text: (e as Error)?.message ?? String(e), bad: true }) };
}

export const AXIS = { axisLine: { lineStyle: { color: "#c9ccd1" } }, axisLabel: { color: "#57606a", fontSize: 11 }, splitLine: { lineStyle: { color: "#eef1f4" } } };
export const PALETTE = ["#4a7bd0", "#9aa1a8", "#1a7f37", "#9a6700", "#8250df", "#cf222e"];
