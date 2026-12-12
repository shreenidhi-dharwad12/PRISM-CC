import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, can } from "../api/client";
import { AXIS, Card, Chart, Query, StatusTag, fmt, useToast } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

function Detail({ id }: { id: string }) {
  const q = useQuery({ queryKey: ["abtests", id], queryFn: () => api.get<any>(`/abtests/${id}`) });
  return (
    <Query q={q}>{(a) => a.status !== "done" ? <div className="text-muted">Status: {a.status}</div> : (
      <div className="grid grid-cols-2 gap-4 max-lg:grid-cols-1">
        <Chart height={300} option={{
          grid: { left: 45, right: 10, top: 20, bottom: 40 }, tooltip: { formatter: (p: any) => `${p.value[2]}<br/>default ${p.value[0]}x → ours ${p.value[1]}x` },
          xAxis: { type: "value", name: "default scheduler slowdown", nameLocation: "middle", nameGap: 25, min: 0.9, ...AXIS },
          yAxis: { type: "value", name: "ours", min: 0.9, ...AXIS },
          series: [{ type: "scatter", symbolSize: 6, itemStyle: { color: "#4a7bd0" }, data: a.results.pairs.map((p: any[]) => [p[1].toFixed(3), p[2].toFixed(3), p[0]]) },
            { type: "line", data: [[0.9, 0.9], [3, 3]], showSymbol: false, lineStyle: { type: "dashed", color: "#9aa1a8" } }],
        }} />
        <table className="tbl"><thead><tr><th /><th>Default scheduler</th><th>noisy-neighbour-scheduler</th></tr></thead>
          <tbody>
            {[["Mean slowdown", "mean"], ["p95 slowdown", "p95"], ["Worst", "max"]].map(([l, k]) => <tr key={k}><td>{l}</td><td>{fmt.x(a.results.summary.default[k])}</td><td>{fmt.x(a.results.summary.nn[k])}</td></tr>)}
            <tr><td>SLO violations (slowdown &gt; {a.results.config.slo_slowdown})</td><td>{fmt.pct(a.results.summary.default.slo_violation_rate)}</td><td>{fmt.pct(a.results.summary.nn.slo_violation_rate)}</td></tr>
            <tr><td>Pods compared</td><td colSpan={2}>{a.results.summary.nn.n} (better {a.results.summary.better}, same {a.results.summary.same}, worse {a.results.summary.worse})</td></tr>
            <tr><td>Wilcoxon signed-rank p</td><td colSpan={2}>{a.results.summary.wilcoxon_p == null ? "—" : a.results.summary.wilcoxon_p.toExponential(2)}</td></tr>
            <tr><td>Pending pods / extender fallbacks</td><td>{a.results.summary.pending.default}</td><td>{a.results.summary.pending.nn} / {a.results.summary.extender_fallbacks}</td></tr>
          </tbody></table>
      </div>)}
    </Query>
  );
}

export default function Evaluation() {
  const user = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["abtests"], queryFn: () => api.get<any[]>("/abtests"), refetchInterval: 10000 });
  const [open, setOpen] = useState<string | null>(null);
  const [form, setForm] = useState({ name: "ab-1", sequences: 20, targets_per_sequence: 3, neighbours_per_sequence: 3, seed: 42 });
  const create = useMutation({
    mutationFn: () => api.post<{ id: string }>("/abtests", form),
    onSuccess: (r) => { toast.ok("A/B test queued"); setOpen(r.id); qc.invalidateQueries({ queryKey: ["abtests"] }); }, onError: toast.err,
  });
  return (
    <div className="space-y-4">
      {toast.node}
      <h1 className="page">Online A/B evaluation</h1>
      <p className="text-muted">The same pod arrival sequence is placed twice — by the default scheduler and by ours with the active model — and the measured P99 slowdown of every latency-sensitive pod is compared. In this build the test runs on the simulated cluster and clears it first.</p>
      {can.write(user) && (
        <Card title="New test">
          <form className="grid grid-cols-6 gap-3 max-md:grid-cols-2" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
            <div><label className="label">Name</label><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></div>
            {(["sequences", "targets_per_sequence", "neighbours_per_sequence", "seed"] as const).map((k) => (
              <div key={k}><label className="label">{k.split("_").join(" ")}</label><input className="input" type="number" value={form[k]} onChange={(e) => setForm({ ...form, [k]: Number(e.target.value) })} /></div>))}
            <div className="flex items-end"><button className="btn btn-primary" disabled={create.isPending}>Run</button></div>
          </form>
        </Card>
      )}
      <Card title="Tests">
        <Query q={list} empty={(l) => l.length === 0}>{(rows) => (
          <table className="tbl"><thead><tr><th>Name</th><th>Status</th><th>Default mean</th><th>Ours mean</th><th>Mean improvement</th><th>p95 improvement</th><th>Created</th></tr></thead>
            <tbody>{rows.map((a) => (
              <tr key={a.id} className="cursor-pointer hover:bg-[#f6f8fa]" onClick={() => setOpen(a.id)}><td className="text-accent">{a.name}</td><td><StatusTag s={a.status} />{a.error && <span className="text-bad"> {a.error}</span>}</td>
                <td>{fmt.x(a.summary?.default?.mean)}</td><td>{fmt.x(a.summary?.nn?.mean)}</td><td>{a.summary ? `${a.summary.mean_improvement_pct.toFixed(1)}%` : "—"}</td>
                <td>{a.summary ? `${a.summary.p95_improvement_pct.toFixed(1)}%` : "—"}</td><td>{fmt.date(a.created_at)}</td></tr>))}</tbody></table>)}
        </Query>
      </Card>
      {open && <Card title="Result"><Detail id={open} /></Card>}
    </div>
  );
}
