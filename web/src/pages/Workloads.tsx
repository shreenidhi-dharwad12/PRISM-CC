import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, can } from "../api/client";
import type { Workload } from "../api/types";
import { Card, Query, fmt, useToast } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

const FP_COLS = ["cpu_cores", "mem_mb", "psi_cpu", "psi_mem", "psi_io", "sens_cpu", "sens_membw", "sens_cache", "sens_io", "solo_p99_ms"];

export default function Workloads() {
  const user = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["workloads"], queryFn: () => api.get<Workload[]>("/workloads") });
  const [form, setForm] = useState({ name: "", kind: "target", image: "", slo: "" });
  const probe = useMutation({
    mutationFn: (id: string) => api.post(`/workloads/${id}/probe`),
    onSuccess: () => toast.ok("Probe queued: solo run plus four micro-stressors"),
    onError: toast.err,
  });
  const probeAll = useMutation({
    mutationFn: () => api.post<{ jobs: string[] }>("/workloads/probe-all"),
    onSuccess: (r) => toast.ok(`${r.jobs.length} probes queued`), onError: toast.err,
  });
  const create = useMutation({
    mutationFn: () => api.post("/workloads", { name: form.name, kind: form.kind, image: form.image || null, slo_p99_ms: form.slo ? Number(form.slo) : null }),
    onSuccess: () => { toast.ok("Workload registered"); setForm({ name: "", kind: "target", image: "", slo: "" }); qc.invalidateQueries({ queryKey: ["workloads"] }); },
    onError: toast.err,
  });
  return (
    <div className="space-y-4">
      {toast.node}
      <div className="flex items-center justify-between">
        <h1 className="page">Workloads and fingerprints</h1>
        {can.write(user) && <button className="btn btn-primary" onClick={() => probeAll.mutate()} disabled={probeAll.isPending}>Probe all without fingerprint</button>}
      </div>
      <p className="text-muted">A fingerprint is measured once per workload: its usage when running alone, and for targets the slowdown under four short micro-stressors (CPU, memory bandwidth, cache, disk). New tenants only need this probe, not retraining.</p>
      <Card title="Catalogue">
        <Query q={q}>{(rows) => (
          <div className="overflow-x-auto"><table className="tbl">
            <thead><tr><th>Name</th><th>Kind</th>{FP_COLS.map((c) => <th key={c}>{c}</th>)}<th>Probed</th><th /></tr></thead>
            <tbody>{rows.map((w) => (
              <tr key={w.id}>
                <td className="font-medium" title={w.description ?? ""}>{w.name}{w.fingerprint?.graph && <span className="tag tag-info ml-1">graph</span>}</td>
                <td>{w.kind}</td>
                {FP_COLS.map((c) => <td key={c}>{w.fingerprint && w.fingerprint.features[c] != null ? fmt.n(w.fingerprint.features[c], c === "mem_mb" || c === "solo_p99_ms" ? 1 : 3) : "—"}</td>)}
                <td>{w.fingerprint ? fmt.date(w.fingerprint.collected_at) : <span className="tag tag-warn">missing</span>}</td>
                <td>{can.write(user) && <button className="btn" onClick={() => probe.mutate(w.id)}>Probe</button>}</td>
              </tr>))}</tbody>
          </table></div>)}
        </Query>
      </Card>
      {can.write(user) && (
        <Card title="Register a workload">
          <form className="grid grid-cols-5 gap-3 max-md:grid-cols-1" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
            <div><label className="label">Name (a-z, 0-9, -, optional @intensity)</label><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required pattern="^[a-z0-9][a-z0-9\-]{0,60}(@[0-9]{1,2})?$" /></div>
            <div><label className="label">Kind</label><select className="input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}><option value="target">target</option><option value="neighbour">neighbour</option></select></div>
            <div><label className="label">Image</label><input className="input" value={form.image} onChange={(e) => setForm({ ...form, image: e.target.value })} /></div>
            <div><label className="label">P99 SLO (ms)</label><input className="input" type="number" min="0" step="0.1" value={form.slo} onChange={(e) => setForm({ ...form, slo: e.target.value })} /></div>
            <div className="flex items-end"><button className="btn btn-primary" disabled={create.isPending}>Register</button></div>
          </form>
          <p className="mt-2 text-muted">In the local simulation only workloads known to the simulator can be probed.</p>
        </Card>
      )}
    </div>
  );
}
