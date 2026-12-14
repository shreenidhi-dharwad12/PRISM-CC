import { useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { BarChart3, Grid3x3, ListFilter } from "lucide-react";
import { api } from "../api/client";
import type { Experiment, NodeView, Page, Run } from "../api/types";
import { Card, Chart, Empty, ErrorBox, Loading, PageHeader, Query, StatusTag, axis, fmt, slowColor, tooltip } from "../components/ui";

interface Heat { targets: string[]; mixes: string[]; cells: { target: string; mix: string; slowdown: number; runs: number }[] }

function Heatmap({ h }: { h: Heat }) {
  const max = Math.max(1.6, ...h.cells.map((c) => c.slowdown));
  return (
    <Chart height={Math.max(220, h.targets.length * 38 + 130)} option={(p) => ({
      tooltip: { ...tooltip(p), formatter: (q: any) => { const c = h.cells.find((x) => x.target === h.targets[q.value[1]] && x.mix === h.mixes[q.value[0]]); return `<b>${h.targets[q.value[1]]}</b> next to<br/>${h.mixes[q.value[0]]}<br/>mean P99 slowdown <b>${q.value[2].toFixed(2)}×</b> · ${c?.runs ?? 0} runs`; } },
      grid: { left: 120, right: 70, top: 10, bottom: 110 },
      xAxis: { type: "category", data: h.mixes, axisLabel: { color: p.muted, rotate: 35, fontSize: 10.5, interval: 0 }, axisLine: { show: false }, axisTick: { show: false }, splitArea: { show: false } },
      yAxis: { type: "category", data: h.targets, axisLabel: { color: p.ink, fontSize: 11.5 }, axisLine: { show: false }, axisTick: { show: false } },
      visualMap: { min: 1, max, calculable: true, orient: "vertical", right: 0, top: "center", itemHeight: 150, text: [`${max.toFixed(1)}×`, "1×"], textStyle: { color: p.muted, fontSize: 11 },
        inRange: { color: ["#1fa971", "#a3d977", "#f6d55c", "#f39c4a", "#e4572e", "#b31b4b"] } },
      series: [{ type: "heatmap", data: h.cells.map((c) => [h.mixes.indexOf(c.mix), h.targets.indexOf(c.target), +c.slowdown.toFixed(3)]),
        label: { show: h.mixes.length <= 14, color: "#111", fontSize: 10, formatter: (q: any) => q.value[2].toFixed(2) },
        itemStyle: { borderColor: p.panel, borderWidth: 2, borderRadius: 4 }, emphasis: { itemStyle: { borderColor: p.ink, borderWidth: 1.5 } } }],
    })} />
  );
}

export default function Runs() {
  const [f, setF] = useState({ experiment_id: "", target: "", node: "", kind: "" });
  const [heatNode, setHeatNode] = useState("");
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  const exps = useQuery({ queryKey: ["experiments"], queryFn: () => api.get<Page<Experiment>>("/experiments?limit=100") });
  const nodes = useQuery({ queryKey: ["nodes"], queryFn: () => api.get<{ nodes: NodeView[] }>("/cluster/nodes") });
  const sum = useQuery({ queryKey: ["runs-summary", f.experiment_id], queryFn: () => api.get<any>(`/runs/summary${f.experiment_id ? `?experiment_id=${f.experiment_id}` : ""}`) });
  const hqs = new URLSearchParams(Object.entries({ experiment_id: f.experiment_id, node: heatNode }).filter(([, v]) => v)).toString();
  const heat = useQuery({ queryKey: ["runs-summary", "heatmap", hqs], queryFn: () => api.get<Heat>(`/runs/heatmap${hqs ? `?${hqs}` : ""}`) });
  const runs = useInfiniteQuery({
    queryKey: ["runs", qs], initialPageParam: "",
    queryFn: ({ pageParam }) => api.get<Page<Run>>(`/runs?limit=50&${qs}${pageParam ? `&cursor=${pageParam}` : ""}`),
    getNextPageParam: (p) => p.next_cursor ?? undefined,
  });
  const rows = runs.data?.pages.flatMap((p) => p.items) ?? [];
  const labels: string[] = sum.data ? sum.data.histogram.edges.map((e: number, i: number, a: number[]) => i === 0 ? `<${e}` : i === a.length - 1 ? `≥${a[i - 1]}` : `${a[i - 1]}–${e}`) : [];

  return (
    <div className="space-y-5">
      <PageHeader title="Runs" icon={<BarChart3 size={20} />} subtitle="Every measurement: a target's P99 latency alone (solo) or next to neighbours (coloc). Slowdown = coloc P99 / solo P99."
        actions={<select className="input w-auto" value={f.experiment_id} onChange={(e) => setF({ ...f, experiment_id: e.target.value })}><option value="">All experiments</option>{exps.data?.items.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}</select>} />

      <Card title="Interference heatmap" subtitle="Mean P99 slowdown of each target (rows) next to each neighbour mix (columns). Mixes sorted from mild to harsh." icon={<Grid3x3 size={17} />}
        right={<select className="input !w-auto !py-1 text-[12px]" value={heatNode} onChange={(e) => setHeatNode(e.target.value)} aria-label="node"><option value="">all nodes</option>{nodes.data?.nodes.map((n) => <option key={n.name} value={n.name}>{n.name} · {n.instance_type}</option>)}</select>}>
        <Query q={heat} empty={(h) => h.cells.length === 0} emptyView={<Empty title="No co-located runs yet">Run an experiment to fill the heatmap.</Empty>}>{(h) => <Heatmap h={h} />}</Query>
      </Card>

      <div className="grid grid-cols-2 gap-4 max-lg:grid-cols-1">
        <Card title="Slowdown distribution" subtitle={`${sum.data?.total ?? 0} co-located runs`} icon={<BarChart3 size={17} />}>
          <Query q={sum}>{(s) => (
            <Chart height={250} option={(p) => ({ grid: { left: 40, right: 10, top: 10, bottom: 44 }, tooltip: { ...tooltip(p) },
              xAxis: { type: "category", data: labels, name: "P99 slowdown", nameLocation: "middle", nameGap: 30, ...axis(p), splitLine: { show: false } },
              yAxis: { type: "value", ...axis(p) },
              series: [{ type: "bar", barWidth: "70%", data: s.histogram.counts.map((c: number, i: number) => ({ value: c, itemStyle: { color: ["#1fa971", "#5cbf6e", "#a3d977", "#f6d55c", "#f39c4a", "#e4572e", "#c73a3a", "#b31b4b", "#8a1538", "#6b0f2a"][Math.min(i, 9)], borderRadius: [5, 5, 0, 0] } })) }] })} />)}
          </Query>
        </Card>
        <Card title="By target and node" subtitle="Mean and worst slowdown" icon={<ListFilter size={17} />}>
          <Query q={sum} empty={(s) => s.by_target_node.length === 0}>{(s) => (
            <div className="max-h-[250px] overflow-y-auto"><table className="tbl"><thead><tr><th>Target</th><th>Node</th><th>Runs</th><th>Mean</th><th>Worst</th></tr></thead>
              <tbody>{s.by_target_node.map((r: any) => (
                <tr key={r.target + r.node}><td className="font-medium">{r.target}</td><td>{r.node}</td><td>{r.runs}</td>
                  <td><span className="font-semibold" style={{ color: slowColor(r.mean_slowdown) }}>{fmt.x(r.mean_slowdown)}</span></td>
                  <td><span style={{ color: slowColor(r.max_slowdown) }}>{fmt.x(r.max_slowdown)}</span></td></tr>))}</tbody></table></div>)}
          </Query>
        </Card>
      </div>

      <Card title="All runs" icon={<ListFilter size={17} />}>
        <div className="mb-4 grid grid-cols-3 gap-2 max-md:grid-cols-1">
          <input className="input" placeholder="filter by target" value={f.target} onChange={(e) => setF({ ...f, target: e.target.value })} />
          <input className="input" placeholder="filter by node" value={f.node} onChange={(e) => setF({ ...f, node: e.target.value })} />
          <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="">solo + coloc</option><option value="solo">solo only</option><option value="coloc">coloc only</option></select>
        </div>
        {runs.isLoading ? <Loading /> : runs.error ? <ErrorBox error={runs.error} /> : rows.length === 0 ? <Empty title="No runs yet">Start an experiment.</Empty> : (
          <div className="overflow-x-auto"><table className="tbl">
            <thead><tr><th>Time</th><th>Kind</th><th>Target</th><th>Neighbours</th><th>Node</th><th>Load</th><th>P99</th><th>Solo P99</th><th>Slowdown</th><th>PSI cpu / mem / io</th><th /></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id}><td className="text-muted">{fmt.time(r.created_at)}</td><td><span className={`tag ${r.kind === "solo" ? "" : "tag-info"}`}>{r.kind}</span></td><td className="font-medium">{r.target}</td>
                <td className="max-w-[220px] truncate" title={r.neighbours.join(" + ")}>{r.neighbours.join(" + ") || <span className="text-faint">—</span>}</td>
                <td>{r.node} <span className="text-faint">{r.node_type}</span></td><td>{r.load_frac}</td><td>{fmt.ms(r.p99_ms)}</td><td className="text-muted">{fmt.ms(r.solo_p99_ms)}</td>
                <td>{r.slowdown == null ? "—" : <span className="rounded-md px-1.5 py-0.5 font-semibold" style={{ color: slowColor(r.slowdown), background: "color-mix(in srgb, currentColor 12%, transparent)" }}>{fmt.x(r.slowdown)}</span>}</td>
                <td className="font-mono text-[11.5px] text-muted">{["psi_cpu", "psi_mem", "psi_io"].map((k) => fmt.n(r.signals?.[k], 2)).join(" / ")}</td>
                <td>{r.status !== "ok" && <StatusTag s={r.status} />}</td></tr>))}</tbody>
          </table>
            {runs.hasNextPage && <button className="btn mt-3" onClick={() => runs.fetchNextPage()} disabled={runs.isFetchingNextPage}>Load more</button>}
          </div>)}
      </Card>
    </div>
  );
}
