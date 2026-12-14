"""Measurement backends.

SimBackend        LOCAL SIMULATION - uses simcluster.engine (no cluster needed)
KubernetesBackend real measurements on the k3s cluster: pods pinned to the node, open-loop
                  load generator, Prometheus for PSI/run-queue/usage. Reuses the original
                  collector code in runner/k8s (kubectl + PromQL).
Both return the same dictionaries, so everything downstream is identical.
"""
from __future__ import annotations

import hashlib
import math
import os
import tempfile
import time
from datetime import UTC, datetime

import numpy as np

from prism_core.settings import get_settings
from simcluster.engine import MICRO_STRESSORS, Simulator

from .plan import RunSpec


def _utc(ts: float | None = None) -> datetime:
    return datetime.fromtimestamp(ts if ts is not None else time.time(), UTC)


class Backend:
    name = "base"

    def nodes(self) -> dict[str, str]:
        """node name -> instance type"""
        raise NotImplementedError

    def run(self, spec: RunSpec, duration_s: int) -> dict:
        raise NotImplementedError

    def probe(self, workload: str, kind: str) -> tuple[dict, dict | None, str]:
        """Fingerprint a workload. Returns (features, graph, node)."""
        raise NotImplementedError


class SimBackend(Backend):
    name = "sim"

    def __init__(self, nodes: dict[str, str] | None = None, seed: int = 0, seconds_per_run: float | None = None):
        self.sim = Simulator()
        spec = os.environ.get("PRISM_SIM_NODES", "exp-1=m5.large,exp-2=c5.large")
        self._nodes = nodes or {p.split("=")[0]: p.split("=")[1] for p in spec.split(",")}
        self.seed = seed
        self.sleep = get_settings().sim_seconds_per_run if seconds_per_run is None else seconds_per_run

    def _rng(self, *parts) -> np.random.Generator:
        h = hashlib.sha256("|".join(map(str, (self.seed,) + parts)).encode()).digest()
        return np.random.default_rng(int.from_bytes(h[:8], "little"))

    def nodes(self):
        return dict(self._nodes)

    def run(self, spec: RunSpec, duration_s: int) -> dict:
        if spec.node not in self._nodes:
            raise ValueError(f"unknown node {spec.node}")
        for k in (spec.target, *spec.neighbours):
            if k not in self.sim.cat:
                raise ValueError(f"workload {k!r} is not in the simulator catalogue")
        ntype = self._nodes[spec.node]
        rng = self._rng(spec.key)
        t0 = time.time()
        others = [(k, None) for k in spec.neighbours]
        pre = self.sim.node_signals(others, ntype, rng)
        lat = self.sim.latency(spec.target, spec.load_frac, others, ntype, rng)
        if self.sleep:
            time.sleep(self.sleep)
        return {**lat, "signals": pre, "node_type": ntype, "rps": None, "t_start": _utc(t0), "t_end": _utc()}

    def probe(self, workload: str, kind: str):
        if workload not in self.sim.cat:
            raise ValueError(f"workload {workload!r} is not in the simulator catalogue")
        node = next(iter(self._nodes))
        fp, graph = self.sim.probe(workload, self._rng("probe", workload, time.time() // 3600), self._nodes[node])
        return fp, graph, node


class KubernetesBackend(Backend):
    """Runs on the real cluster. Requires kubectl access and Prometheus (see deploy/)."""
    name = "kubernetes"

    def __init__(self, capacity: dict[str, float] | None = None):
        from .k8s.catalog import Catalog
        from .k8s.kube import Kube
        from .k8s.signals import Prometheus

        s = get_settings()
        self.kube = Kube(namespace=s.k8s_lab_namespace)
        self.prom = Prometheus(s.prometheus_url)
        self.cat = Catalog()
        self.capacity = capacity or {}
        self.data_dir = os.environ.get("PRISM_RUNNER_DATA_DIR", os.path.join(tempfile.gettempdir(), "prism-runner"))

    def nodes(self):
        import json
        out = self.kube.run(["get", "nodes", "-l", "prism.lab/role=experiment", "-o", "json"])
        items = json.loads(out)["items"]
        return {i["metadata"]["name"]: (i["metadata"]["labels"].get("prism.lab/instance-type") or i["metadata"]["labels"].get("node.kubernetes.io/instance-type", "unknown")) for i in items}

    def _runner(self, node: str):
        from .k8s.runner import Runner
        return Runner(self.kube, self.prom, self.cat, os.path.join(self.data_dir, node), node, capacity=self.capacity)

    def run(self, spec: RunSpec, duration_s: int) -> dict:
        r = self._runner(spec.node)
        r.t["load_s"] = duration_s

        class _Spec:  # adapter for the original collector's RunSpec
            run_id, kind, target, load_frac, pattern = spec.run_id, spec.kind, spec.target, spec.load_frac, "constant"
            neighbours = list(spec.neighbours)

        row = r.execute(_Spec)
        if row.get("p99_ms") is None:
            raise RuntimeError("load generator returned no result")
        sig = {}
        for f in ("cpu_util", "mem_util", "psi_cpu", "psi_mem", "psi_io", "sched_wait", "net_mbps", "disk_mbps"):
            v = row.get(f"pre_{f}")
            sig[f] = 0.0 if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)
        return {"p50_ms": row["p50_ms"], "p90_ms": row["p90_ms"], "p99_ms": row["p99_ms"], "signals": sig,
                "node_type": self.nodes().get(spec.node, "unknown"), "rps": row.get("rps"),
                "t_start": _utc(row.get("t_load_start")), "t_end": _utc(row.get("t_load_end"))}

    def probe(self, workload: str, kind: str):
        node = next(iter(self.nodes()))
        r = self._runner(node)
        if kind == "neighbour":
            fp = r.fingerprint_neighbour(workload)
            return dict(fp or {}), None, node
        fp = dict(r.fingerprint_target(workload) or {})
        solo = [self.run(RunSpec("solo", workload, (), node, 0.6, i), 45)["p99_ms"] for i in range(2)]
        fp["solo_p99_ms"] = float(np.median(solo))
        for res, stressor in MICRO_STRESSORS.items():
            co = self.run(RunSpec("coloc", workload, (stressor,), node, 0.6, 0), 45)["p99_ms"]
            fp[f"sens_{res}"] = max(0.0, co / fp["solo_p99_ms"] - 1.0)
        return fp, None, node


def get_backend(name: str, capacity: dict[str, float] | None = None) -> Backend:
    """capacity: requests/s each target sustains (from `calibrate`), needed on the real cluster."""
    if name == "sim":
        return SimBackend()
    if name == "kubernetes":
        return KubernetesBackend(capacity)
    raise ValueError(f"unknown backend {name}")
