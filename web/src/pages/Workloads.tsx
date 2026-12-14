import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Boxes, Fingerprint, Network, Plus, ScanLine, Zap } from "lucide-react";
import { api, can } from "../api/client";
import type { Workload } from "../api/types";
import { Card, Chart, Drawer, Empty, PageHeader, Query, Segmented, fmt, mix, tooltip, useToast } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

const SENS = [["sens_cpu", "CPU"], ["sens_membw", "Memory BW"], ["sens_cache", "Cache"], ["sens_io", "Disk I/O"]] as const;
const USAGE = [["cpu_cores", "CPU cores", 1], ["mem_mb", "Memory MB", 0], ["psi_cpu", "PSI cpu", 3], ["psi_mem", "PSI mem", 3], ["psi_io", "PSI io", 3], ["solo_p99_ms", "Solo P99 ms", 2]] as const;

function SensBars({ f }: { f: Record<string, number> }) {
  return (
    <div className="flex items-end gap-1" title={SENS.map(([k, l]) => `${l}: +${fmt.pct(f[k] ?? 0, 0)}`).join("\n")}>
      {SENS.map(([k], i) => {
        const v = Math.min(1, (f[k] ?? 0) / 1.2);
        return <span key={k} className="w-2.5 rounded-sm" style={{ height: 4 + v * 26, background: ["#5b5bd6", "#14b8a6", "#f59e0b", "#ec4899"][i], opacity: 0.85 }} />;
      })}
    </div>
  );
}

function CallGraph({ graph }: { graph: { nodes: { name: string; cpu_cores: number; latency_share: number }[]; edges: [string, string][] } }) {
  const maxCpu = Math.max(...graph.nodes.map((n) => n.cpu_cores), 0.01);
  return (
    <Chart height={340} option={(p) => ({
      tooltip: { ...tooltip(p), formatter: (q: any) => q.dataType === "node" ? `${q.data.name}<br/>cpu ${q.data.cpu.toFixed(3)} cores<br/>latency share ${fmt.pct(q.data.share)}` : `${q.data.source} → ${q.data.target}` },
      series: [{
        type: "graph", layout: "force", roam: true, draggable: true, force: { repulsion: 220, edgeLength: [60, 110], gravity: 0.08 },
        label: { show: true, position: "bottom", color: p.muted, fontSize: 10.5 },
        edgeSymbol: ["none", "arrow"], edgeSymbolSize: 7, lineStyle: { color: p.faint, opacity: 0.7, width: 1.2, curveness: 0.12 },
        emphasis: { focus: "adjacency", lineStyle: { width: 2.5 } },
        data: graph.nodes.map((n) => ({ name: n.name, cpu: n.cpu_cores, share: n.latency_share, symbolSize: 14 + 30 * Math.sqrt(n.cpu_cores / maxCpu),
          itemStyle: { color: mix("#42a5f5", "#8b5cf6", n.latency_share * 3), borderColor: p.panel, borderWidth: 2 } })),
        links: graph.edges.map(([s, t]) => ({ source: s, target: t })),
      }],
    })} />
  );
}

function Detail({ w }: { w: Workload }) {
  const f = w.fingerprint?.features ?? {};
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2">
        <span className={`tag ${w.kind === "target" ? "tag-info" : "tag-warn"}`}>{w.kind === "target" ? "latency-sensitive target" : "neighbour / stressor"}</span>
        {w.image && <span className="tag font-mono">{w.image}</span>}
        {w.slo_p99_ms && <span className="tag">SLO P99 {w.slo_p99_ms} ms</span>}
      </div>
      {w.description && <p className="text-muted">{w.description}</p>}
      {!w.fingerprint ? <Empty title="Not probed yet">Run the probe to measure this workload alone and under four micro-stressors.</Empty> : (<>
        {w.kind === "target" && (
          <div>
            <div className="label">Sensitivity profile (extra P99 under each micro-stressor)</div>
            <Chart height={260} option={(p) => ({
              tooltip: { ...tooltip(p) },
              radar: { indicator: SENS.map(([, l]) => ({ name: l, max: Math.max(0.05, ...SENS.map(([k]) => f[k] ?? 0)) * 1.15 })), radius: "68%",
                axisName: { color: p.muted, fontSize: 11 }, splitLine: { lineStyle: { color: p.line } }, splitArea: { areaStyle: { color: [p.panel, p.panel2] } }, axisLine: { lineStyle: { color: p.line } } },
              series: [{ type: "radar", data: [{ value: SENS.map(([k]) => f[k] ?? 0), name: w.name, areaStyle: { color: p.accent, opacity: 0.22 }, lineStyle: { color: p.accent, width: 2 }, itemStyle: { color: p.accent } }] }],
            })} />
          </div>
        )}
        <div className="grid grid-cols-3 gap-2">
          {USAGE.map(([k, l, d]) => <div key={k} className="card-flat !p-3"><div className="text-[11.5px] text-muted">{l}</div><div className="text-[16px] font-semibold">{f[k] == null ? "—" : fmt.n(f[k], d)}</div></div>)}
        </div>
        {w.fingerprint.graph && (
          <div>
            <div className="label flex items-center gap-1.5"><Network size={13} />Service call graph · size = CPU, colour = share of request latency (drag to rearrange)</div>
            <div className="rounded-xl border border-line-2"><CallGraph graph={w.fingerprint.graph} /></div>
          </div>
        )}
        <div className="text-[12px] text-faint">Probed {fmt.date(w.fingerprint.collected_at)} on {w.fingerprint.node ?? "—"} · backend {w.fingerprint.backend}</div>
      </>)}
    </div>
  );
}

export default function Workloads() {
  const user = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["workloads"], queryFn: () => api.get<Workload[]>("/workloads") });
  const [kind, setKind] = useState<"all" | "target" | "neighbour">("all");
  const [open, setOpen] = useState<Workload | null>(null);
  const [form, setForm] = useState({ name: "", kind: "target", image: "", slo: "" });
  const [showForm, setShowForm] = useState(false);
  const probe = useMutation({
    mutationFn: (id: string) => api.post(`/workloads/${id}/probe`),
    onSuccess: () => toast.ok("Probe queued: solo run plus four micro-stressors"), onError: toast.err,
  });
  const probeAll = useMutation({
    mutationFn: () => api.post<{ jobs: string[] }>("/workloads/probe-all"),
    onSuccess: (r) => toast.ok(r.jobs.length ? `${r.jobs.length} probes queued` : "Every workload already has a fingerprint"), onError: toast.err,
  });
  const create = useMutation({
    mutationFn: () => api.post("/workloads", { name: form.name, kind: form.kind, image: form.image || null, slo_p99_ms: form.slo ? Number(form.slo) : null }),
    onSuccess: () => { toast.ok("Workload registered"); setForm({ name: "", kind: "target", image: "", slo: "" }); setShowForm(false); qc.invalidateQueries({ queryKey: ["workloads"] }); },
    onError: toast.err,
  });
  const all = q.data ?? [];
  const targets = all.filter((w) => w.kind === "target" && w.fingerprint);
  const current = open ? all.find((w) => w.id === open.id) ?? open : null;

  return (
    <div className="space-y-5">
      {toast.node}
      <PageHeader title="Workloads and fingerprints" icon={<Fingerprint size={20} />}
        subtitle="A fingerprint is measured once per workload: its usage alone and, for targets, the slowdown under four short micro-stressors. New tenants need only this probe, not retraining."
        actions={can.write(user) && <>
          <button className="btn" onClick={() => setShowForm((s) => !s)}><Plus size={15} />Register</button>
          <button className="btn btn-primary" onClick={() => probeAll.mutate()} disabled={probeAll.isPending}><ScanLine size={15} />Probe all without fingerprint</button>
        </>} />

      {showForm && can.write(user) && (
        <Card title="Register a workload" icon={<Plus size={17} />}>
          <form className="grid grid-cols-5 gap-3 max-md:grid-cols-1" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
            <div><label className="label">Name (a-z, 0-9, -, optional @intensity)</label><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required pattern="^[a-z0-9][a-z0-9\-]{0,60}(@[0-9]{1,2})?$" /></div>
            <div><label className="label">Kind</label><select className="input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}><option value="target">target</option><option value="neighbour">neighbour</option></select></div>
            <div><label className="label">Image</label><input className="input" value={form.image} onChange={(e) => setForm({ ...form, image: e.target.value })} /></div>
            <div><label className="label">P99 SLO (ms)</label><input className="input" type="number" min="0" step="0.1" value={form.slo} onChange={(e) => setForm({ ...form, slo: e.target.value })} /></div>
            <div className="flex items-end"><button className="btn btn-primary w-full" disabled={create.isPending}>Register</button></div>
          </form>
          <p className="mt-2 text-[12px] text-muted">On the local simulation only workloads the simulator knows can be probed.</p>
        </Card>
      )}

      {targets.length > 0 && (
        <Card title="Sensitivity map" subtitle="Extra P99 latency each target suffers next to each micro-stressor. Bigger = more fragile on that resource." icon={<Zap size={17} />}>
          <Chart height={Math.max(200, targets.length * 30 + 60)} option={(p) => ({
            tooltip: { ...tooltip(p), trigger: "axis", axisPointer: { type: "shadow" }, valueFormatter: (v: number) => `+${(v * 100).toFixed(0)}%` },
            legend: { top: 0, right: 0, icon: "roundRect", itemWidth: 10, itemHeight: 10, textStyle: { color: p.muted, fontSize: 11 } },
            grid: { left: 120, right: 20, top: 30, bottom: 24 },
            xAxis: { type: "value", axisLabel: { color: p.muted, formatter: (v: number) => `+${Math.round(v * 100)}%` }, splitLine: { lineStyle: { color: p.line2 } } },
            yAxis: { type: "category", data: targets.map((t) => t.name), axisLabel: { color: p.ink }, axisLine: { lineStyle: { color: p.line } }, axisTick: { show: false } },
            color: ["#5b5bd6", "#14b8a6", "#f59e0b", "#ec4899"],
            series: SENS.map(([k, l]) => ({ name: l, type: "bar", barGap: "10%", barMaxWidth: 7, data: targets.map((t) => t.fingerprint!.features[k] ?? 0), itemStyle: { borderRadius: [0, 3, 3, 0] } })),
          })} />
        </Card>
      )}

      <Card title="Catalogue" icon={<Boxes size={17} />} right={<Segmented value={kind} onChange={setKind} options={[["all", "All"], ["target", "Targets"], ["neighbour", "Neighbours"]]} />}>
        <Query q={q}>{(rows) => (
          <div className="overflow-x-auto"><table className="tbl">
            <thead><tr><th>Workload</th><th>Kind</th><th>Sensitivity</th><th>CPU cores</th><th>Memory MB</th><th>PSI cpu</th><th>Solo P99</th><th>Probed</th><th /></tr></thead>
            <tbody>{rows.filter((w) => kind === "all" || w.kind === kind).map((w) => {
              const f = w.fingerprint?.features ?? {};
              return (
                <tr key={w.id} className="cursor-pointer" onClick={() => setOpen(w)}>
                  <td><div className="font-medium">{w.name}</div>{w.description && <div className="max-w-[280px] truncate text-[11.5px] text-muted">{w.description}</div>}</td>
                  <td><span className={`tag ${w.kind === "target" ? "tag-info" : "tag-warn"}`}>{w.kind}</span>{w.fingerprint?.graph && <span className="tag tag-accent ml-1"><Network size={11} />graph</span>}</td>
                  <td>{w.kind === "target" && w.fingerprint ? <SensBars f={f} /> : <span className="text-faint">—</span>}</td>
                  <td>{f.cpu_cores == null ? "—" : fmt.n(f.cpu_cores, 2)}</td>
                  <td>{f.mem_mb == null ? "—" : fmt.n(f.mem_mb, 0)}</td>
                  <td>{f.psi_cpu == null ? "—" : fmt.pct(f.psi_cpu, 1)}</td>
                  <td>{f.solo_p99_ms == null ? "—" : fmt.ms(f.solo_p99_ms)}</td>
                  <td>{w.fingerprint ? <span className="text-muted">{fmt.ago(w.fingerprint.collected_at)}</span> : <span className="tag tag-warn">missing</span>}</td>
                  <td onClick={(e) => e.stopPropagation()}>{can.write(user) && <button className="btn btn-sm" onClick={() => probe.mutate(w.id)}><ScanLine size={13} />Probe</button>}</td>
                </tr>);
            })}</tbody>
          </table></div>)}
        </Query>
      </Card>

      <Drawer open={!!current} onClose={() => setOpen(null)} title={current?.name} width={680}>
        {current && <Detail w={current} />}
      </Drawer>
    </div>
  );
}
