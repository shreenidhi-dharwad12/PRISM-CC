import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, auth } from "../api/client";
import { useLive } from "../hooks/useLive";
import { useAuth } from "../hooks/useAuth";

const NAV = [
  ["/", "Overview"], ["/workloads", "Workloads"], ["/experiments", "Experiments"], ["/runs", "Runs"],
  ["/datasets", "Datasets"], ["/models", "Models"], ["/scheduler", "Live scheduler"], ["/decisions", "Decisions"],
  ["/evaluation", "Online A/B"], ["/jobs", "Jobs"], ["/admin", "Admin"],
] as const;

export default function Layout() {
  const user = useAuth();
  const { connected } = useLive();
  const nav = useNavigate();
  const info = useQuery({ queryKey: ["predictor"], queryFn: () => api.get<any>("/predictor/info"), refetchInterval: 30000 });
  const model = info.data?.active_model;
  return (
    <div className="flex min-h-screen">
      <aside className="w-[210px] shrink-0 bg-ink py-4 text-[#c9ccd1] max-md:hidden">
        <div className="mb-2 border-b border-[#353a40] px-5 pb-4">
          <div className="text-[15px] font-bold text-white">noisy-neighbour</div>
          <div className="text-[11px] text-[#8b9096]">interference-aware scheduling</div>
        </div>
        <nav>
          {NAV.filter(([p]) => p !== "/admin" || user?.role === "admin").map(([path, label]) => (
            <NavLink key={path} to={path} end={path === "/"}
              className={({ isActive }) => `block px-5 py-2 ${isActive ? "border-l-[3px] border-accent bg-[#2d333a] pl-[17px] text-white" : "hover:text-white"}`}>
              {label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-[54px] items-center justify-between border-b border-line bg-white px-6">
          <select className="input w-auto md:hidden" onChange={(e) => nav(e.target.value)} aria-label="navigate">
            {NAV.filter(([p]) => p !== "/admin" || user?.role === "admin").map(([p, l]) => <option key={p} value={p}>{l}</option>)}
          </select>
          <div className="max-md:hidden" />
          <div className="flex items-center gap-4 text-muted">
            <span className={connected ? "text-good" : "text-warn"}>
              <span className={`mr-1.5 inline-block h-2 w-2 rounded-full ${connected ? "bg-good" : "bg-warn"}`} />
              {connected ? "Live" : "Reconnecting"}
            </span>
            <span className="rounded-full border border-[#d0d7de] px-2.5 py-0.5 text-[12px]">
              Active model: {model ? `${model.family} v${model.version}` : info.data?.error ? "predictor offline" : "none"}
            </span>
            <span>{user?.email} · {user?.role}</span>
            <button className="btn" onClick={async () => { await auth.logout(); nav("/login"); }}>Log out</button>
          </div>
        </header>
        <main className="p-6"><Outlet /></main>
      </div>
    </div>
  );
}
