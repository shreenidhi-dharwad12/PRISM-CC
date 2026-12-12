import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { auth, wsUrl } from "../api/client";

// One WebSocket per tab. Events invalidate the matching React Query caches, so every
// page updates without polling; the last events are also kept for the live feeds.

export interface LiveEvent { type: string; [k: string]: any }
interface Live { connected: boolean; events: LiveEvent[] }
const Ctx = createContext<Live>({ connected: false, events: [] });

const INVALIDATE: Record<string, string[][]> = {
  "run.completed": [["experiments"], ["runs"], ["runs-summary"]],
  "experiment.status": [["experiments"]],
  "dataset.ready": [["datasets"]],
  "model.ready": [["models"], ["leaderboard"]],
  "model.failed": [["models"]],
  "model.activated": [["models"], ["leaderboard"], ["overview"], ["predictor"]],
  "predictor.model_loaded": [["predictor"], ["overview"]],
  "decision.created": [["decisions"], ["overview"], ["nodes"]],
  "outcome.recorded": [["decisions"], ["overview"]],
  "workload.fingerprinted": [["workloads"]],
  "job.status": [["jobs"]],
  "abtest.done": [["abtests"], ["overview"]],
};

export function LiveProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [connected, setConnected] = useState(false);
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const retry = useRef(1000);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let ping: ReturnType<typeof setInterval> | undefined;
    let closed = false;
    const connect = () => {
      if (!auth.token) return;
      ws = new WebSocket(wsUrl());
      ws.onopen = () => {
        setConnected(true);
        retry.current = 1000;
        ping = setInterval(() => ws?.readyState === 1 && ws.send("ping"), 25000);
      };
      ws.onmessage = (m) => {
        const ev = JSON.parse(m.data) as LiveEvent;
        if (ev.type === "hello") return;
        setEvents((prev) => [{ ...ev, _at: Date.now() }, ...prev].slice(0, 100));
        (INVALIDATE[ev.type] ?? []).forEach((key) => qc.invalidateQueries({ queryKey: key }));
      };
      ws.onclose = () => {
        setConnected(false);
        clearInterval(ping);
        if (!closed) timer = setTimeout(connect, (retry.current = Math.min(retry.current * 2, 15000)));
      };
    };
    connect();
    return () => {
      closed = true;
      clearTimeout(timer);
      clearInterval(ping);
      ws?.close();
    };
  }, [qc]);

  return <Ctx.Provider value={{ connected, events }}>{children}</Ctx.Provider>;
}

export const useLive = () => useContext(Ctx);
