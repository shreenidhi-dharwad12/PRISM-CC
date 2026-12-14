"""Online A/B evaluation: the same pod arrival sequence is placed once by the default
scheduler and once by prism-scheduler, and the measured P99 slowdown of every
latency-sensitive pod is compared (paired, Wilcoxon signed-rank test).

Runs against the simulated cluster in this build (the cluster is reset between sequences).
"""
from __future__ import annotations

import random
from collections.abc import Callable

import numpy as np
from scipy.stats import wilcoxon

from .cluster_client import PRISM_SCHEDULER, SimClusterClient

DEFAULTS = {
    "sequences": 20,
    "targets": ["nginx", "redis", "probe-cpu", "probe-mem", "ml-infer", "online-boutique"],
    "neighbours": ["stress-cpu@1", "stress-cache@1", "stress-stream@1", "stress-vm@1", "stress-hdd@1", "numpy-batch@1",
                   "stress-stream@2", "stress-cache@2"],
    "targets_per_sequence": 3,
    "neighbours_per_sequence": 3,
    "load_fracs": [0.4, 0.6, 0.8],
    "slo_slowdown": 1.3,
    "seed": 42,
}


def sequence(cfg: dict, k: int) -> list[dict]:
    rng = random.Random(cfg["seed"] * 1000 + k)
    pods = [{"name": f"s{k}-nb{i}", "workload": w, "load_frac": 0.6}
            for i, w in enumerate(rng.sample(cfg["neighbours"], cfg["neighbours_per_sequence"]))]
    pods += [{"name": f"s{k}-t{i}", "workload": w, "load_frac": rng.choice(cfg["load_fracs"]), "target": True}
             for i, w in enumerate(rng.sample(cfg["targets"], cfg["targets_per_sequence"]))]
    # neighbours tend to arrive first (batch jobs already running), with some interleaving
    rng.shuffle(pods)
    pods.sort(key=lambda p: (p.get("target", False) and rng.random() < 0.7))
    return pods


def run_ab(config: dict | None = None, heartbeat: Callable[[], None] = lambda: None, client=None) -> dict:
    cfg = {**DEFAULTS, **(config or {})}
    cl = client or SimClusterClient()
    modes = {"default": "default-scheduler", "nn": PRISM_SCHEDULER}
    per_pod = {m: {} for m in modes}
    pending = {m: 0 for m in modes}
    fallbacks = 0
    seqs = []
    for k in range(int(cfg["sequences"])):
        heartbeat()
        seq = sequence(cfg, k)
        detail = {"sequence": k, "pods": [p["workload"] for p in seq], "placements": {}}
        for m, sched in modes.items():
            cl.reset()
            placed = {}
            for p in seq:
                r = cl.create_pod(p["workload"], p["load_frac"], sched, name=p["name"])
                if r.get("status") != "Running":
                    pending[m] += 1
                    continue
                placed[p["name"]] = r["node"]
                if m == "nn" and r.get("note"):
                    fallbacks += 1
            for p in seq:
                if p.get("target") and p["name"] in placed:
                    per_pod[m][p["name"]] = cl.measure(p["name"])["slowdown"]
            detail["placements"][m] = placed
        seqs.append(detail)
    cl.reset()

    common = sorted(set(per_pod["default"]) & set(per_pod["nn"]))
    d = np.array([per_pod["default"][n] for n in common])
    o = np.array([per_pod["nn"][n] for n in common])

    def stats(a):
        return {"mean": float(a.mean()), "p95": float(np.percentile(a, 95)), "max": float(a.max()),
                "slo_violation_rate": float(np.mean(a > cfg["slo_slowdown"])), "n": int(len(a))}

    try:
        p = float(wilcoxon(d, o, alternative="greater").pvalue) if len(common) >= 6 and np.any(d != o) else None
    except ValueError:
        p = None
    if not len(common):
        empty = {"mean": float("nan"), "p95": float("nan"), "max": float("nan"),
                 "slo_violation_rate": float("nan"), "n": 0}
        return {"config": cfg, "summary": {
            "default": empty, "nn": empty,
            "mean_improvement_pct": float("nan"),
            "p95_improvement_pct": float("nan"),
            "wilcoxon_p": None, "pending": pending,
            "extender_fallbacks": fallbacks,
            "better": 0, "worse": 0, "same": 0,
            "simulated": bool(getattr(cl, "simulated", True)),
        }, "pairs": [], "sequences": seqs}

    summary = {"default": stats(d), "nn": stats(o),
               "mean_improvement_pct": float((d.mean() - o.mean()) / d.mean() * 100),
               "p95_improvement_pct": float((np.percentile(d, 95) - np.percentile(o, 95)) / np.percentile(d, 95) * 100),
               "wilcoxon_p": p, "pending": pending, "extender_fallbacks": fallbacks,
               "better": int(np.sum(o < d - 0.01)), "worse": int(np.sum(o > d + 0.01)), "same": int(len(common) - np.sum(o < d - 0.01) - np.sum(o > d + 0.01)),
               "simulated": bool(getattr(cl, "simulated", True))}
    return {"config": cfg, "summary": summary, "pairs": [[n, per_pod["default"][n], per_pod["nn"][n]] for n in common],
            "sequences": seqs}
