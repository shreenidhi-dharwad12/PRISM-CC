"""Run an experiment (resumable) and probe workloads, writing everything to PostgreSQL."""
from __future__ import annotations

import logging
import statistics
from collections.abc import Callable

from sqlalchemy import select

from prism_core import events
from prism_core.db import session_scope
from prism_core.models import Experiment, Fingerprint, Run, Workload, now

from .backends import Backend, get_backend
from .plan import PlanIn, expand

log = logging.getLogger("prism.runner")


def _capacity(s) -> dict[str, float]:
    out = {}
    for w in s.scalars(select(Workload).where(Workload.kind == "target")):
        cap = (w.resources or {}).get("capacity_rps")
        if cap:
            out[w.name] = float(cap)
    return out


def run_experiment(experiment_id, heartbeat: Callable[[], None] = lambda: None, backend: Backend | None = None) -> dict:
    with session_scope() as s:
        exp = s.get(Experiment, experiment_id)
        if exp is None:
            raise ValueError("experiment not found")
        if exp.status in ("paused", "cancelled", "done"):
            # paused or cancelled while the job waited in the queue: nothing to do
            return {"stopped": exp.status, "done": 0}
        plan = PlanIn(**exp.plan)
        backend = backend or get_backend(exp.backend, _capacity(s))
        specs = expand(plan)
        done = set(s.scalars(select(Run.run_key).where(Run.experiment_id == exp.id, Run.status == "ok")))
        failed_once = {k: e for k, e in s.execute(select(Run.run_key, Run.error).where(Run.experiment_id == exp.id,
                                                                                     Run.status == "failed"))}
        targets = {w.name: w.id for w in s.scalars(select(Workload).where(Workload.name.in_(plan.targets)))}
        missing = set(plan.targets) - set(targets)
        if missing:
            raise ValueError(f"unknown targets: {sorted(missing)}")
        exp.status, exp.planned_runs = "running", len(specs)
        exp.started_at = exp.started_at or now()
        exp.error = None
        exp_id, duration = exp.id, plan.duration_s
    events.publish("experiment.status", {"experiment_id": str(exp_id), "status": "running"})

    # solo p99 per (target, node, load) for computing slowdowns
    solo: dict[tuple, list[float]] = {}
    with session_scope() as s:
        for r in s.scalars(select(Run).where(Run.experiment_id == exp_id, Run.kind == "solo", Run.status == "ok")):
            solo.setdefault((r.target_id, r.node, r.load_frac), []).append(r.p99_ms)

    n_done = n_fail = 0
    for spec in specs:
        if spec.key in done:
            continue
        # pause / cancel is checked between runs
        with session_scope() as s:
            st = s.get(Experiment, exp_id).status
        if st in ("paused", "cancelled"):
            log.info("experiment %s %s, stopping", exp_id, st)
            return {"stopped": st, "done": n_done}
        heartbeat()
        tid = targets[spec.target]
        try:
            res = backend.run(spec, duration)
            err, status = None, "ok"
        except Exception as e:  # one bad run must not kill the campaign
            log.warning("run %s failed: %s", spec.key, e)
            res, err, status = None, f"{type(e).__name__}: {e}"[:500], "failed"
        slowdown = solo_p99 = None
        if res and spec.kind == "coloc":
            base = solo.get((tid, spec.node, spec.load_frac))
            if not base:
                res, err, status = None, "no solo baseline for this target/node/load", "failed"
            else:
                solo_p99 = statistics.median(base)
                slowdown = res["p99_ms"] / solo_p99
        with session_scope() as s:
            row = s.scalar(select(Run).where(Run.experiment_id == exp_id, Run.run_key == spec.key))
            if row is None:
                row = Run(experiment_id=exp_id, run_key=spec.key)
                s.add(row)
            row.kind, row.target_id, row.node, row.load_frac = spec.kind, tid, spec.node, spec.load_frac
            row.neighbours, row.repeat, row.status, row.error = list(spec.neighbours), spec.repeat, status, err
            if res:
                row.p50_ms, row.p90_ms, row.p99_ms = res["p50_ms"], res["p90_ms"], res["p99_ms"]
                row.signals, row.node_type, row.rps = res["signals"], res["node_type"], res.get("rps")
                row.t_start, row.t_end = res["t_start"], res["t_end"]
                row.solo_p99_ms, row.slowdown = solo_p99, slowdown
                if spec.kind == "solo":
                    row.solo_p99_ms, row.slowdown = res["p99_ms"], 1.0
                    solo.setdefault((tid, spec.node, spec.load_frac), []).append(res["p99_ms"])
            exp = s.get(Experiment, exp_id)
            if status == "ok":
                exp.done_runs += 1
                n_done += 1
            elif spec.key not in failed_once:
                exp.failed_runs += 1
                n_fail += 1
            done_runs, planned = exp.done_runs, exp.planned_runs
        events.publish("run.completed", {"experiment_id": str(exp_id), "done": done_runs, "total": planned,
                                         "run": {"target": spec.target, "node": spec.node, "kind": spec.kind,
                                                 "status": status, "slowdown": round(slowdown, 4) if slowdown else None}})

    with session_scope() as s:
        exp = s.get(Experiment, exp_id)
        exp.status = "done"
        exp.finished_at = now()
    events.publish("experiment.status", {"experiment_id": str(exp_id), "status": "done"})
    return {"done": n_done, "failed": n_fail}


def probe_workload(workload_id, backend_name: str) -> dict:
    with session_scope() as s:
        w = s.get(Workload, workload_id)
        if w is None:
            raise ValueError("workload not found")
        name, kind = w.name, w.kind
        cap = _capacity(s)
    fp, graph, node = get_backend(backend_name, cap).probe(name, kind)
    with session_scope() as s:
        s.add(Fingerprint(workload_id=workload_id, features=fp, graph=graph, node=node, backend=backend_name))
    events.publish("workload.fingerprinted", {"workload": name})
    return {"workload": name, "features": fp}
