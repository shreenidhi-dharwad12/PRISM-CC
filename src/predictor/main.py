"""Predictor service - the kube-scheduler HTTP extender (prioritize verb).

For every candidate node it predicts the P99 slowdown of the incoming pod (mean and a
calibrated 90% upper bound) with the active model, and returns a score 0..10:
    score = round(10 * (1 - min(max(upper - 1, 0) / 2, 1)))
so no predicted slowdown scores 10, 2x scores 5 and 3x or worse scores 0. (An earlier
version saturated at 2x; end-to-end tests on a busy cluster showed every node scoring 0,
so the range was widened to keep bad nodes distinguishable from worse ones.)

Safety (fail-open): any problem (no model, unknown workload, state unavailable, timeout)
returns neutral scores of 5 for every node and marks the decision as a fallback, so
scheduling never depends on this service. The scheduler is also configured with
ignorable: true and httpTimeout 2s.
"""
from __future__ import annotations

import logging
import os
import queue
import threading
import time
from contextlib import asynccontextmanager

import numpy as np
import pandas as pd
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from sqlalchemy import select

from prism_core import events
from prism_core import logging as nnlog
from prism_core.db import session_scope
from prism_core.models import Model, SchedulingDecision
from prism_core.settings import get_settings
from prism_core.storage import ObjectStore
from prism_ml import bundle
from prism_ml import features as F

from .sources import State, make_source

log = logging.getLogger("prism.predictor")

DECISIONS = Counter("prism_extender_decisions_total", "Extender prioritize calls", ["outcome"])
LATENCY = Histogram("prism_extender_latency_seconds", "Extender prioritize latency",
                    buckets=(0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.25, 0.5, 1, 2))
MODEL_VERSION = Gauge("prism_predictor_model_info", "Active model", ["model_id", "family", "version"])
CACHE_HITS = Gauge("prism_predictor_cache_hits", "Cache hits since start")
CACHE_MISSES = Gauge("prism_predictor_cache_misses", "Cache misses since start")
QUEUE_DEPTH = Gauge("prism_predictor_decision_queue", "Decision records waiting to be written")

NEUTRAL = 5


def is_target(fp: dict) -> bool:
    """Latency-sensitive workloads have a solo latency in their fingerprint; batch neighbours do not."""
    return "solo_p99_ms" in (fp or {})


def to_score(upper: float) -> int:
    return int(round(10 * (1 - min(max(upper - 1.0, 0.0) / 2.0, 1.0))))


class ModelHolder:
    """Holds the active model; swapped atomically by a background loader (hot-swap)."""

    def __init__(self):
        self.current: tuple | None = None     # (model, meta, model_id)
        self.lock = threading.Lock()
        self.last_error: str | None = None

    def active_row(self):
        with session_scope() as s:
            m = s.scalar(select(Model).where(Model.is_active.is_(True)))
            return (m.id, m.s3_uri, m.family, m.version) if m else None

    def reload(self, force: bool = False) -> bool:
        row = self.active_row()
        if row is None:
            with self.lock:
                self.current = None
            return False
        mid, uri, fam, ver = row
        if not force and self.current and self.current[2] == mid:
            return False
        model, meta = bundle.load(ObjectStore().get_bytes(uri))
        # validate before swapping: a test prediction must succeed
        probe = pd.DataFrame([F.live_example("probe", {"solo_p99_ms": 5}, None, [], {}, "m5.large", 0.5)])
        mean, upper = model.predict(probe)
        if not np.isfinite(mean).all() or not np.isfinite(upper).all():
            raise ValueError("model produced non-finite predictions on the validation example")
        with self.lock:
            self.current = (model, meta, mid)
        MODEL_VERSION.clear()
        MODEL_VERSION.labels(str(mid), fam, str(ver)).set(1)
        log.info("loaded model %s family %s v%s", mid, fam, ver)
        events.publish("predictor.model_loaded", {"model_id": str(mid), "family": fam, "version": ver})
        return True


class DecisionWriter(threading.Thread):
    """Writes decision records in the background so the database never slows scheduling."""

    def __init__(self, maxsize: int = 10000):
        super().__init__(daemon=True, name="decision-writer")
        self.q: queue.Queue = queue.Queue(maxsize=maxsize)
        self.dropped = 0

    def put(self, rec: dict):
        try:
            self.q.put_nowait(rec)
        except queue.Full:
            self.dropped += 1

    def run(self):
        while True:
            batch = [self.q.get()]
            time.sleep(0.2)
            while not self.q.empty() and len(batch) < 200:
                batch.append(self.q.get_nowait())
            QUEUE_DEPTH.set(self.q.qsize())
            for attempt in range(3):
                try:
                    with session_scope() as s:
                        for rec in batch:
                            s.add(SchedulingDecision(**rec))
                    for rec in batch:
                        events.publish("decision.created", {"pod": rec["pod_name"], "workload": rec["workload"],
                                                            "chosen": rec["chosen_node"], "fallback": rec["fallback"],
                                                            "candidates": rec["candidates"][:6]})
                    break
                except Exception as e:
                    log.warning("decision write failed (attempt %d): %s", attempt + 1, e)
                    time.sleep(1 + attempt)


def best_node(cands: list[dict]) -> str | None:
    if not cands:
        return None
    return max(cands, key=lambda c: (c["score"], -c.get("cost", 9)))["node"]


def create_app(state: State | None = None, start_background: bool = True) -> FastAPI:
    holder = ModelHolder()
    writer = DecisionWriter()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nnlog.setup(os.environ.get("PRISM_LOG_LEVEL", "INFO"))
        if start_background:
            writer.start()

            def poll():
                while True:
                    try:
                        holder.reload()
                        holder.last_error = None
                    except Exception as e:
                        holder.last_error = str(e)
                        log.warning("model reload failed: %s", e)
                    time.sleep(get_settings().model_poll_s)
            threading.Thread(target=poll, daemon=True, name="model-poller").start()
        yield

    app = FastAPI(title="nn predictor (scheduler extender)", version="1.0.0", lifespan=lifespan)
    app.state.holder, app.state.writer = holder, writer
    app.state.state = state

    def get_state() -> State:
        if app.state.state is None:
            app.state.state = State(make_source())
        return app.state.state

    def score_nodes(workload: str, load_frac: float, nodes: list[str]) -> tuple[list[dict], str | None, object]:
        """Cost of placing `workload` on each node = its own predicted slowdown (if it is latency-
        sensitive) + the extra slowdown it would cause the latency-sensitive pods already there.
        Interference is two-way, so a noisy batch pod is steered away from busy services too."""
        cur = holder.current
        if cur is None:
            return [], "no active model", None
        model, meta, mid = cur
        st = get_state()
        fps = st.fingerprints()
        if workload not in fps:
            return [], f"no fingerprint for workload {workload!r}", mid
        tfp, graph = fps[workload]
        new_is_target = is_target(tfp)
        node_map, _age = st.nodes()
        pods = st.pods_by_node()
        rows: list[dict] = []
        plan: list[tuple[str, str, int, int]] = []     # (node, role, row_with, row_without)
        names = []
        for n in nodes:
            info = node_map.get(n)
            if info is None:
                continue
            names.append(n)
            here = [p for p in pods.get(n, []) if p["workload"] in fps]
            def ex(w, g, lf, nbs, info=info):
                return F.live_example(w, fps[w][0] if w in fps else tfp, g, nbs, info.get("signals", {}),
                                      info.get("instance_type"), lf, info.get("cores"), info.get("mem_gb"))
            if new_is_target:
                rows.append(ex(workload, graph, load_frac, [fps[p["workload"]][0] for p in here]))
                plan.append((n, "self", len(rows) - 1, -1))
            for t in here:
                if not is_target(fps[t["workload"]][0]):
                    continue
                others = [fps[p["workload"]][0] for p in here if p is not t]
                lf_t = float(t.get("load_frac") or 0.6)
                rows.append(ex(t["workload"], fps[t["workload"]][1], lf_t, others + [tfp]))
                rows.append(ex(t["workload"], fps[t["workload"]][1], lf_t, others))
                plan.append((n, t.get("name", t["workload"]), len(rows) - 2, len(rows) - 1))
        if not names:
            return [], "no known candidate nodes", mid
        mean, upper = model.predict(pd.DataFrame(rows)) if rows else (np.array([]), np.array([]))
        out = []
        for n in names:
            own_m = own_u = None
            harm, victims = 0.0, []
            for node, role, i, j in plan:
                if node != n:
                    continue
                if role == "self":
                    own_m, own_u = float(mean[i]), float(upper[i])
                else:
                    d = max(0.0, float(upper[i]) - float(upper[j]))
                    harm += d
                    victims.append({"pod": role, "extra_slowdown": round(d, 4)})
            cost = (own_u - 1.0 if own_u is not None else 0.0) + harm
            out.append({"node": n, "mean": round(own_m, 4) if own_m is not None else None,
                        "upper": round(own_u, 4) if own_u is not None else None,
                        "harm": round(harm, 4), "cost": round(cost, 4), "score": to_score(1.0 + cost),
                        "neighbours": len(pods.get(n, [])), "victims": victims[:8]})
        return out, None, mid

    @app.post("/extender/prioritize")
    async def prioritize(request: Request):
        t0 = time.perf_counter()
        try:
            args = await request.json()
        except Exception:
            raise HTTPException(400, "body must be ExtenderArgs JSON")
        pod = args.get("Pod") or args.get("pod") or {}
        meta = pod.get("metadata", {})
        labels = meta.get("labels") or {}
        nodes = args.get("NodeNames") or args.get("nodenames") or \
            [n["metadata"]["name"] for n in ((args.get("Nodes") or {}).get("items") or [])]
        workload = labels.get("prism/workload")
        try:
            load_frac = float(labels.get("prism/load-frac", "0.6"))
        except ValueError:
            load_frac = 0.6
        cands, reason, mid = [], None, None
        if not workload:
            reason = "pod has no prism/workload label"
        else:
            try:
                cands, reason, mid = score_nodes(workload, load_frac, nodes)
            except Exception as e:
                reason = f"error: {type(e).__name__}: {e}"[:250]
                log.warning("prioritize failed: %s", reason)
        fallback = not cands
        if fallback:
            out = [{"Host": n, "Score": NEUTRAL} for n in nodes]
        else:
            scored = {c["node"]: c["score"] for c in cands}
            out = [{"Host": n, "Score": scored.get(n, NEUTRAL)} for n in nodes]
        dt = time.perf_counter() - t0
        LATENCY.observe(dt)
        DECISIONS.labels("fallback" if fallback else "scored").inc()
        st = app.state.state
        if st is not None:
            CACHE_HITS.set(st.cache.hits)
            CACHE_MISSES.set(st.cache.misses)
        writer.put({"pod_uid": meta.get("uid"), "pod_name": meta.get("name", "?"), "workload": workload,
                    "model_id": mid, "candidates": cands, "chosen_node": best_node(cands) if cands else None,
                    "latency_ms": round(dt * 1000, 3), "fallback": fallback, "reason": reason})
        return out

    @app.get("/info")
    def info():
        cur = holder.current
        meta = cur[1] if cur else None
        return {"active_model": {k: meta.get(k) for k in ("model_id", "family", "version", "name", "feature_level",
                                                          "conformal_offset", "n_train")} if meta else None,
                "last_error": holder.last_error, "backend": get_settings().cluster_backend,
                "decision_queue": writer.q.qsize(), "dropped_decisions": writer.dropped}

    @app.post("/admin/reload")
    def admin_reload(x_admin_token: str | None = Header(default=None)):
        expected = os.environ.get("PRISM_PREDICTOR_ADMIN_TOKEN", get_settings().jwt_secret)
        if x_admin_token != expected:
            raise HTTPException(403, "bad admin token")
        try:
            changed = holder.reload(force=True)
        except Exception as e:
            raise HTTPException(422, f"model failed validation, previous model kept: {e}")
        return {"reloaded": changed, "active": str(holder.current[2]) if holder.current else None}

    @app.post("/explain")
    def explain(body: dict):
        """Per-node scores and the main feature contributions (model B), for the dashboard."""
        workload, nodes = body.get("workload"), body.get("nodes")
        load_frac = float(body.get("load_frac", 0.6))
        if not nodes:
            node_map, _ = get_state().nodes()
            nodes = list(node_map)
        cands, reason, _ = score_nodes(workload, load_frac, nodes)
        cur = holder.current
        st = get_state()
        fps = st.fingerprints()
        if cands and cur and hasattr(cur[0], "contributions") and is_target(fps.get(workload, ({}, None))[0]):
            tfp, graph = fps[workload]
            node_map, _ = st.nodes()
            pods = st.pods_by_node()
            rows = [F.live_example(workload, tfp, graph, [fps[p["workload"]][0] for p in pods.get(c["node"], []) if p["workload"] in fps],
                                   node_map[c["node"]].get("signals", {}), node_map[c["node"]].get("instance_type"), load_frac)
                    for c in cands]
            X = F.frame(pd.DataFrame(rows))[cur[0].cols]
            contrib = cur[0].contributions(X)
            for c, row in zip(cands, contrib, strict=True):
                top = sorted(zip(cur[0].cols, row[:-1], strict=True), key=lambda t: -abs(t[1]))[:6]
                c["contributions"] = [{"feature": f, "value": round(float(v), 4)} for f, v in top]
        return {"workload": workload, "candidates": cands, "reason": reason}

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/readyz")
    def readyz():
        # ready even without a model: fail-open means the extender is still useful (neutral)
        return {"ready": True, "model_loaded": holder.current is not None}

    @app.get("/metrics")
    def metrics():
        return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app() if os.environ.get("PRISM_PREDICTOR_AUTOCREATE", "1") == "1" else None
