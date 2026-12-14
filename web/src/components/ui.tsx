import { useEffect, useRef, useState, type ReactNode } from "react";
import * as echarts from "echarts";
import { AlertTriangle, CheckCircle2, Inbox, X } from "lucide-react";
import { ApiError } from "../api/client";
import { palette, useTheme } from "../hooks/useTheme";

export const fmt = {
  x: (v: number | null | undefined, d = 2) => (v == null || Number.isNaN(v) ? "—" : `${v.toFixed(d)}×`),
  n: (v: number | null | undefined, d = 3) => (v == null || Number.isNaN(v) ? "—" : v.toFixed(d)),
  pct: (v: number | null | undefined, d = 1) => (v == null || Number.isNaN(v) ? "—" : `${(v * 100).toFixed(d)}%`),
  ms: (v: number | null | undefined) => (v == null ? "—" : `${v < 10 ? v.toFixed(2) : v.toFixed(1)} ms`),
  time: (s: string | null | undefined) => (s ? new Date(s).toLocaleTimeString() : "—"),
  date: (s: string | null | undefined) => (s ? new Date(s).toLocaleString() : "—"),
  ago: (s: string | null | undefined) => {
    if (!s) return "—";
    const d = (Date.now() - new Date(s).getTime()) / 1000;
    if (d < 60) return `${Math.max(1, Math.round(d))}s ago`;
    if (d < 3600) return `${Math.round(d / 60)}m ago`;
    if (d < 86400) return `${Math.round(d / 3600)}h ago`;
    return `${Math.round(d / 86400)}d ago`;
  },
};

/** Colour of a slowdown value: green near 1×, amber around 1.3×, red at 2× and above. */
export function slowColor(v: number | null | undefined): string {
  if (v == null) return "var(--faint)";
  if (v < 1.1) return "var(--good)";
  if (v < 1.35) return "#ca8a04";
  if (v < 1.8) return "var(--warn)";
  return "var(--bad)";
}

export function PageHeader({ title, subtitle, actions, icon }: { title: string; subtitle?: ReactNode; actions?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3 animate-in">
      <div className="flex items-center gap-3">
        {icon && <div className="grid h-10 w-10 place-items-center rounded-xl bg-accent-soft text-accent">{icon}</div>}
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight">{title}</h1>
          {subtitle && <p className="mt-0.5 max-w-3xl text-muted">{subtitle}</p>}
        </div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Card({ title, subtitle, right, icon, children, className = "", pad = true }: { title?: ReactNode; subtitle?: ReactNode; right?: ReactNode; icon?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={`card animate-in ${pad ? "" : "!p-0"} ${className}`}>
      {(title || right) && (
        <header className={`mb-4 flex items-start justify-between gap-3 ${pad ? "" : "px-5 pt-5"}`}>
          <div className="flex items-center gap-2.5">
            {icon && <span className="text-accent">{icon}</span>}
            <div>
              <h2 className="text-[14.5px] font-semibold">{title}</h2>
              {subtitle && <p className="mt-0.5 text-[12.5px] text-muted">{subtitle}</p>}
            </div>
          </div>
          {right && <div className="flex shrink-0 items-center gap-2 text-[12px] text-muted">{right}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

export function Sparkline({ data, color = "var(--accent)", height = 34, width = 120 }: { data: number[]; color?: string; height?: number; width?: number }) {
  if (!data.length) return null;
  const max = Math.max(...data, 1);
  const step = width / Math.max(data.length - 1, 1);
  const pts = data.map((v, i) => [i * step, height - 2 - (v / max) * (height - 6)]);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join("");
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden>
      <path d={`${d}L${width} ${height}L0 ${height}Z`} fill={color} opacity={0.12} />
      <path d={d} fill="none" stroke={color} strokeWidth={1.6} strokeLinejoin="round" />
    </svg>
  );
}

export function Kpi({ label, value, sub, icon, tone = "accent", spark }: { label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode; tone?: "accent" | "good" | "warn" | "bad" | "info"; spark?: number[] }) {
  const toneCls = { accent: "bg-accent-soft text-accent", good: "bg-good-soft text-good", warn: "bg-warn-soft text-warn", bad: "bg-bad-soft text-bad", info: "bg-info-soft text-info" }[tone];
  return (
    <div className="card animate-in flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <span className="text-[12.5px] font-medium text-muted">{label}</span>
        {icon && <span className={`grid h-8 w-8 place-items-center rounded-lg ${toneCls}`}>{icon}</span>}
      </div>
      <div className="flex items-end justify-between gap-2">
        <div className="text-[26px] font-semibold leading-none tracking-tight">{value}</div>
        {spark && <Sparkline data={spark} color={`var(--${tone})`} />}
      </div>
      {sub && <div className="text-[12px] text-faint">{sub}</div>}
    </div>
  );
}

/** Ring gauge for a 0..1 value (pressure, utilisation). */
export function Ring({ value, label, size = 64, color }: { value: number | null | undefined; label: string; size?: number; color?: string }) {
  const v = Math.max(0, Math.min(1, value ?? 0));
  const r = size / 2 - 6, c = 2 * Math.PI * r;
  const col = color ?? (v < 0.15 ? "var(--good)" : v < 0.4 ? "#ca8a04" : v < 0.65 ? "var(--warn)" : "var(--bad)");
  return (
    <div className="flex flex-col items-center gap-1" title={`${label}: ${(v * 100).toFixed(1)}%`}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--line)" strokeWidth={6} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={col} strokeWidth={6} strokeLinecap="round"
          strokeDasharray={`${c * v} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} style={{ transition: "stroke-dasharray .6s ease" }} />
        <text x="50%" y="53%" textAnchor="middle" dominantBaseline="middle" fontSize={size / 4.6} fontWeight={600} fill="var(--ink)">{Math.round(v * 100)}%</text>
      </svg>
      <span className="text-[11px] text-muted">{label}</span>
    </div>
  );
}

export function Meter({ value, max = 1, width = 140, color = "var(--accent)" }: { value: number | null; max?: number; width?: number | string; color?: string }) {
  const w = value == null ? 0 : Math.max(0, Math.min(1, value / max)) * 100;
  return <div className="h-1.5 overflow-hidden rounded-full bg-line-2" style={{ width }}><div className="h-full rounded-full transition-all duration-500" style={{ width: `${w}%`, background: color }} /></div>;
}

export function Loading({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-2.5" aria-label="loading">
      {Array.from({ length: rows }).map((_, i) => <div key={i} className="h-4 animate-pulse rounded-md bg-line-2" style={{ width: `${92 - i * 9}%` }} />)}
    </div>
  );
}

export function Empty({ title, children, action, icon }: { title?: string; children?: ReactNode; action?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-10 text-center">
      <div className="grid h-11 w-11 place-items-center rounded-full bg-panel-2 text-faint">{icon ?? <Inbox size={20} />}</div>
      {title && <div className="font-medium">{title}</div>}
      {children && <div className="max-w-sm text-[12.5px] text-muted">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const e = error as ApiError;
  return (
    <div className="flex items-start gap-3 rounded-xl border border-bad/30 bg-bad-soft p-3 text-bad" role="alert">
      <AlertTriangle size={18} className="mt-0.5 shrink-0" />
      <div className="flex-1">
        <div className="font-medium">{e?.message ?? String(error)}</div>
        {e?.requestId && <div className="text-[11px] opacity-80">request id {e.requestId}</div>}
      </div>
      {onRetry && <button className="btn btn-sm" onClick={onRetry}>Retry</button>}
    </div>
  );
}

export function Query<T>({ q, empty, emptyView, children }: { q: { isLoading: boolean; error: unknown; data?: T; refetch: () => void }; empty?: (d: T) => boolean; emptyView?: ReactNode; children: (d: T) => ReactNode }) {
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} onRetry={q.refetch} />;
  if (q.data === undefined) return null;
  if (empty && empty(q.data)) return <>{emptyView ?? <Empty title="Nothing here yet" />}</>;
  return <>{children(q.data)}</>;
}

export function StatusTag({ s }: { s: string }) {
  const map: Record<string, string> = {
    done: "tag-ok", ready: "tag-ok", ok: "tag-ok", Running: "tag-ok", scored: "tag-ok", active: "tag-accent",
    running: "tag-info", queued: "tag-info", building: "tag-info", training: "tag-info",
    paused: "tag-warn", fallback: "tag-warn", Pending: "tag-warn", draft: "tag-warn",
    failed: "tag-bad", cancelled: "tag-bad",
  };
  const live = ["running", "training", "building"].includes(s);
  return <span className={`tag ${map[s] ?? ""}`}>{live && <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />}{s}</span>;
}

export function Segmented<T extends string>({ value, onChange, options }: { value: T; onChange: (v: T) => void; options: [T, string][] }) {
  return (
    <div className="inline-flex rounded-lg border border-line bg-panel-2 p-0.5">
      {options.map(([v, l]) => (
        <button key={v} onClick={() => onChange(v)} className={`rounded-md px-2.5 py-1 text-[12px] font-medium transition ${value === v ? "bg-panel text-ink shadow-sm" : "text-muted hover:text-ink"}`}>{l}</button>
      ))}
    </div>
  );
}

type Opt = echarts.EChartsOption | ((p: ReturnType<typeof palette>) => any);
export function Chart({ option, height = 240, onClick }: { option: Opt; height?: number; onClick?: (p: any) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  const theme = useTheme();
  useEffect(() => {
    if (!ref.current) return;
    chart.current = echarts.init(ref.current, undefined, { renderer: "svg" });
    const ro = new ResizeObserver(() => chart.current?.resize());
    ro.observe(ref.current);
    return () => { ro.disconnect(); chart.current?.dispose(); };
  }, []);
  useEffect(() => {
    const p = palette();
    const o = typeof option === "function" ? option(p) : option;
    chart.current?.setOption({ textStyle: { fontFamily: "Inter Variable, Inter, system-ui, sans-serif", color: p.muted }, animationDuration: 500, ...o }, true);
  }, [option, theme]);
  useEffect(() => {
    if (!onClick || !chart.current) return;
    chart.current.on("click", onClick);
    return () => { chart.current?.off("click", onClick); };
  }, [onClick]);
  return <div ref={ref} style={{ height }} />;
}

export const axis = (p: ReturnType<typeof palette>) => ({
  axisLine: { lineStyle: { color: p.line } }, axisTick: { show: false },
  axisLabel: { color: p.muted, fontSize: 11 }, splitLine: { lineStyle: { color: p.line2 } },
  nameTextStyle: { color: p.faint, fontSize: 11 },
});
export const tooltip = (p: ReturnType<typeof palette>) => ({
  backgroundColor: p.panel, borderColor: p.line, textStyle: { color: p.ink, fontSize: 12 }, extraCssText: "border-radius:10px;box-shadow:0 8px 24px rgba(0,0,0,.12)",
});

export function Drawer({ open, onClose, title, children, width = 640 }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; width?: number }) {
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex justify-end" role="dialog" aria-modal="true">
      <div className="absolute inset-0 bg-black/30 backdrop-blur-[2px]" onClick={onClose} />
      <div className="relative h-full overflow-y-auto border-l border-line bg-panel p-6 shadow-2xl animate-in" style={{ width: `min(${width}px, 100vw)` }}>
        <div className="mb-5 flex items-center justify-between gap-3">
          <div className="text-[17px] font-semibold">{title}</div>
          <button className="btn btn-ghost btn-sm" onClick={onClose} aria-label="close"><X size={16} /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function useConfirm() {
  const [state, setState] = useState<{ text: string; resolve: (b: boolean) => void } | null>(null);
  const ask = (text: string) => new Promise<boolean>((resolve) => setState({ text, resolve }));
  const close = (b: boolean) => { state?.resolve(b); setState(null); };
  const node = state ? (
    <div className="fixed inset-0 z-50 grid place-items-center p-4" role="dialog" aria-modal="true">
      <div className="absolute inset-0 bg-black/30 backdrop-blur-[2px]" onClick={() => close(false)} />
      <div className="card relative w-full max-w-sm animate-in">
        <div className="mb-4 text-[14px]">{state.text}</div>
        <div className="flex justify-end gap-2">
          <button className="btn" onClick={() => close(false)}>Cancel</button>
          <button className="btn btn-primary" onClick={() => close(true)} autoFocus>Confirm</button>
        </div>
      </div>
    </div>
  ) : null;
  return { ask, node };
}

export function useToast() {
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  useEffect(() => { if (msg) { const t = setTimeout(() => setMsg(null), 4200); return () => clearTimeout(t); } }, [msg]);
  const node = msg ? (
    <div className={`fixed bottom-5 right-5 z-50 flex max-w-md items-start gap-2.5 rounded-xl border px-4 py-3 animate-in ${msg.bad ? "border-bad/30 bg-bad-soft text-bad" : "border-line bg-panel text-ink"}`} style={{ boxShadow: "var(--shadow-lg)" }} role="status">
      {msg.bad ? <AlertTriangle size={17} className="mt-0.5 shrink-0" /> : <CheckCircle2 size={17} className="mt-0.5 shrink-0 text-good" />}
      <span>{msg.text}</span>
    </div>
  ) : null;
  return { node, ok: (text: string) => setMsg({ text }), err: (e: unknown) => setMsg({ text: (e as Error)?.message ?? String(e), bad: true }) };
}

export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <defs>
        <linearGradient id="prism-g" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#8b5cf6" /><stop offset=".5" stopColor="#5b5bd6" /><stop offset="1" stopColor="#42a5f5" />
        </linearGradient>
      </defs>
      <path d="M16 3 L29 27 H3 Z" fill="url(#prism-g)" />
      <path d="M16 3 L20 27 H3 Z" fill="#fff" opacity=".18" />
      <path d="M22 15 L31 12 M22.6 17 L31 17 M23 19 L31 22" stroke="#ffc371" strokeWidth="1.4" strokeLinecap="round" opacity=".9" />
    </svg>
  );
}

/** Linear mix of two #rrggbb colours, t in 0..1. */
export function mix(a: string, b: string, t: number): string {
  const h = (s: string) => { const x = s.replace("#", ""); const f = x.length === 3 ? x.split("").map((c) => c + c).join("") : x; return [0, 2, 4].map((i) => parseInt(f.slice(i, i + 2), 16)); };
  try {
    const [p, q] = [h(a), h(b)];
    const k = Math.max(0, Math.min(1, t));
    return "#" + p.map((v, i) => Math.round(v + (q[i] - v) * k).toString(16).padStart(2, "0")).join("");
  } catch { return a; }
}
