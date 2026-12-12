import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Decision, LeaderRow, NodeView, Page } from "../api/types";
import { AXIS, Bar, Card, Chart, Empty, Kpi, PALETTE, Query, StatusTag, fmt } from "../components/ui";

interface Overview {
  active_model: { family: string; name: string; version: number } | null;
  decisions_last_hour: number; mean_predicted_slowdown: number | null; fallback_rate: number | null;
  extender_p95_ms: number | null; interval_coverage: number | null; outcomes_measured: number;
  last_ab: any; counts: Record<string, number>;
}

function usePressureHistory(nodes?: NodeView[]) {
  const [hist, setHist] = useState<Record<string, [number, number][]>>({});
  const last = useRef(0);
  useEffect(() => {
    if (!nodes || Date.now() - last.current < 4000) return;
    last.current = Date.now();
    setHist((h) => {
      const out = { ...h };
      for (const n of nodes) out[n.name] = [...(out[n.name] ?? []), [Date.now(), n.signals.psi_cpu * 100] as [number, number]].slice(-120);
      return out;
    });
  }, [nodes]);
  return hist;
}

export default function Overview() {
  const ov = useQuery({ queryKey: ["overview"], queryFn: () => api.get<Overview>("/overview"), refetchInterval: 15000 });
  const nodes = useQuery({ queryKey: ["nodes"], queryFn: () => api.get<{ simulated: boolean; nodes: NodeView[] }>("/cluster/nodes"), refetchInterval: 10000 });
  const decs = useQuery({ queryKey: ["decisions", "recent"], queryFn: () => api.get<Page<Decision>>("/decisions?limit=8") });
  const lb = useQuery({ queryKey: ["leaderboard", "loao"], queryFn: () => api.get<{ items: LeaderRow[] }>("/evaluations/leaderboard?protocol=loao") });
  const hist = usePressureHistory(nodes.data?.nodes);
  const d = ov.data;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="page">Overview</h1>
        {nodes.data?.simulated && <span className="tag tag-warn">Cluster: local simulation</span>}
      </div>
      <div className="grid grid-cols-4 gap-3 max-lg:grid-cols-2 max-sm:grid-cols-1">
        <Kpi label="Predicted P99 slowdown of placed pods (1 h)" value={fmt.x(d?.mean_predicted_slowdown)} sub={d?.active_model ? `model ${d.active_model.family} v${d.active_model.version}` : "no active model"} />
        <Kpi label="Scheduling decisions (1 h)" value={d?.decisions_last_hour ?? "—"} sub={`extender p95 ${fmt.ms(d?.extender_p95_ms)}`} />
        <Kpi label="Fallback rate (neutral scores)" value={fmt.pct(d?.fallback_rate)} sub="fail-open: scheduling never blocked" />
        <Kpi label="Interval coverage (90% target)" value={fmt.pct(d?.interval_coverage)} sub={`on ${d?.outcomes_measured ?? 0} measured placements`} />
      </div>
      <div className="grid grid-cols-2 gap-3 max-lg:grid-cols-1">
        <Card title="Node pressure (CPU PSI, %)" right="since this page opened">
          {Object.keys(hist).length === 0 ? <Empty>Waiting for node signals…</Empty> : (
            <Chart option={{
              color: PALETTE, grid: { left: 40, right: 10, top: 30, bottom: 30 }, tooltip: { trigger: "axis" },
              legend: { top: 0, right: 0, textStyle: { fontSize: 11 } },
              xAxis: { type: "time", min: "dataMin", max: "dataMax", ...AXIS }, yAxis: { type: "value", min: 0, max: 100, ...AXIS },
              series: Object.entries(hist).map(([n, pts]) => ({ name: n, type: "line", showSymbol: pts.length < 5, data: pts, smooth: true })),
            }} />
          )}
        </Card>
        <Card title="Latest scheduling decisions" right={<Link className="text-accent" to="/decisions">all decisions</Link>}>
          <Query q={decs} empty={(p) => p.items.length === 0}>{(p) => (
            <table className="tbl"><thead><tr><th>Time</th><th>Pod</th><th>Candidate scores (0-10)</th><th>Chosen</th><th /></tr></thead>
              <tbody>{p.items.map((x) => (
                <tr key={x.id}><td>{fmt.time(x.at)}</td><td>{x.pod_name}</td>
                  <td>{x.candidates.map((c) => `${c.node} ${c.score}`).join(" · ") || "—"}</td>
                  <td>{x.chosen_node ?? "—"}</td><td><StatusTag s={x.fallback ? "fallback" : "scored"} /></td></tr>))}
              </tbody></table>)}
          </Query>
        </Card>
      </div>
      <Card title="Model leaderboard" right="leave-one-application-out (unseen tenants)">
        <Query q={lb} empty={(p) => p.items.length === 0}>{(p) => (
          <table className="tbl"><thead><tr><th>Model</th><th>MAE</th><th>Spearman</th><th>Pairwise placement accuracy</th><th>90% coverage</th><th /></tr></thead>
            <tbody>{p.items.map((r) => (
              <tr key={r.model_id}><td>{r.family} · {r.name} v{r.version}</td><td>{fmt.n(r.mae)}</td><td>{fmt.n(r.spearman, 2)}</td>
                <td className="flex items-center gap-2"><Bar value={r.pairwise_acc} /> {fmt.pct(r.pairwise_acc)}</td><td>{fmt.pct(r.coverage_90)}</td>
                <td>{r.is_active && <StatusTag s="active" />}</td></tr>))}
            </tbody></table>)}
        </Query>
      </Card>
      {d?.last_ab && (
        <Card title={`Last online A/B test: ${d.last_ab.name}`} right={<Link className="text-accent" to="/evaluation">details</Link>}>
          <div className="grid grid-cols-4 gap-3 max-md:grid-cols-2">
            <div><div className="label">Default scheduler, mean slowdown</div><div className="text-[18px] font-bold">{fmt.x(d.last_ab.default?.mean)}</div></div>
            <div><div className="label">Ours, mean slowdown</div><div className="text-[18px] font-bold">{fmt.x(d.last_ab.nn?.mean)}</div></div>
            <div><div className="label">Improvement (mean / p95)</div><div className="text-[18px] font-bold">{d.last_ab.mean_improvement_pct?.toFixed(1)}% / {d.last_ab.p95_improvement_pct?.toFixed(1)}%</div></div>
            <div><div className="label">Wilcoxon p-value</div><div className="text-[18px] font-bold">{d.last_ab.wilcoxon_p == null ? "—" : d.last_ab.wilcoxon_p.toExponential(2)}</div></div>
          </div>
        </Card>
      )}
    </div>
  );
}
