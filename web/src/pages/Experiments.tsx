import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, can } from "../api/client";
import type { Experiment, NodeView, Page, Workload } from "../api/types";
import { Bar, Card, Query, StatusTag, fmt, useToast } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

const PRESET_MIXES = [
  ["stress-cpu@1"], ["stress-cache@1"], ["stress-cache@2"], ["stress-stream@1"], ["stress-stream@2"], ["stress-hdd@1"],
  ["numpy-batch@1"], ["stress-vm@1", "stress-cpu@1"], ["stress-cache@1", "numpy-batch@1"], ["net-iperf@1"],
];

export default function Experiments() {
  const user = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const exps = useQuery({ queryKey: ["experiments"], queryFn: () => api.get<Page<Experiment>>("/experiments?limit=100") });
  const wls = useQuery({ queryKey: ["workloads"], queryFn: () => api.get<Workload[]>("/workloads") });
  const nodes = useQuery({ queryKey: ["nodes"], queryFn: () => api.get<{ nodes: NodeView[] }>("/cluster/nodes") });
  const targets = (wls.data ?? []).filter((w) => w.kind === "target").map((w) => w.name);
  const nbNames = new Set((wls.data ?? []).filter((w) => w.kind === "neighbour").map((w) => w.name));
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
    onSuccess: () => { toast.ok("Experiment created"); qc.invalidateQueries({ queryKey: ["experiments"] }); },
    onError: toast.err,
  });
  const act = useMutation({
    mutationFn: ({ id, action }: { id: string; action: string }) => api.post(`/experiments/${id}/${action}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["experiments"] }), onError: toast.err,
  });
  const unknown = allMixes.flat().filter((n) => !nbNames.has(n));

  return (
    <div className="space-y-4">
      {toast.node}
      <h1 className="page">Experiments</h1>
      <Card title="Campaigns" right="progress updates live">
        <Query q={exps} empty={(p) => p.items.length === 0}>{(p) => (
          <div className="overflow-x-auto"><table className="tbl">
            <thead><tr><th>Name</th><th>Backend</th><th>Status</th><th>Progress</th><th>Failed</th><th>Created</th><th /></tr></thead>
            <tbody>{p.items.map((e) => (
              <tr key={e.id}>
                <td className="font-medium">{e.name}{e.error && <div className="text-bad text-[11px]">{e.error}</div>}</td>
                <td>{e.backend === "sim" ? "simulation" : "kubernetes"}</td>
                <td><StatusTag s={e.status} /></td>
                <td><div className="flex items-center gap-2"><Bar value={e.done_runs} max={Math.max(e.planned_runs, 1)} width={160} /> {e.done_runs}/{e.planned_runs}</div></td>
                <td>{e.failed_runs}</td><td>{fmt.date(e.created_at)}</td>
                <td className="space-x-1 whitespace-nowrap">{can.write(user) && <>
                  {["draft", "paused", "failed", "cancelled"].includes(e.status) && <button className="btn" onClick={() => act.mutate({ id: e.id, action: "start" })}>{e.status === "draft" ? "Start" : "Resume"}</button>}
                  {["queued", "running"].includes(e.status) && <button className="btn" onClick={() => act.mutate({ id: e.id, action: "pause" })}>Pause</button>}
                  {!["done", "cancelled"].includes(e.status) && <button className="btn btn-danger" onClick={() => act.mutate({ id: e.id, action: "cancel" })}>Cancel</button>}
                </>}</td>
              </tr>))}</tbody>
          </table></div>)}
        </Query>
      </Card>
      {can.write(user) && (
        <Card title="New experiment" right={`${planned} planned runs · about ${Math.round((planned * (duration + 60)) / 3600)} h on a real cluster`}>
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
            <div className="grid grid-cols-4 gap-3 max-md:grid-cols-1">
              <div><label className="label">Name</label><input className="input" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} /></div>
              <div><label className="label">Backend</label><select className="input" value={backend} onChange={(e) => setBackend(e.target.value)}><option value="sim">Local simulation</option><option value="kubernetes">Kubernetes (AWS cluster)</option></select></div>
              <div><label className="label">Load fractions</label><input className="input" value={lfs} onChange={(e) => setLfs(e.target.value)} /></div>
              <div className="grid grid-cols-2 gap-2">
                <div><label className="label">Repeats</label><input className="input" type="number" min={1} max={10} value={repeats} onChange={(e) => setRepeats(Number(e.target.value))} /></div>
                <div><label className="label">Duration (s)</label><input className="input" type="number" min={10} max={900} value={duration} onChange={(e) => setDuration(Number(e.target.value))} /></div>
              </div>
            </div>
            <div><label className="label">Targets (none selected = all)</label>
              <div className="flex flex-wrap gap-2">{targets.map((t) => (
                <label key={t} className="tag cursor-pointer"><input type="checkbox" className="mr-1" checked={sel.includes(t)} onChange={(e) => setSel(e.target.checked ? [...sel, t] : sel.filter((x) => x !== t))} />{t}</label>))}</div></div>
            <div><label className="label">Nodes (none selected = all)</label>
              <div className="flex flex-wrap gap-2">{(nodes.data?.nodes ?? []).map((n) => (
                <label key={n.name} className="tag cursor-pointer"><input type="checkbox" className="mr-1" checked={nodeSel.includes(n.name)} onChange={(e) => setNodeSel(e.target.checked ? [...nodeSel, n.name] : nodeSel.filter((x) => x !== n.name))} />{n.name} ({n.instance_type})</label>))}</div></div>
            <div><label className="label">Neighbour mixes</label>
              <div className="flex flex-wrap gap-2">{PRESET_MIXES.map((m, i) => (
                <label key={i} className="tag cursor-pointer"><input type="checkbox" className="mr-1" checked={mixes.includes(i)} onChange={(e) => setMixes(e.target.checked ? [...mixes, i] : mixes.filter((x) => x !== i))} />{m.join(" + ")}</label>))}</div>
              <textarea className="input mt-2 h-16 font-mono" placeholder="extra mixes, one per line, e.g. stress-stream@2 + stress-cpu@1" value={custom} onChange={(e) => setCustom(e.target.value)} />
              {unknown.length > 0 && <div className="text-bad">Unknown neighbours: {unknown.join(", ")}</div>}
            </div>
            <button className="btn btn-primary" disabled={create.isPending || unknown.length > 0 || allMixes.length === 0}>Create experiment</button>
          </form>
        </Card>
      )}
    </div>
  );
}
