import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskRound, GitCompareArrows, Play, TrendingDown } from "lucide-react";
import { api, can } from "../api/client";
import { Card, Chart, Empty, PageHeader, Query, StatusTag, axis, fmt, tooltip, useToast } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

function cdf(xs: number[]): [number, number][] {
  const s = [...xs].sort((a, b) => a - b);
  return s.map((v, i) => [+v.toFixed(4), +((i + 1) / s.length).toFixed(4)]);
}

function Detail({ id }: { id: string }) {
  const q = useQuery({ queryKey: ["abtests", id], queryFn: () => api.get<any>(`/abtests/${id}`), refetchInterval: (qq) => (qq.state.data?.status === "done" || qq.state.data?.status === "failed" ? false : 3000) });
  return (
    <Query q={q}>{(a) => a.status !== "done" ? <div className="flex items-center gap-2 text-muted"><StatusTag s={a.status} />{a.results?.error ?? "running both schedulers on the same arrivals…"}</div> : (() => {
      const r = a.results, s = r.summary;
      const pairs: [string, number, number][] = [...r.pairs].sort((x: any, y: any) => y[1] - x[1]);
      return (
        <div className="space-y-5">
          <div className="grid grid-cols-4 gap-3 max-md:grid-cols-2">
            <div className="card-flat"><div className="text-[12px] text-muted">Mean slowdown</div><div className="text-[18px] font-semibold">{fmt.x(s.default.mean)} → <span className="text-accent">{fmt.x(s.nn.mean)}</span></div><div className="text-[12px] font-medium text-good">−{s.mean_improvement_pct.toFixed(1)}%</div></div>
            <div className="card-flat"><div className="text-[12px] text-muted">p95 slowdown</div><div className="text-[18px] font-semibold">{fmt.x(s.default.p95)} → <span className="text-accent">{fmt.x(s.nn.p95)}</span></div><div className="text-[12px] font-medium text-good">−{s.p95_improvement_pct.toFixed(1)}%</div></div>
            <div className="card-flat"><div className="text-[12px] text-muted">SLO violations (&gt; {r.config.slo_slowdown}×)</div><div className="text-[18px] font-semibold">{fmt.pct(s.default.slo_violation_rate)} → <span className="text-accent">{fmt.pct(s.nn.slo_violation_rate)}</span></div></div>
            <div className="card-flat"><div className="text-[12px] text-muted">Pods better / same / worse</div><div className="text-[18px] font-semibold"><span className="text-good">{s.better}</span> / {s.same} / <span className="text-bad">{s.worse}</span></div><div className="text-[12px] text-muted">Wilcoxon p {s.wilcoxon_p == null ? "—" : s.wilcoxon_p.toExponential(2)}</div></div>
          </div>
          <div className="grid grid-cols-2 gap-4 max-xl:grid-cols-1">
            <div>
              <div className="label">Every latency-sensitive pod: default scheduler (grey) vs PRISM (colour)</div>
              <Chart height={Math.max(300, Math.min(pairs.length, 60) * 9 + 60)} option={(p) => {
                const shown = pairs.slice(0, 60);
                return {
                  tooltip: { ...tooltip(p), trigger: "axis", axisPointer: { type: "shadow" } },
                  grid: { left: 12, right: 20, top: 24, bottom: 30, containLabel: false },
                  legend: { top: 0, right: 0, data: ["default", "PRISM"], itemWidth: 10, itemHeight: 10, textStyle: { color: p.muted, fontSize: 11 } },
                  xAxis: { type: "value", min: 0.9, ...axis(p), axisLabel: { color: p.muted, formatter: (v: number) => `${v.toFixed(1)}×` } },
                  yAxis: { type: "category", data: shown.map((x) => x[0]), axisLabel: { show: false }, axisTick: { show: false }, axisLine: { show: false } },
                  series: [
                    { type: "custom", name: "change", renderItem: (_: any, api2: any) => {
                      const y = api2.value(0), a1 = api2.coord([api2.value(1), y]), b1 = api2.coord([api2.value(2), y]);
                      return { type: "line", shape: { x1: a1[0], y1: a1[1], x2: b1[0], y2: b1[1] }, style: { stroke: api2.value(2) <= api2.value(1) ? p.good : p.bad, lineWidth: 2, opacity: 0.55 } };
                    }, data: shown.map((x, i) => [i, x[1], x[2]]), encode: { x: [1, 2], y: 0 }, tooltip: { show: false }, silent: true },
                    { name: "default", type: "scatter", symbolSize: 6, data: shown.map((x) => [x[1], x[0]]), itemStyle: { color: p.faint } },
                    { name: "PRISM", type: "scatter", symbolSize: 7, data: shown.map((x) => [x[2], x[0]]), itemStyle: { color: p.accent } },
                  ],
                };
              }} />
              {pairs.length > 60 && <div className="text-[11.5px] text-faint">showing the 60 pods with the worst default slowdown of {pairs.length}</div>}
            </div>
            <div>
              <div className="label">Cumulative distribution of slowdown · further left = better</div>
              <Chart height={300} option={(p) => ({
                tooltip: { ...tooltip(p), trigger: "axis" },
                legend: { top: 0, right: 0, itemWidth: 14, itemHeight: 3, textStyle: { color: p.muted, fontSize: 11 } },
                grid: { left: 45, right: 16, top: 30, bottom: 40 },
                xAxis: { type: "value", min: 0.9, name: "P99 slowdown", nameLocation: "middle", nameGap: 26, ...axis(p) },
                yAxis: { type: "value", min: 0, max: 1, ...axis(p), axisLabel: { color: p.muted, formatter: (v: number) => `${v * 100}%` } },
                series: [
                  { name: "default scheduler", type: "line", step: "end", showSymbol: false, data: cdf(r.pairs.map((x: any) => x[1])), lineStyle: { color: p.faint, width: 2 }, itemStyle: { color: p.faint } },
                  { name: "PRISM", type: "line", step: "end", showSymbol: false, data: cdf(r.pairs.map((x: any) => x[2])), lineStyle: { color: p.accent, width: 2.5 }, itemStyle: { color: p.accent } },
                  { type: "line", markLine: { silent: true, symbol: "none", lineStyle: { color: p.bad, type: "dashed" }, label: { color: p.bad, formatter: "SLO" }, data: [{ xAxis: r.config.slo_slowdown }] }, data: [] },
                ],
              })} />
            </div>
          </div>
          <div className="text-[12px] text-muted">{s.nn.n} pods compared · pending pods default {s.pending.default}, PRISM {s.pending.nn} · extender fallbacks {s.extender_fallbacks} · {r.config.sequences} arrival sequences, seed {r.config.seed}</div>
        </div>
      );
    })()}</Query>
  );
}

export default function Evaluation() {
  const user = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["abtests"], queryFn: () => api.get<any[]>("/abtests"), refetchInterval: 10000 });
  const [open, setOpen] = useState<string | null>(null);
  const [form, setForm] = useState({ name: "ab-1", sequences: 20, targets_per_sequence: 3, neighbours_per_sequence: 3, seed: 42 });
  useEffect(() => { if (!open && list.data?.length) setOpen(list.data.find((a) => a.status === "done")?.id ?? list.data[0].id); }, [list.data, open]);
  const create = useMutation({
    mutationFn: () => api.post<{ id: string }>("/abtests", form),
    onSuccess: (r) => { toast.ok("A/B test queued"); setOpen(r.id); qc.invalidateQueries({ queryKey: ["abtests"] }); }, onError: toast.err,
  });
  const cur = list.data?.find((a) => a.id === open);

  return (
    <div className="space-y-5">
      {toast.node}
      <PageHeader title="Online A/B evaluation" icon={<GitCompareArrows size={20} />}
        subtitle="The same pod arrival sequence is placed twice, by the default scheduler and by PRISM with the active model, and the measured P99 slowdown of every latency-sensitive pod is compared. Here it runs on the simulated cluster and clears it first." />
      {can.write(user) && (
        <Card title="New test" icon={<FlaskRound size={17} />}>
          <form className="grid grid-cols-6 gap-3 max-lg:grid-cols-3 max-sm:grid-cols-1" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
            <div><label className="label">Name</label><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></div>
            {(["sequences", "targets_per_sequence", "neighbours_per_sequence", "seed"] as const).map((k) => (
              <div key={k}><label className="label capitalize">{k.split("_").join(" ")}</label><input className="input" type="number" value={form[k]} onChange={(e) => setForm({ ...form, [k]: Number(e.target.value) })} /></div>))}
            <div className="flex items-end"><button className="btn btn-primary w-full" disabled={create.isPending}><Play size={14} />Run</button></div>
          </form>
        </Card>
      )}
      <Query q={list} empty={(l) => l.length === 0} emptyView={<Card><Empty title="No A/B tests yet" icon={<GitCompareArrows size={20} />}>Activate a model, then run a test.</Empty></Card>}>{(rows) => (
        <div className="flex gap-3 overflow-x-auto pb-1">
          {rows.map((a) => (
            <button key={a.id} onClick={() => setOpen(a.id)} className={`card min-w-[220px] text-left transition ${open === a.id ? "!border-accent ring-4 ring-accent/15" : "hover:border-accent/40"}`}>
              <div className="flex items-center justify-between gap-2"><span className="font-semibold">{a.name}</span><StatusTag s={a.status} /></div>
              <div className="mt-2 flex items-center gap-1.5 text-[13px]">{a.summary ? <><TrendingDown size={15} className="text-good" /><b className="text-good">{a.summary.mean_improvement_pct.toFixed(1)}%</b><span className="text-muted">mean · {a.summary.p95_improvement_pct.toFixed(1)}% p95</span></> : <span className="text-muted">{a.error ?? "—"}</span>}</div>
              <div className="mt-1 text-[11.5px] text-faint">{fmt.ago(a.created_at)}</div>
            </button>))}
        </div>
      )}</Query>
      {open && <Card title={cur ? `Result · ${cur.name}` : "Result"} icon={<TrendingDown size={17} />}><Detail id={open} /></Card>}
    </div>
  );
}
