import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, can } from "../api/client";
import type { Dataset, LeaderRow, Model } from "../api/types";
import { AXIS, Bar, Card, Chart, Query, StatusTag, fmt, useToast } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

const FAMILIES = [
  ["A", "Sensitivity-pressure (8 params)", "interpretable baseline, NNLS"],
  ["B", "LightGBM + conformal", "mean + 0.9 quantile, split-conformal"],
  ["C", "Deep Sets + GNN", "neighbour sets + call graph (GraphSAGE)"],
  ["D", "Gaussian process", "Matérn 5/2 ARD, native variance"],
];
const PROTOCOLS = [["loao", "Leave one application out"], ["lono", "Leave one node out"], ["random", "Random split"]];

function Detail({ id, onClose }: { id: string; onClose: () => void }) {
  const [proto, setProto] = useState("loao");
  const m = useQuery({ queryKey: ["models", id], queryFn: () => api.get<Model>(`/models/${id}`) });
  const ev = useQuery({ queryKey: ["models", id, proto], queryFn: () => api.get<any>(`/models/${id}/evaluation/${proto}`) });
  const targets = Array.from(new Set<string>((ev.data?.scatter ?? []).map((p: any[]) => p[2])));
  return (
    <Card title={m.data ? `${m.data.family} · ${m.data.name} v${m.data.version}` : "Model"} right={<button className="btn" onClick={onClose}>Close</button>}>
      <div className="mb-3 flex gap-2">{PROTOCOLS.map(([p, l]) => <button key={p} className={`btn ${proto === p ? "btn-primary" : ""}`} onClick={() => setProto(p)}>{l}</button>)}</div>
      <div className="grid grid-cols-2 gap-4 max-lg:grid-cols-1">
        <Query q={ev}>{(e) => (
          <Chart height={300} option={{
            grid: { left: 45, right: 10, top: 30, bottom: 40 }, tooltip: { formatter: (p: any) => `${p.seriesName}<br/>measured ${p.value[0]}x, predicted ${p.value[1]}x` },
            legend: { top: 0, type: "scroll", textStyle: { fontSize: 11 } },
            xAxis: { type: "value", name: "measured slowdown", nameLocation: "middle", nameGap: 25, min: 0.8, ...AXIS },
            yAxis: { type: "value", name: "predicted", min: 0.8, ...AXIS },
            series: [...targets.map((t) => ({ name: t, type: "scatter" as const, symbolSize: 5, data: e.scatter.filter((p: any[]) => p[2] === t).map((p: any[]) => [p[0], p[1]]) })),
              { name: "ideal", type: "line" as const, data: [[0.8, 0.8], [3, 3]], showSymbol: false, lineStyle: { type: "dashed", color: "#9aa1a8" } }],
          }} />)}
        </Query>
        <div>
          <Query q={ev}>{(e) => (
            <table className="tbl"><thead><tr><th>Held-out fold</th><th>n</th><th>MAE</th><th>Spearman</th><th>Pairwise</th><th>Coverage</th></tr></thead>
              <tbody>{e.folds.map((f: any) => <tr key={f.fold}><td>{f.fold}</td><td>{f.n}</td><td>{fmt.n(f.mae)}</td><td>{fmt.n(f.spearman, 2)}</td><td>{fmt.pct(f.pairwise_acc)}</td><td>{fmt.pct(f.coverage_90)}</td></tr>)}</tbody></table>)}
          </Query>
          <div className="mt-3 text-[12px]"><div className="label">Parameters and training details</div>
            <pre className="max-h-56 overflow-auto rounded bg-[#f6f8fa] p-2 text-[11px]">{JSON.stringify(m.data?.params, null, 1)}</pre></div>
        </div>
      </div>
    </Card>
  );
}

export default function Models() {
  const user = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [proto, setProto] = useState("loao");
  const [open, setOpen] = useState<string | null>(null);
  const models = useQuery({ queryKey: ["models"], queryFn: () => api.get<Model[]>("/models") });
  const lb = useQuery({ queryKey: ["leaderboard", proto], queryFn: () => api.get<{ items: LeaderRow[] }>(`/evaluations/leaderboard?protocol=${proto}`) });
  const ds = useQuery({ queryKey: ["datasets"], queryFn: () => api.get<Dataset[]>("/datasets") });
  const ready = (ds.data ?? []).filter((d) => d.status === "ready");
  const [form, setForm] = useState({ family: "B", dataset_id: "", feature_level: "full" });
  const train = useMutation({
    mutationFn: (fam?: string) => api.post<Model>("/models/train", { ...form, family: fam ?? form.family, dataset_id: form.dataset_id || ready[0]?.id }),
    onSuccess: (m) => { toast.ok(`Training ${m.family} v${m.version}`); qc.invalidateQueries({ queryKey: ["models"] }); }, onError: toast.err,
  });
  const activate = useMutation({
    mutationFn: (id: string) => api.post<Model>(`/models/${id}/activate`),
    onSuccess: (m) => { toast.ok(`Model ${m.family} v${m.version} is now active`); qc.invalidateQueries({ queryKey: ["models"] }); qc.invalidateQueries({ queryKey: ["leaderboard"] }); }, onError: toast.err,
  });
  const training = (models.data ?? []).filter((m) => m.status === "training");
  return (
    <div className="space-y-4">
      {toast.node}
      <h1 className="page">Models</h1>
      <Card title="Leaderboard" right={<div className="flex gap-1">{PROTOCOLS.map(([p, l]) => <button key={p} className={`btn ${proto === p ? "btn-primary" : ""}`} onClick={() => setProto(p)}>{l}</button>)}</div>}>
        <Query q={lb} empty={(p) => p.items.length === 0}>{(p) => (
          <div className="overflow-x-auto"><table className="tbl">
            <thead><tr><th>Model</th><th>Dataset</th><th>Features</th><th>MAE</th><th>Spearman</th><th>Pairwise placement accuracy</th><th>90% coverage</th><th>Train time</th><th /></tr></thead>
            <tbody>{p.items.map((r) => (
              <tr key={r.model_id}><td><button className="text-accent hover:underline" onClick={() => setOpen(r.model_id)}>{r.family} · {r.name} v{r.version}</button></td>
                <td>{r.dataset}</td><td>{r.feature_level}</td><td>{fmt.n(r.mae)}</td><td>{fmt.n(r.spearman, 2)}</td>
                <td><div className="flex items-center gap-2"><Bar value={r.pairwise_acc} /> {fmt.pct(r.pairwise_acc)}</div></td>
                <td className={r.coverage_90 < 0.85 ? "text-warn" : ""}>{fmt.pct(r.coverage_90)}</td><td>{r.train_seconds ? `${r.train_seconds.toFixed(1)} s` : "—"}</td>
                <td>{r.is_active ? <StatusTag s="active" /> : can.write(user) && <button className="btn" onClick={() => { if (confirm(`Activate ${r.family} v${r.version}? New pods will be scored with it.`)) activate.mutate(r.model_id); }}>Activate</button>}</td></tr>))}</tbody>
          </table></div>)}
        </Query>
        {training.length > 0 && <div className="mt-2 text-muted">Training now: {training.map((m) => `${m.family} v${m.version}`).join(", ")}</div>}
        {(models.data ?? []).filter((m) => m.status === "failed").slice(0, 3).map((m) => <div key={m.id} className="mt-1 text-bad">{m.family} v{m.version} failed: {m.error}</div>)}
      </Card>
      {open && <Detail id={open} onClose={() => setOpen(null)} />}
      {can.write(user) && (
        <Card title="Train">
          <form className="grid grid-cols-4 gap-3 max-md:grid-cols-1" onSubmit={(e) => { e.preventDefault(); train.mutate(undefined); }}>
            <div><label className="label">Model family</label><select className="input" value={form.family} onChange={(e) => setForm({ ...form, family: e.target.value })}>{FAMILIES.map(([f, n, d]) => <option key={f} value={f}>{f} · {n} ({d})</option>)}</select></div>
            <div><label className="label">Dataset</label><select className="input" value={form.dataset_id} onChange={(e) => setForm({ ...form, dataset_id: e.target.value })}>{ready.map((d) => <option key={d.id} value={d.id}>{d.version} ({d.row_count} rows)</option>)}</select></div>
            <div><label className="label">Feature level (ablation)</label><select className="input" value={form.feature_level} onChange={(e) => setForm({ ...form, feature_level: e.target.value })}><option value="full">full</option><option value="no_psi">no_psi (drop PSI signals)</option><option value="fingerprint_only">fingerprint_only</option></select></div>
            <div className="flex items-end gap-2"><button className="btn btn-primary" disabled={!ready.length || train.isPending}>Train</button>
              <button type="button" className="btn" disabled={!ready.length} onClick={() => FAMILIES.forEach(([f]) => train.mutate(f))}>Train all four</button></div>
          </form>
          {!ready.length && <p className="mt-2 text-muted">Build a dataset first.</p>}
        </Card>
      )}
    </div>
  );
}
