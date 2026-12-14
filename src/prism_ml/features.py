"""Feature construction shared by training (from dataset rows) and serving (from live state).

Using the same function in both places is what prevents training/serving skew.

Inputs
  target fingerprint  measured when the workload ran alone plus a short micro-stressor probe
  neighbour fingerprints  one per pod already on the candidate node
  node signals        what Prometheus shows for the node right before placement
                      (PSI from /proc/pressure, schedstat run-queue wait, utilisation) - no
                      hardware counters, so this works on ordinary cloud VMs
  load_frac           offered load as a fraction of the target's capacity
"""
from __future__ import annotations

import json
import math
from collections.abc import Iterable
from typing import Any

import numpy as np
import pandas as pd

# usage profile measured for every workload (same names as the original collector)
FP_FIELDS = ["cpu_cores", "mem_mb", "net_mbps", "disk_mbps", "psi_cpu", "psi_mem", "psi_io", "sched_wait"]
# sensitivity from the micro-stressor probe (targets only): slowdown - 1 under each stressor
SENS_FIELDS = ["sens_cpu", "sens_membw", "sens_cache", "sens_io"]
SIGNAL_FIELDS = ["cpu_util", "mem_util", "psi_cpu", "psi_mem", "psi_io", "sched_wait", "net_mbps", "disk_mbps"]

# capacity of the node types we use (fixed-performance EC2 instances; never burstable T types)
NODE_TYPES: dict[str, dict[str, float]] = {
    "m5.large": {"cores": 2.0, "mem_gb": 8.0},
    "c5.large": {"cores": 2.0, "mem_gb": 4.0},
    "m5.xlarge": {"cores": 4.0, "mem_gb": 16.0},
    "unknown": {"cores": 2.0, "mem_gb": 8.0},
}

TARGET_COLS = [f"t_{f}" for f in FP_FIELDS] + [f"t_{f}" for f in SENS_FIELDS] + ["t_solo_p99_log"]
NB_COLS = [f"nb_{f}" for f in FP_FIELDS] + ["nb_count"]
NODE_COLS = [f"n_{f}" for f in SIGNAL_FIELDS] + ["n_cores", "n_mem_gb"]
ALL_COLS = TARGET_COLS + NB_COLS + NODE_COLS + ["load_frac"]

# feature levels let us run ablations (G6: how much do the counter-free node signals add?)
LEVELS = {
    "full": ALL_COLS,
    "no_psi": [c for c in ALL_COLS if "psi" not in c],
    "fingerprint_only": TARGET_COLS + NB_COLS + ["n_cores", "n_mem_gb", "load_frac"],
}

# element features for set / graph models (model C)
SET_FIELDS = FP_FIELDS
GRAPH_NODE_FIELDS = ["cpu_cores", "mem_mb", "latency_share"]


def _f(d: dict | None, k: str, default: float = 0.0) -> float:
    if not d:
        return default
    v = d.get(k, default)
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(v) or math.isinf(v) else v


def node_info(node_type: str | None, cores: float | None = None, mem_gb: float | None = None) -> dict[str, float]:
    base = NODE_TYPES.get(node_type or "unknown", NODE_TYPES["unknown"])
    return {"cores": float(cores or base["cores"]), "mem_gb": float(mem_gb or base["mem_gb"])}


def build_row(target_fp: dict, nb_fps: Iterable[dict], signals: dict, node: dict, load_frac: float) -> dict[str, float]:
    """One flat feature row. `node` is {"cores", "mem_gb"}."""
    nb_fps = list(nb_fps)
    row: dict[str, float] = {}
    for f in FP_FIELDS:
        row[f"t_{f}"] = _f(target_fp, f)
    for f in SENS_FIELDS:
        row[f"t_{f}"] = max(_f(target_fp, f), 0.0)
    row["t_solo_p99_log"] = math.log(max(_f(target_fp, "solo_p99_ms", 1.0), 1e-3))
    for f in FP_FIELDS:
        row[f"nb_{f}"] = sum(_f(fp, f) for fp in nb_fps)
    row["nb_count"] = float(len(nb_fps))
    for f in SIGNAL_FIELDS:
        row[f"n_{f}"] = _f(signals, f)
    row["n_cores"] = _f(node, "cores", 2.0)
    row["n_mem_gb"] = _f(node, "mem_gb", 8.0)
    row["load_frac"] = float(load_frac)
    return row


def _loads(v: Any) -> Any:
    if isinstance(v, (str, bytes)):
        return json.loads(v)
    return v


def frame(df: pd.DataFrame) -> pd.DataFrame:
    """Dataset rows -> flat feature columns (+ the structured columns model C needs)."""
    rows = []
    for r in df.itertuples(index=False):
        tfp = _loads(r.target_fp) or {}
        nbs = _loads(r.nb_fps) or []
        sig = _loads(r.signals) or {}
        node = node_info(getattr(r, "node_type", None), getattr(r, "_cores", None), getattr(r, "_mem_gb", None))
        rows.append(build_row(tfp, nbs, sig, node, r.load_frac))
    X = pd.DataFrame(rows, columns=ALL_COLS, index=df.index)
    return X


def structured(df: pd.DataFrame) -> tuple[list[np.ndarray], list[dict]]:
    """Neighbour sets and target call graphs, row by row (used by model C)."""
    sets, graphs = [], []
    for r in df.itertuples(index=False):
        nbs = _loads(r.nb_fps) or []
        sets.append(np.array([[_f(fp, f) for f in SET_FIELDS] for fp in nbs], dtype=np.float32).reshape(-1, len(SET_FIELDS)))
        g = _loads(getattr(r, "target_graph", None))
        if not g or not g.get("nodes"):
            tfp = _loads(r.target_fp) or {}
            g = {"nodes": [{"name": r.target, "cpu_cores": _f(tfp, "cpu_cores"), "mem_mb": _f(tfp, "mem_mb"),
                            "latency_share": 1.0}], "edges": []}
        graphs.append(g)
    return sets, graphs


def live_example(target: str, target_fp: dict, target_graph: dict | None, nb_fps: list[dict], signals: dict,
                 node_type: str | None, load_frac: float, cores: float | None = None, mem_gb: float | None = None) -> dict:
    """A dataset-shaped row built from live cluster state (serving side)."""
    ni = node_info(node_type, cores, mem_gb)
    return {"target": target, "target_fp": target_fp, "target_graph": target_graph, "nb_fps": nb_fps,
            "signals": signals, "node_type": node_type or "unknown", "load_frac": load_frac,
            "_cores": ni["cores"], "_mem_gb": ni["mem_gb"]}
