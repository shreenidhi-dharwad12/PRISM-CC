import { useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Decision, Page } from "../api/types";
import { Card, ErrorBox, Loading, StatusTag, fmt } from "../components/ui";

export default function Decisions() {
  const q = useInfiniteQuery({
    queryKey: ["decisions", "all"], initialPageParam: "",
    queryFn: ({ pageParam }) => api.get<Page<Decision>>(`/decisions?limit=50${pageParam ? `&cursor=${pageParam}` : ""}`),
    getNextPageParam: (p) => p.next_cursor ?? undefined,
  });
  const [open, setOpen] = useState<Decision | null>(null);
  const rows = q.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <div className="space-y-4">
      <h1 className="page">Scheduling decisions</h1>
      <div className="grid grid-cols-3 gap-3 max-lg:grid-cols-1">
        <Card title="Live feed" right="pushed over WebSocket" className="col-span-2 max-lg:col-span-1">
          {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : rows.length === 0 ? <div className="py-6 text-center text-muted">No decisions yet. Submit a pod on the Live scheduler page.</div> : (
            <div className="overflow-x-auto"><table className="tbl">
              <thead><tr><th>Time</th><th>Pod</th><th>Workload</th><th>Chosen</th><th>Pred. own upper</th><th>Measured</th><th>Latency</th><th /></tr></thead>
              <tbody>{rows.map((d) => {
                const c = d.candidates.find((x) => x.node === d.chosen_node);
                return (
                  <tr key={d.id} className="cursor-pointer hover:bg-[#f6f8fa]" onClick={() => setOpen(d)}>
                    <td>{fmt.time(d.at)}</td><td>{d.pod_name}</td><td>{d.workload}</td><td>{d.chosen_node ?? "—"}</td><td>{fmt.x(c?.upper)}</td>
                    <td>{d.outcome ? fmt.x(d.outcome.observed_slowdown) : "—"}</td><td>{fmt.ms(d.latency_ms)}</td><td><StatusTag s={d.fallback ? "fallback" : "scored"} /></td></tr>);
              })}</tbody></table>
              {q.hasNextPage && <button className="btn mt-3" onClick={() => q.fetchNextPage()}>Load more</button>}</div>)}
        </Card>
        <Card title="Decision detail">
          {!open ? <div className="text-muted">Select a decision.</div> : (
            <div className="space-y-2">
              <div><span className="label inline">Pod</span> {open.pod_name} ({open.workload})</div>
              <div><span className="label inline">Model</span> {open.model_id ?? "—"}</div>
              {open.reason && <div className="text-warn">{open.reason}</div>}
              <table className="tbl"><thead><tr><th>Node</th><th>Own mean</th><th>Own upper</th><th>Harm</th><th>Score</th><th>Pods</th></tr></thead>
                <tbody>{open.candidates.map((c) => <tr key={c.node} className={c.node === open.chosen_node ? "font-bold" : ""}><td>{c.node}</td><td>{fmt.x(c.mean)}</td><td>{fmt.x(c.upper)}</td><td>{c.harm != null ? `+${c.harm.toFixed(3)}` : "—"}</td><td>{c.score}</td><td>{c.neighbours ?? "—"}</td></tr>)}</tbody></table>
              {open.outcome && <div className="rounded bg-[#f6f8fa] p-2">Measured after placement: P99 {fmt.ms(open.outcome.observed_p99_ms)}, slowdown {fmt.x(open.outcome.observed_slowdown)}
                {open.outcome.predicted_upper != null && (open.outcome.observed_slowdown <= open.outcome.predicted_upper ? <span className="tag tag-ok ml-2">within bound</span> : <span className="tag tag-bad ml-2">above bound</span>)}</div>}
            </div>)}
        </Card>
      </div>
    </div>
  );
}
