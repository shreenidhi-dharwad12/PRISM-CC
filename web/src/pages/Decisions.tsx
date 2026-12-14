import { useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { CheckCircle2, Crosshair, Radar, Timer, XCircle } from "lucide-react";
import { api } from "../api/client";
import type { Decision, Page } from "../api/types";
import { Card, Chart, Drawer, Empty, ErrorBox, Loading, PageHeader, StatusTag, axis, fmt, slowColor, tooltip } from "../components/ui";

function DecisionDetail({ d }: { d: Decision }) {
  const cands = d.candidates;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2">
        <StatusTag s={d.fallback ? "fallback" : "scored"} /><span className="tag">{d.workload}</span><span className="tag">{fmt.ms(d.latency_ms)}</span>
        <span className="tag">{fmt.date(d.at)}</span>{d.chosen_node && <span className="tag tag-accent">→ {d.chosen_node}</span>}
      </div>
      {d.reason && <div className="rounded-lg bg-warn-soft p-3 text-warn">{d.reason}</div>}
      {cands.length > 0 && (
        <div>
          <div className="label">Predicted slowdown per candidate node · bar = mean, whisker = 90% upper bound</div>
          <Chart height={Math.max(150, cands.length * 46 + 40)} option={(p) => ({
            tooltip: { ...tooltip(p), trigger: "axis", axisPointer: { type: "shadow" } },
            grid: { left: 70, right: 80, top: 10, bottom: 26 },
            xAxis: { type: "value", min: 0.9, ...axis(p), axisLabel: { color: p.muted, formatter: (v: number) => `${v.toFixed(1)}×` } },
            yAxis: { type: "category", inverse: true, data: cands.map((c) => c.node), ...axis(p), axisLabel: { color: p.ink, fontWeight: 500, formatter: (n: string) => (n === d.chosen_node ? `✓ ${n}` : n) }, splitLine: { show: false } },
            series: [
              { name: "mean", type: "bar", barWidth: 16, data: cands.map((c) => ({ value: c.mean ?? 1, itemStyle: { color: c.node === d.chosen_node ? p.accent : p.faint, borderRadius: [0, 5, 5, 0] } })),
                label: { show: true, position: "right", distance: 38, color: p.ink, formatter: (q: any) => `score ${cands[q.dataIndex].score}` } },
              { name: "upper 90%", type: "scatter", symbol: "rect", symbolSize: [3, 20], data: cands.map((c) => c.upper ?? null), itemStyle: { color: p.bad } },
            ],
          })} />
        </div>
      )}
      <table className="tbl"><thead><tr><th>Node</th><th>Own mean</th><th>Own upper</th><th>Harm</th><th>Score</th><th>Pods</th></tr></thead>
        <tbody>{cands.map((c) => <tr key={c.node} className={c.node === d.chosen_node ? "font-semibold" : ""}><td>{c.node}</td><td>{fmt.x(c.mean)}</td><td>{fmt.x(c.upper)}</td><td>{c.harm != null ? `+${c.harm.toFixed(3)}` : "—"}</td><td>{c.score}</td><td>{c.neighbours ?? "—"}</td></tr>)}</tbody></table>
      {d.outcome ? (
        <div className="card-flat flex items-center gap-4">
          {d.outcome.predicted_upper != null && d.outcome.observed_slowdown <= d.outcome.predicted_upper ? <CheckCircle2 className="text-good" size={26} /> : <XCircle className="text-bad" size={26} />}
          <div>
            <div className="font-medium">Measured after placement: {fmt.x(d.outcome.observed_slowdown)} (P99 {fmt.ms(d.outcome.observed_p99_ms)})</div>
            <div className="text-[12px] text-muted">predicted {fmt.x(d.outcome.predicted_slowdown)}, upper bound {fmt.x(d.outcome.predicted_upper)} ·{" "}
              {d.outcome.predicted_upper != null && d.outcome.observed_slowdown <= d.outcome.predicted_upper ? "within the 90% bound" : "above the bound"}</div>
          </div>
        </div>
      ) : <div className="text-[12px] text-muted">No outcome measured yet (neighbour pods and fallbacks are not measured).</div>}
      <div className="text-[11.5px] text-faint">model {d.model_id ?? "—"}</div>
    </div>
  );
}

export default function Decisions() {
  const q = useInfiniteQuery({
    queryKey: ["decisions", "all"], initialPageParam: "",
    queryFn: ({ pageParam }) => api.get<Page<Decision>>(`/decisions?limit=50${pageParam ? `&cursor=${pageParam}` : ""}`),
    getNextPageParam: (p) => p.next_cursor ?? undefined,
  });
  const [open, setOpen] = useState<Decision | null>(null);
  const rows = q.data?.pages.flatMap((p) => p.items) ?? [];
  const measured = rows.filter((d) => d.outcome && d.outcome.predicted_slowdown != null);
  const within = measured.filter((d) => d.outcome!.predicted_upper != null && d.outcome!.observed_slowdown <= d.outcome!.predicted_upper!).length;
  const lat = rows.map((d) => d.latency_ms).sort((a, b) => a - b);

  return (
    <div className="space-y-5">
      <PageHeader title="Scheduling decisions" icon={<Radar size={20} />} subtitle="Every pod the extender scored, what it predicted for each node, and what was measured after placement." />
      <div className="grid grid-cols-2 gap-4 max-xl:grid-cols-1">
        <Card title="Predicted vs measured" subtitle={measured.length ? `${within} of ${measured.length} placements inside the 90% bound (${fmt.pct(within / measured.length, 0)})` : "Appears once placed targets are measured"} icon={<Crosshair size={17} />}>
          {measured.length === 0 ? <Empty title="No measured outcomes yet" /> : (
            <Chart height={260} option={(p) => ({
              grid: { left: 45, right: 12, top: 14, bottom: 40 },
              tooltip: { ...tooltip(p), formatter: (x: any) => `${x.data[2]}<br/>predicted ${x.data[0].toFixed(2)}× · measured ${x.data[1].toFixed(2)}×` },
              xAxis: { type: "value", name: "predicted", nameLocation: "middle", nameGap: 26, min: 0.9, ...axis(p) },
              yAxis: { type: "value", name: "measured", min: 0.9, ...axis(p) },
              series: [
                { type: "scatter", symbolSize: 8, data: measured.map((d) => [d.outcome!.predicted_slowdown!, d.outcome!.observed_slowdown, d.pod_name, d.outcome!.predicted_upper]),
                  itemStyle: { color: (x: any) => (x.data[3] != null && x.data[1] <= x.data[3] ? p.good : p.bad), opacity: 0.8 } },
                { type: "line", data: [[0.9, 0.9], [3, 3]], showSymbol: false, lineStyle: { type: "dashed", color: p.faint }, tooltip: { show: false } },
              ],
            })} />
          )}
        </Card>
        <Card title="Extender latency" subtitle={lat.length ? `median ${fmt.ms(lat[Math.floor(lat.length / 2)])} · p95 ${fmt.ms(lat[Math.floor(0.95 * (lat.length - 1))])} · timeout 2000 ms` : "No decisions yet"} icon={<Timer size={17} />}>
          {lat.length === 0 ? <Empty title="No decisions yet" /> : (
            <Chart height={260} option={(p) => ({
              grid: { left: 45, right: 12, top: 14, bottom: 30 }, tooltip: { ...tooltip(p), trigger: "axis" },
              xAxis: { type: "category", data: rows.map((d) => fmt.time(d.at)).reverse(), ...axis(p), axisLabel: { show: false } },
              yAxis: { type: "value", name: "ms", ...axis(p) },
              series: [{ type: "bar", data: rows.map((d) => ({ value: +d.latency_ms.toFixed(2), itemStyle: { color: d.fallback ? p.warn : p.accent, borderRadius: [3, 3, 0, 0] } })).reverse() }],
            })} />
          )}
        </Card>
      </div>
      <Card title="Decision log" subtitle="Pushed live over the WebSocket · click a row for the breakdown" icon={<Radar size={17} />}>
        {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : rows.length === 0 ? <Empty title="No decisions yet">Submit a pod on the Live scheduler page.</Empty> : (
          <div className="overflow-x-auto"><table className="tbl">
            <thead><tr><th>Time</th><th>Pod</th><th>Workload</th><th>Candidates</th><th title="node the extender scored highest; kube-scheduler adds its own scores before binding">PRISM pick</th><th>Pred. upper</th><th>Measured</th><th>Latency</th><th /></tr></thead>
            <tbody>{rows.map((d) => {
              const c = d.candidates.find((x) => x.node === d.chosen_node);
              return (
                <tr key={d.id} className="cursor-pointer" onClick={() => setOpen(d)}>
                  <td className="text-muted">{fmt.time(d.at)}</td><td className="font-mono text-[11.5px]">{d.pod_name}</td><td>{d.workload}</td>
                  <td><div className="flex items-end gap-0.5">{d.candidates.map((x) => <span key={x.node} title={`${x.node}: ${x.score}`} className="w-2 rounded-sm" style={{ height: 4 + x.score * 2.2, background: x.node === d.chosen_node ? "var(--accent)" : "var(--line)" }} />)}</div></td>
                  <td className="font-medium">{d.chosen_node ?? "—"}</td><td style={{ color: slowColor(c?.upper) }}>{fmt.x(c?.upper)}</td>
                  <td>{d.outcome ? <span style={{ color: slowColor(d.outcome.observed_slowdown) }}>{fmt.x(d.outcome.observed_slowdown)}</span> : <span className="text-faint">—</span>}</td>
                  <td className="text-muted">{fmt.ms(d.latency_ms)}</td><td><StatusTag s={d.fallback ? "fallback" : "scored"} /></td></tr>);
            })}</tbody></table>
            {q.hasNextPage && <button className="btn mt-3" onClick={() => q.fetchNextPage()}>Load more</button>}</div>)}
      </Card>
      <Drawer open={!!open} onClose={() => setOpen(null)} title={open?.pod_name}>{open && <DecisionDetail d={open} />}</Drawer>
    </div>
  );
}
