import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Job, Page } from "../api/types";
import { Card, Query, StatusTag, fmt } from "../components/ui";

export default function Jobs() {
  const q = useQuery({ queryKey: ["jobs"], queryFn: () => api.get<Page<Job>>("/jobs?limit=100"), refetchInterval: 5000 });
  return (
    <div className="space-y-4">
      <h1 className="page">Background jobs</h1>
      <p className="text-muted">Probes, experiments, dataset builds, training and A/B tests run on the worker pool (or as Kubernetes Jobs). Failed infrastructure errors are retried automatically.</p>
      <Card title="Queue">
        <Query q={q} empty={(p) => p.items.length === 0}>{(p) => (
          <div className="overflow-x-auto"><table className="tbl"><thead><tr><th>Created</th><th>Kind</th><th>Status</th><th>Attempts</th><th>Started</th><th>Finished</th><th>Result / error</th></tr></thead>
            <tbody>{p.items.map((j) => (
              <tr key={j.id}><td>{fmt.date(j.created_at)}</td><td>{j.kind}</td><td><StatusTag s={j.status} /></td><td>{j.attempts}</td><td>{fmt.time(j.started_at)}</td><td>{fmt.time(j.finished_at)}</td>
                <td className="max-w-[420px] truncate font-mono text-[11px]" title={j.error ?? JSON.stringify(j.result)}>{j.error ? j.error.split("\n")[0] : JSON.stringify(j.result)}</td></tr>))}</tbody></table></div>)}
        </Query>
      </Card>
    </div>
  );
}
