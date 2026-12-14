import { useState } from "react";
import { Navigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ScrollText, ShieldCheck, UserPlus, Users } from "lucide-react";
import { api, can, type User } from "../api/client";
import { Card, PageHeader, Query, fmt, useToast } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

const ACTION_TONE = (a: string) => (a.includes("delete") || a.includes("fail") ? "tag-bad" : a.includes("login") ? "tag-info" : a.includes("activate") ? "tag-accent" : "");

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
    <div className="space-y-5">
      {toast.node}
      <PageHeader title="Administration" icon={<ShieldCheck size={20} />} subtitle="Accounts, roles and the audit trail. Viewers read, researchers run experiments and schedule, admins also manage users." />
      <div className="grid grid-cols-[1.3fr_1fr] gap-4 max-xl:grid-cols-1">
        <Card title="Users and roles" icon={<Users size={17} />}>
          <Query q={users}>{(rows) => (
            <table className="tbl"><thead><tr><th>User</th><th>Role</th><th>Active</th><th>Created</th></tr></thead>
              <tbody>{rows.map((u) => (
                <tr key={u.id}>
                  <td><div className="flex items-center gap-2.5"><span className="grid h-7 w-7 place-items-center rounded-full bg-accent-soft text-[11px] font-bold uppercase text-accent">{u.email[0]}</span>{u.email}{u.id === me?.id && <span className="tag">you</span>}</div></td>
                  <td><select className="input !w-36 !py-1" value={u.role} disabled={u.id === me?.id} onChange={(e) => patch.mutate({ id: u.id, body: { role: e.target.value } })}><option>viewer</option><option>researcher</option><option>admin</option></select></td>
                  <td><label className="relative inline-flex cursor-pointer items-center">
                    <input type="checkbox" className="peer sr-only" checked={u.is_active} disabled={u.id === me?.id} onChange={(e) => patch.mutate({ id: u.id, body: { is_active: e.target.checked } })} />
                    <span className="h-5 w-9 rounded-full bg-line transition peer-checked:bg-good peer-disabled:opacity-50" />
                    <span className="absolute left-0.5 top-0.5 h-4 w-4 rounded-full bg-white shadow transition peer-checked:translate-x-4" />
                  </label></td>
                  <td className="text-muted">{fmt.ago(u.created_at)}</td></tr>))}</tbody></table>)}
          </Query>
        </Card>
        <Card title="Add a user" icon={<UserPlus size={17} />}>
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
            <div><label className="label">Email</label><input className="input" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required /></div>
            <div><label className="label">Password (min 10 characters)</label><input className="input" type="password" minLength={10} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required /></div>
            <div><label className="label">Role</label><select className="input" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}><option>viewer</option><option>researcher</option><option>admin</option></select></div>
            <button className="btn btn-primary w-full" disabled={create.isPending}>Add user</button>
          </form>
        </Card>
      </div>
      <Card title="Audit log" subtitle="Every create, update, activation and login" icon={<ScrollText size={17} />}>
        <Query q={audit} empty={(a) => a.items.length === 0}>{(a) => (
          <div className="max-h-[460px] overflow-y-auto"><table className="tbl"><thead><tr><th>Time</th><th>User</th><th>Action</th><th>Target</th><th>Detail</th></tr></thead>
            <tbody>{a.items.map((x) => <tr key={x.id}><td className="whitespace-nowrap text-muted">{fmt.date(x.at)}</td><td>{x.user ?? "—"}</td><td><span className={`tag ${ACTION_TONE(x.action)}`}>{x.action}</span></td><td>{x.target ?? "—"}</td><td className="font-mono text-[11px] text-muted">{Object.keys(x.detail || {}).length ? JSON.stringify(x.detail) : ""}</td></tr>)}</tbody></table></div>)}
        </Query>
      </Card>
    </div>
  );
}
