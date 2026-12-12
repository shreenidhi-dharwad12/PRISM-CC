import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, can } from "../api/client";
import type { Dataset, Experiment, Page } from "../api/types";
import { Card, Query, StatusTag, fmt, useToast } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

export default function Datasets() {
  const user = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const ds = useQuery({ queryKey: ["datasets"], queryFn: () => api.get<Dataset[]>("/datasets") });
  const exps = useQuery({ queryKey: ["experiments"], queryFn: () => api.get<Page<Experiment>>("/experiments?limit=100") });
  const [sel, setSel] = useState<string[]>([]);
  const [version, setVersion] = useState("");
  const create = useMutation({
    mutationFn: () => api.post<Dataset>("/datasets", { experiment_ids: sel, version: version || null }),
    onSuccess: () => { toast.ok("Building dataset"); setSel([]); setVersion(""); qc.invalidateQueries({ queryKey: ["datasets"] }); },
    onError: toast.err,
  });
  const download = async (id: string) => {
    try { const r = await api.get<{ url: string }>(`/datasets/${id}/download`); window.location.href = r.url; } catch (e) { toast.err(e); }
  };
  return (
    <div className="space-y-4">
      {toast.node}
      <h1 className="page">Datasets</h1>
      <p className="text-muted">A dataset version freezes a set of runs (with the fingerprints in use at that moment) into Parquet in object storage. Versions never change, so every model can be traced to exactly the data it saw.</p>
      <Card title="Versions">
        <Query q={ds} empty={(d) => d.length === 0}>{(rows) => (
          <table className="tbl"><thead><tr><th>Version</th><th>Status</th><th>Rows</th><th>Mean / p90 / max slowdown</th><th>Targets</th><th>Storage</th><th>Created</th><th /></tr></thead>
            <tbody>{rows.map((d) => (
              <tr key={d.id}><td className="font-medium">{d.version}</td><td><StatusTag s={d.status} />{d.stats?.error && <div className="text-bad text-[11px]">{d.stats.error}</div>}</td><td>{d.row_count}</td>
                <td>{d.stats?.slowdown ? `${fmt.x(d.stats.slowdown.mean)} / ${fmt.x(d.stats.slowdown.p90)} / ${fmt.x(d.stats.slowdown.max)}` : "—"}</td>
                <td>{d.stats?.targets ? Object.keys(d.stats.targets).length : "—"}</td>
                <td className="font-mono text-[11px]">{d.s3_uri ?? "—"}</td><td>{fmt.date(d.created_at)}</td>
                <td>{d.status === "ready" && <button className="btn" onClick={() => download(d.id)}>Download</button>}</td></tr>))}</tbody></table>)}
        </Query>
      </Card>
      {can.write(user) && (
        <Card title="Freeze a new version">
          <form onSubmit={(e) => { e.preventDefault(); create.mutate(); }} className="space-y-3">
            <div className="flex flex-wrap gap-2">{(exps.data?.items ?? []).filter((e) => e.done_runs > 0).map((e) => (
              <label key={e.id} className="tag cursor-pointer"><input type="checkbox" className="mr-1" checked={sel.includes(e.id)} onChange={(ev) => setSel(ev.target.checked ? [...sel, e.id] : sel.filter((x) => x !== e.id))} />{e.name} ({e.done_runs} runs)</label>))}</div>
            <div className="flex items-end gap-3"><div><label className="label">Version name (optional)</label><input className="input" value={version} onChange={(e) => setVersion(e.target.value)} pattern="^[a-zA-Z0-9._\-]{1,40}$" /></div>
              <button className="btn btn-primary" disabled={!sel.length || create.isPending}>Build dataset</button></div>
          </form>
        </Card>
      )}
    </div>
  );
}
