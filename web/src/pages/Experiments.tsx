import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleStop, Clock, FlaskConical, Pause, Play, Plus, Server } from "lucide-react";
import { api, can } from "../api/client";
import type { Experiment, NodeView, Page, Workload } from "../api/types";
import { Card, Empty, PageHeader, Query, StatusTag, fmt, useConfirm, useToast } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

const PRESET_MIXES = [
  ["stress-cpu@1"], ["stress-cache@1"], ["stress-cache@2"], ["stress-stream@1"], ["stress-stream@2"], ["stress-hdd@1"],
  ["numpy-batch@1"], ["stress-vm@1", "stress-cpu@1"], ["stress-cache@1", "numpy-batch@1"], ["net-iperf@1"],
];

function ProgressRing({ e }: { e: Experiment }) {
  const size = 74, r = 30, c = 2 * Math.PI * r;
  const total = Math.max(e.planned_runs, 1);
  const done = e.done_runs / total, failed = e.failed_runs / total;
  const color = e.status === "failed" || e.status === "cancelled" ? "var(--bad)" : e.status === "done" ? "var(--good)" : "var(--accent)";
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="shrink-0">
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--line)" strokeWidth={7} />
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={7} strokeLinecap="round" strokeDasharray={`${c * done} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} style={{ transition: "stroke-dasharray .6s" }} />
      {failed > 0 && <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--bad)" strokeWidth={7} strokeDasharray={`${c * failed} ${c}`} transform={`rotate(${-90 + done * 360} ${size / 2} ${size / 2})`} />}
      <text x="50%" y="48%" textAnchor="middle" dominantBaseline="middle" fontSize={15} fontWeight={600} fill="var(--ink)">{Math.round(done * 100)}%</text>
      <text x="50%" y="66%" textAnchor="middle" dominantBaseline="middle" fontSize={9.5} fill="var(--muted)">{e.done_runs}/{e.planned_runs}</text>
    </svg>
  );
}

export default function Experiments() {
  const user = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const exps = useQuery({ queryKey: ["experiments"], queryFn: () => api.get<Page<Experiment>>("/experiments?limit=100") });
  const wls = useQuery({ queryKey: ["workloads"], queryFn: () => api.get<Workload[]>("/workloads") });
  const nodes = useQuery({ queryKey: ["nodes"], queryFn: () => api.get<{ nodes: NodeView[] }>("/cluster/nodes") });
  const targets = (wls.data ?? []).filter((w) => w.kind === "target").map((w) => w.name);
  const nbNames = new Set((wls.data ?? []).filter((w) => w.kind === "neighbour").map((w) => w.name));
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("campaign-1");
  const [sel, setSel] = useState<string[]>([]);
  const [mixes, setMixes] = useState<number[]>(PRESET_MIXES.map((_, i) => i));
  const [custom, setCustom] = useState("");
  const [lfs, setLfs] = useState("0.3, 0.6, 0.85");
  const [nodeSel, setNodeSel] = useState<string[]>([]);
  const [repeats, setRepeats] = useState(2);
  const [duration, setDuration] = useState(60);
  const [backend, setBackend] = useState("sim");
  const chosenTargets = sel.length ? sel : targets;
  const chosenNodes = nodeSel.length ? nodeSel : (nodes.data?.nodes ?? []).map((n) => n.name);
  const allMixes = [...mixes.map((i) => PRESET_MIXES[i]), ...custom.split("\n").map((l) => l.split(/[ ,+]+/).filter(Boolean)).filter((m) => m.length)];
  const loadFracs = lfs.split(",").map((x) => Number(x.trim())).filter((x) => x > 0 && x <= 1);
  const planned = useMemo(() => chosenTargets.length * chosenNodes.length * loadFracs.length * (3 + allMixes.length * repeats),
    [chosenTargets.length, chosenNodes.length, loadFracs.length, allMixes.length, repeats]);
  const create = useMutation({
    mutationFn: () => api.post<Experiment>("/experiments", {
      name, backend, plan: { targets: chosenTargets, neighbour_mixes: allMixes, load_fracs: loadFracs, nodes: chosenNodes, repeats, solo_repeats: 3, duration_s: duration, seed: 7 },
    }),
    onSuccess: () => { toast.ok("Experiment created. Press Start to run it."); setShowForm(false); qc.invalidateQueries({ queryKey: ["experiments"] }); },
    onError: toast.err,
  });
  const act = useMutation({
    mutationFn: ({ id, action }: { id: string; action: string }) => api.post(`/experiments/${id}/${action}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["experiments"] }), onError: toast.err,
  });
  const unknown = allMixes.flat().filter((n) => !nbNames.has(n));
  const toggle = <T,>(arr: T[], v: T, on: boolean) => (on ? [...arr, v] : arr.filter((x) => x !== v));
  const hours = (planned * (duration + 60)) / 3600;

  return (
    <div className="space-y-5">
      {toast.node}{confirm.node}
      <PageHeader title="Experiments" icon={<FlaskConical size={20} />}
        subtitle="A campaign runs each target alone and next to each neighbour mix, on each node and load level, and records the measured P99 slowdown."
        actions={can.write(user) && <button className="btn btn-primary" onClick={() => setShowForm((s) => !s)}><Plus size={15} />New experiment</button>} />

      {showForm && can.write(user) && (
        <Card title="New experiment" icon={<Plus size={17} />}>
          <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
            <div className="grid grid-cols-4 gap-3 max-md:grid-cols-1">
              <div><label className="label">Name</label><input className="input" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} /></div>
              <div><label className="label">Backend</label><select className="input" value={backend} onChange={(e) => setBackend(e.target.value)}><option value="sim">Local simulation</option><option value="kubernetes">Kubernetes (AWS cluster)</option></select></div>
              <div><label className="label">Load fractions</label><input className="input" value={lfs} onChange={(e) => setLfs(e.target.value)} /></div>
              <div className="grid grid-cols-2 gap-2">
                <div><label className="label">Repeats</label><input className="input" type="number" min={1} max={10} value={repeats} onChange={(e) => setRepeats(Number(e.target.value))} /></div>
                <div><label className="label">Duration (s)</label><input className="input" type="number" min={10} max={900} value={duration} onChange={(e) => setDuration(Number(e.target.value))} /></div>
              </div>
            </div>
            <div><div className="label">Targets <span className="text-faint">(none selected = all {targets.length})</span></div>
              <div className="flex flex-wrap gap-2">{targets.map((t) => (
                <button type="button" key={t} className={`chip ${sel.includes(t) ? "chip-on" : ""}`} onClick={() => setSel(toggle(sel, t, !sel.includes(t)))}>{t}</button>))}</div></div>
            <div><div className="label">Nodes <span className="text-faint">(none selected = all)</span></div>
              <div className="flex flex-wrap gap-2">{(nodes.data?.nodes ?? []).map((n) => (
                <button type="button" key={n.name} className={`chip ${nodeSel.includes(n.name) ? "chip-on" : ""}`} onClick={() => setNodeSel(toggle(nodeSel, n.name, !nodeSel.includes(n.name)))}><Server size={12} />{n.name} · {n.instance_type}</button>))}</div></div>
            <div><div className="label">Neighbour mixes</div>
              <div className="flex flex-wrap gap-2">{PRESET_MIXES.map((m, i) => (
                <button type="button" key={i} className={`chip ${mixes.includes(i) ? "chip-on" : ""}`} onClick={() => setMixes(toggle(mixes, i, !mixes.includes(i)))}>{m.join(" + ")}</button>))}</div>
              <textarea className="input mt-2 h-16 font-mono" placeholder="extra mixes, one per line, e.g. stress-stream@2 + stress-cpu@1" value={custom} onChange={(e) => setCustom(e.target.value)} />
              {unknown.length > 0 && <div className="mt-1 text-bad">Unknown neighbours: {unknown.join(", ")}</div>}
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-panel-2 p-4">
              <div className="flex flex-wrap items-center gap-2 font-mono text-[12.5px] text-muted">
                <span className="tag tag-info">{chosenTargets.length} targets</span>×<span className="tag">{chosenNodes.length} nodes</span>×<span className="tag">{loadFracs.length} loads</span>×
                <span className="tag">(3 solo + {allMixes.length} mixes × {repeats})</span>=<span className="tag tag-accent text-[13px]">{planned} runs</span>
                <span className="flex items-center gap-1 text-faint"><Clock size={13} />≈ {hours < 1 ? `${Math.round(hours * 60)} min` : `${hours.toFixed(1)} h`} on a real cluster, seconds in simulation</span>
              </div>
              <button className="btn btn-primary" disabled={create.isPending || unknown.length > 0 || allMixes.length === 0}>Create experiment</button>
            </div>
          </form>
        </Card>
      )}

      <Query q={exps} empty={(p) => p.items.length === 0} emptyView={<Card><Empty title="No experiments yet" icon={<FlaskConical size={20} />}>Create a campaign to start measuring interference.</Empty></Card>}>{(p) => (
        <div className="grid grid-cols-2 gap-4 max-lg:grid-cols-1">
          {p.items.map((e) => (
            <div key={e.id} className="card animate-in flex gap-4">
              <ProgressRing e={e} />
              <div className="min-w-0 flex-1">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0"><div className="truncate text-[15px] font-semibold">{e.name}</div>
                    <div className="text-[12px] text-muted">{e.backend === "sim" ? "local simulation" : "kubernetes"} · created {fmt.ago(e.created_at)}</div></div>
                  <StatusTag s={e.status} />
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5 text-[11.5px]">
                  <span className="tag">{e.plan.targets.length} targets</span><span className="tag">{e.plan.neighbour_mixes.length} mixes</span>
                  <span className="tag">{e.plan.nodes.length} nodes</span><span className="tag">loads {e.plan.load_fracs.join(", ")}</span>
                  {e.failed_runs > 0 && <span className="tag tag-bad">{e.failed_runs} failed</span>}
                </div>
                {e.error && <div className="mt-2 text-[12px] text-bad">{e.error}</div>}
                {can.write(user) && (
                  <div className="mt-3 flex gap-2">
                    {["draft", "paused", "failed", "cancelled"].includes(e.status) && <button className="btn btn-sm btn-primary" onClick={() => act.mutate({ id: e.id, action: "start" })}><Play size={13} />{e.status === "draft" ? "Start" : "Resume"}</button>}
                    {["queued", "running"].includes(e.status) && <button className="btn btn-sm" onClick={() => act.mutate({ id: e.id, action: "pause" })}><Pause size={13} />Pause</button>}
                    {!["done", "cancelled"].includes(e.status) && <button className="btn btn-sm btn-danger" onClick={async () => { if (await confirm.ask(`Cancel ${e.name}? Finished runs are kept.`)) act.mutate({ id: e.id, action: "cancel" }); }}><CircleStop size={13} />Cancel</button>}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}</Query>
    </div>
  );
}
