import { useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Experiment, Page, Run } from "../api/types";
import { AXIS, Card, Chart, ErrorBox, Loading, Query, StatusTag, fmt } from "../components/ui";

export default function Runs() {
  const [f, setF] = useState({ experiment_id: "", target: "", node: "", kind: "" });
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  const exps = useQuery({ queryKey: ["experiments"], queryFn: () => api.get<Page<Experiment>>("/experiments?limit=100") });
  const sum = useQuery({ queryKey: ["runs-summary", f.experiment_id], queryFn: () => api.get<any>(`/runs/summary${f.experiment_id ? `?experiment_id=${f.experiment_id}` : ""}`) });
  const runs = useInfiniteQuery({
    queryKey: ["runs", qs], initialPageParam: "",
    queryFn: ({ pageParam }) => api.get<Page<Run>>(`/runs?limit=100&${qs}${pageParam ? `&cursor=${pageParam}` : ""}`),
    getNextPageParam: (p) => p.next_cursor ?? undefined,
  });
  const rows = runs.data?.pages.flatMap((p) => p.items) ?? [];
  const labels = sum.data ? sum.data.histogram.edges.map((e: number, i: number, a: number[]) => i === 0 ? `<${e}` : i === a.length - 1 ? `≥${a[i - 1]}` : `${a[i - 1]}–${e}`) : [];
  return (
    <div className="space-y-4">
      <h1 className="page">Runs</h1>
      <div className="grid grid-cols-2 gap-3 max-lg:grid-cols-1">
        <Card title="Measured slowdown distribution" right={`${sum.data?.total ?? 0} co-located runs`}>
          <Query q={sum}>{(s) => (
            <Chart option={{ grid: { left: 40, right: 10, top: 10, bottom: 40 }, tooltip: {},
              xAxis: { type: "category", data: labels, name: "P99 slowdown", nameLocation: "middle", nameGap: 28, ...AXIS },
              yAxis: { type: "value", ...AXIS }, series: [{ type: "bar", data: s.histogram.counts, itemStyle: { color: "#4a7bd0" } }] }} />)}
          </Query>
        </Card>
        <Card title="Mean slowdown by target and node">
          <Query q={sum} empty={(s) => s.by_target_node.length === 0}>{(s) => (
            <div className="max-h-[220px] overflow-y-auto"><table className="tbl"><thead><tr><th>Target</th><th>Node</th><th>Runs</th><th>Mean</th><th>Max</th></tr></thead>
              <tbody>{s.by_target_node.map((r: any) => <tr key={r.target + r.node}><td>{r.target}</td><td>{r.node}</td><td>{r.runs}</td><td>{fmt.x(r.mean_slowdown)}</td><td>{fmt.x(r.max_slowdown)}</td></tr>)}</tbody></table></div>)}
          </Query>
        </Card>
      </div>
      <Card title="All runs">
        <div className="mb-3 grid grid-cols-4 gap-2 max-md:grid-cols-2">
          <select className="input" value={f.experiment_id} onChange={(e) => setF({ ...f, experiment_id: e.target.value })}><option value="">All experiments</option>{exps.data?.items.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}</select>
          <input className="input" placeholder="target" value={f.target} onChange={(e) => setF({ ...f, target: e.target.value })} />
          <input className="input" placeholder="node" value={f.node} onChange={(e) => setF({ ...f, node: e.target.value })} />
          <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="">solo + coloc</option><option value="solo">solo</option><option value="coloc">coloc</option></select>
        </div>
        {runs.isLoading ? <Loading /> : runs.error ? <ErrorBox error={runs.error} /> : (
          <div className="overflow-x-auto"><table className="tbl">
            <thead><tr><th>Time</th><th>Kind</th><th>Target</th><th>Neighbours</th><th>Node</th><th>Load</th><th>P99</th><th>Solo P99</th><th>Slowdown</th><th>PSI cpu/mem/io</th><th /></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id}><td>{fmt.time(r.created_at)}</td><td>{r.kind}</td><td>{r.target}</td><td>{r.neighbours.join(" + ") || "—"}</td>
                <td>{r.node} <span className="text-muted">{r.node_type}</span></td><td>{r.load_frac}</td><td>{fmt.ms(r.p99_ms)}</td><td>{fmt.ms(r.solo_p99_ms)}</td>
                <td className={r.slowdown && r.slowdown > 1.3 ? "font-bold text-bad" : ""}>{fmt.x(r.slowdown)}</td>
                <td>{["psi_cpu", "psi_mem", "psi_io"].map((k) => fmt.n(r.signals?.[k], 2)).join(" / ")}</td>
                <td>{r.status !== "ok" && <StatusTag s={r.status} />}</td></tr>))}</tbody>
          </table>
            {runs.hasNextPage && <button className="btn mt-3" onClick={() => runs.fetchNextPage()} disabled={runs.isFetchingNextPage}>Load more</button>}
            {rows.length === 0 && <div className="py-6 text-center text-muted">No runs yet. Start an experiment.</div>}
          </div>)}
      </Card>
    </div>
  );
}
