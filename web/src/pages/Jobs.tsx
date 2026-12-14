import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ListChecks } from "lucide-react";
import { api } from "../api/client";
import type { Job, Page } from "../api/types";
import { Card, Chart, Empty, PageHeader, Query, Segmented, StatusTag, fmt, tooltip } from "../components/ui";

const STATUS_COLORS: Record<string, string> = { done: "#1fa971", running: "#3b82f6", queued: "#94a3b8", failed: "#e4572e", cancelled: "#b45309" };

export default function Jobs() {
  const q = useQuery({ queryKey: ["jobs"], queryFn: () => api.get<Page<Job>>("/jobs?limit=200"), refetchInterval: 5000 });
  const [status, setStatus] = useState<"all" | "running" | "queued" | "failed" | "done">("all");
  const items = q.data?.items ?? [];
  const kinds = Array.from(new Set(items.map((j) => j.kind)));
  const statuses = ["done", "running", "queued", "failed", "cancelled"].filter((s) => items.some((j) => j.status === s));
  const dur = (j: Job) => (j.started_at && j.finished_at ? (new Date(j.finished_at).getTime() - new Date(j.started_at).getTime()) / 1000 : null);
  return (
    <div className="space-y-5">
      <PageHeader title="Background jobs" icon={<ListChecks size={20} />}
        subtitle="Probes, experiments, dataset builds, training and A/B tests run on the worker pool (or as Kubernetes Jobs). Workers claim jobs with SKIP LOCKED, send heartbeats, and infrastructure errors are retried." />
      {items.length > 0 && (
        <Card title="Jobs by kind and status" subtitle={`last ${items.length} jobs`}>
          <Chart height={Math.max(140, kinds.length * 34 + 50)} option={(p) => ({
            tooltip: { ...tooltip(p), trigger: "axis", axisPointer: { type: "shadow" } },
            legend: { top: 0, right: 0, itemWidth: 10, itemHeight: 10, textStyle: { color: p.muted, fontSize: 11 } },
            grid: { left: 110, right: 20, top: 30, bottom: 20 },
            xAxis: { type: "value", axisLabel: { color: p.muted }, splitLine: { lineStyle: { color: p.line2 } } },
            yAxis: { type: "category", data: kinds, axisLabel: { color: p.ink }, axisLine: { lineStyle: { color: p.line } }, axisTick: { show: false } },
            series: statuses.map((s) => ({ name: s, type: "bar", stack: "s", barWidth: 16, data: kinds.map((k) => items.filter((j) => j.kind === k && j.status === s).length), itemStyle: { color: STATUS_COLORS[s] } })),
          })} />
        </Card>
      )}
      <Card title="Queue" right={<Segmented value={status} onChange={setStatus} options={[["all", "All"], ["running", "Running"], ["queued", "Queued"], ["failed", "Failed"], ["done", "Done"]]} />}>
        <Query q={q} empty={(p) => p.items.length === 0} emptyView={<Empty title="No jobs yet" />}>{(p) => (
          <div className="overflow-x-auto"><table className="tbl"><thead><tr><th>Created</th><th>Kind</th><th>Status</th><th>Attempts</th><th>Duration</th><th>Result / error</th></tr></thead>
            <tbody>{p.items.filter((j) => status === "all" || j.status === status).map((j) => (
              <tr key={j.id}><td className="text-muted">{fmt.date(j.created_at)}</td><td><span className="tag">{j.kind}</span></td><td><StatusTag s={j.status} /></td><td>{j.attempts}</td>
                <td>{dur(j) == null ? "—" : `${dur(j)!.toFixed(1)} s`}</td>
                <td className={`max-w-[460px] truncate font-mono text-[11px] ${j.error ? "text-bad" : "text-muted"}`} title={j.error ?? JSON.stringify(j.result)}>{j.error ? j.error.split("\n")[0] : j.result ? JSON.stringify(j.result) : ""}</td></tr>))}</tbody></table></div>)}
        </Query>
      </Card>
    </div>
  );
}
