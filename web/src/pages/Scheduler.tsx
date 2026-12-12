import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, can } from "../api/client";
import type { Candidate, NodeView, Pod, Workload } from "../api/types";
import { Card, Query, fmt, useToast } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

export default function Scheduler() {
  const user = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const nodes = useQuery({ queryKey: ["nodes"], queryFn: () => api.get<{ simulated: boolean; backend: string; nodes: NodeView[] }>("/cluster/nodes"), refetchInterval: 5000 });
  const wls = useQuery({ queryKey: ["workloads"], queryFn: () => api.get<any[]>("/workloads") });
  const [form, setForm] = useState({ workload: "redis", load_frac: 0.6, scheduler: "noisy-neighbour-scheduler" });
  const [last, setLast] = useState<Pod | null>(null);
  const [explain, setExplain] = useState<{ candidates: Candidate[]; reason: string | null } | null>(null);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["nodes"] }); qc.invalidateQueries({ queryKey: ["decisions"] }); };
  const submit = useMutation({
    mutationFn: () => api.post<Pod>("/cluster/pods", form),
    onSuccess: (p) => { setLast(p); refresh(); toast.ok(p.status === "Running" ? `${p.name} → ${p.node}` : `${p.name} pending: ${p.reason}`); }, onError: toast.err,
  });
  const ex = useMutation({ mutationFn: () => api.post<any>("/cluster/explain", form), onSuccess: setExplain, onError: toast.err });
  const del = useMutation({ mutationFn: (n: string) => api.del(`/cluster/pods/${n}`), onSuccess: refresh, onError: toast.err });
  const reset = useMutation({ mutationFn: () => api.post("/cluster/reset"), onSuccess: () => { setLast(null); refresh(); }, onError: toast.err });
  const isNb = form.workload.includes("@");
  return (
    <div className="space-y-4">
      {toast.node}
      <div className="flex items-center justify-between">
        <h1 className="page">Live scheduler</h1>
        {nodes.data?.simulated && <span className="tag tag-warn">Simulated cluster — on AWS this page shows the real k3s nodes</span>}
      </div>
      {can.write(user) && (
        <Card title="Submit a pod">
          <form className="grid grid-cols-5 gap-3 max-md:grid-cols-1" onSubmit={(e) => { e.preventDefault(); submit.mutate(); }}>
            <div><label className="label">Workload</label><select className="input" value={form.workload} onChange={(e) => setForm({ ...form, workload: e.target.value })}>
              {(wls.data ?? []).map((w: Workload) => <option key={w.id} value={w.name}>{w.name} ({w.kind})</option>)}</select></div>
            <div><label className="label">Load fraction {isNb && "(targets only)"}</label><input className="input" type="number" min={0.05} max={1} step={0.05} value={form.load_frac} disabled={isNb} onChange={(e) => setForm({ ...form, load_frac: Number(e.target.value) })} /></div>
            <div><label className="label">schedulerName</label><select className="input" value={form.scheduler} onChange={(e) => setForm({ ...form, scheduler: e.target.value })}><option>noisy-neighbour-scheduler</option><option>default-scheduler</option></select></div>
            <div className="col-span-2 flex items-end gap-2">
              <button className="btn btn-primary" disabled={submit.isPending}>Create pod</button>
              <button type="button" className="btn" onClick={() => ex.mutate()}>Explain scores</button>
              <button type="button" className="btn btn-danger" onClick={() => { if (confirm("Delete every pod on the simulated cluster?")) reset.mutate(); }}>Reset cluster</button>
            </div>
          </form>
          {last && (
            <div className="mt-3 rounded bg-[#f6f8fa] p-3">
              <div className="font-bold">{last.name}: {last.status} {last.node && `on ${last.node}`} {last.note && <span className="tag tag-warn ml-1">{last.note}</span>}</div>
              {last.scores && (
                <table className="tbl mt-2"><thead><tr><th>Node</th><th>NodeResourcesFit</th><th>BalancedAllocation</th><th>Extender (0-10, weight 5)</th><th>Total</th></tr></thead>
                  <tbody>{Object.entries(last.scores).map(([n, s]) => (
                    <tr key={n} className={n === last.node ? "font-bold" : ""}><td>{n}</td><td>{s.NodeResourcesFit}</td><td>{s.NodeResourcesBalancedAllocation}</td><td>{s.extender ?? "—"}</td><td>{last.totals?.[n]}</td></tr>))}</tbody></table>)}
            </div>
          )}
          {explain && (
            <div className="mt-3">
              <div className="label">Cost per node for {form.workload}: its own predicted slowdown (targets) plus the extra slowdown it causes the latency-sensitive pods already there{explain.reason && ` — ${explain.reason}`}</div>
              <table className="tbl"><thead><tr><th>Node</th><th>Own mean</th><th>Own upper (90%)</th><th>Harm to pods already there</th><th>Score</th><th>Biggest feature contributions (model B)</th></tr></thead>
                <tbody>{explain.candidates.map((c) => (
                  <tr key={c.node}><td>{c.node}</td><td>{fmt.x(c.mean)}</td><td>{fmt.x(c.upper)}</td><td title={c.victims?.map((v) => `${v.pod} +${v.extra_slowdown.toFixed(3)}`).join(", ")}>{c.harm ? `+${c.harm.toFixed(3)}` : "0"}</td><td>{c.score}</td>
                    <td className="text-[11.5px]">{c.contributions?.map((x) => `${x.feature} ${x.value > 0 ? "+" : ""}${x.value.toFixed(3)}`).join(", ") ?? "available when model B is active"}</td></tr>))}</tbody></table>
            </div>
          )}
        </Card>
      )}
      <Query q={nodes}>{(d) => (
        <div className="grid grid-cols-2 gap-3 max-lg:grid-cols-1">
          {d.nodes.map((n) => (
            <Card key={n.name} title={`${n.name} · ${n.instance_type}`} right={n.requested && `requested ${n.requested.cpu.toFixed(2)} / ${n.allocatable?.cpu.toFixed(1)} CPU`}>
              <div className="mb-3 grid grid-cols-4 gap-2 text-[12px]">
                {["psi_cpu", "psi_mem", "psi_io", "sched_wait"].map((k) => (
                  <div key={k}><div className="text-muted">{k}</div><div className="text-[16px] font-bold">{fmt.pct(n.signals[k], 0)}</div></div>))}
              </div>
              <table className="tbl"><thead><tr><th>Pod</th><th>Workload</th><th>Load</th><th>Scheduler</th><th /></tr></thead>
                <tbody>{n.pods.length === 0 ? <tr><td colSpan={5} className="text-muted">no pods</td></tr> : n.pods.map((p: any) => (
                  <tr key={p.name}><td>{p.name}</td><td>{p.workload}</td><td>{p.load_frac ?? "—"}</td><td>{p.scheduler_name === "noisy-neighbour-scheduler" ? "ours" : "default"}</td>
                    <td>{can.write(user) && <button className="btn" onClick={() => del.mutate(p.name)}>Delete</button>}</td></tr>))}</tbody></table>
            </Card>))}
        </div>)}
      </Query>
    </div>
  );
}
