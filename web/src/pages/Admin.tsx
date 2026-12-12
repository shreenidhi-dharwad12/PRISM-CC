import { useState } from "react";
import { Navigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, can, type User } from "../api/client";
import { Card, Query, fmt, useToast } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

export default function Admin() {
  const me = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const users = useQuery({ queryKey: ["users"], queryFn: () => api.get<User[]>("/users"), enabled: can.admin(me) });
  const audit = useQuery({ queryKey: ["audit"], queryFn: () => api.get<{ items: any[] }>("/audit?limit=100"), enabled: can.admin(me), refetchInterval: 15000 });
  const [form, setForm] = useState({ email: "", password: "", role: "viewer" });
  const create = useMutation({
    mutationFn: () => api.post("/users", form),
    onSuccess: () => { toast.ok("User created"); setForm({ email: "", password: "", role: "viewer" }); qc.invalidateQueries({ queryKey: ["users"] }); }, onError: toast.err,
  });
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: string; body: any }) => api.patch(`/users/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }), onError: toast.err,
  });
  if (!can.admin(me)) return <Navigate to="/" replace />;
  return (
    <div className="space-y-4">
      {toast.node}
      <h1 className="page">Administration</h1>
      <Card title="Users and roles">
        <Query q={users}>{(rows) => (
          <table className="tbl"><thead><tr><th>Email</th><th>Role</th><th>Active</th><th>Created</th></tr></thead>
            <tbody>{rows.map((u) => (
              <tr key={u.id}><td>{u.email}</td>
                <td><select className="input w-36" value={u.role} disabled={u.id === me?.id} onChange={(e) => patch.mutate({ id: u.id, body: { role: e.target.value } })}><option>viewer</option><option>researcher</option><option>admin</option></select></td>
                <td><input type="checkbox" checked={u.is_active} disabled={u.id === me?.id} onChange={(e) => patch.mutate({ id: u.id, body: { is_active: e.target.checked } })} /></td>
                <td>{fmt.date(u.created_at)}</td></tr>))}</tbody></table>)}
        </Query>
        <form className="mt-4 grid grid-cols-4 gap-3 max-md:grid-cols-1" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
          <input className="input" type="email" placeholder="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required />
          <input className="input" type="password" placeholder="password (min 10 characters)" minLength={10} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required />
          <select className="input" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}><option>viewer</option><option>researcher</option><option>admin</option></select>
          <button className="btn btn-primary" disabled={create.isPending}>Add user</button>
        </form>
      </Card>
      <Card title="Audit log" right="every create, update, activation and login">
        <Query q={audit} empty={(a) => a.items.length === 0}>{(a) => (
          <div className="max-h-[420px] overflow-y-auto"><table className="tbl"><thead><tr><th>Time</th><th>User</th><th>Action</th><th>Target</th><th>Detail</th></tr></thead>
            <tbody>{a.items.map((x) => <tr key={x.id}><td>{fmt.date(x.at)}</td><td>{x.user ?? "—"}</td><td>{x.action}</td><td>{x.target ?? "—"}</td><td className="font-mono text-[11px]">{Object.keys(x.detail || {}).length ? JSON.stringify(x.detail) : ""}</td></tr>)}</tbody></table></div>)}
        </Query>
      </Card>
    </div>
  );
}
