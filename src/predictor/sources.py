"""Where the predictor reads live cluster state from, with the caches from the design.

  pods per node     cached 5 s   (Kubernetes API server, or the simulated cluster)
  node signals      cached 10 s, used up to 60 s old if the source is down, then fallback
  fingerprints      cached 60 s  (PostgreSQL)
"""
from __future__ import annotations

import logging
import threading
import time

import httpx
from sqlalchemy import select

from prism_core.db import session_scope
from prism_core.models import Fingerprint, Workload
from prism_core.settings import get_settings

log = logging.getLogger("prism.predictor")

PODS_TTL, SIGNALS_TTL, SIGNALS_MAX_AGE, FP_TTL = 5.0, 10.0, 60.0, 60.0


class TTLCache:
    def __init__(self):
        self._d: dict = {}
        self._lock = threading.Lock()
        self.hits = self.misses = 0

    def get(self, key, ttl: float, loader, max_age: float | None = None):
        now = time.monotonic()
        with self._lock:
            ent = self._d.get(key)
        if ent and now - ent[0] < ttl:
            self.hits += 1
            return ent[1], now - ent[0]
        self.misses += 1
        try:
            val = loader()
        except Exception:
            if ent and max_age is not None and now - ent[0] < max_age:
                return ent[1], now - ent[0]          # stale but acceptable
            raise
        with self._lock:
            self._d[key] = (now, val)
        return val, 0.0

    def clear(self):
        with self._lock:
            self._d.clear()


class ClusterSource:
    def node_info(self, node: str) -> dict:  # {"instance_type", "cores", "mem_gb", "signals"}
        raise NotImplementedError

    def pods_on(self, node: str) -> list[dict]:  # [{"name", "workload", "load_frac"}]
        raise NotImplementedError


class SimSource(ClusterSource):
    """Simulated cluster (LOCAL SIMULATION)."""

    def __init__(self, url: str):
        self.url = url.rstrip("/")
        self.http = httpx.Client(timeout=1.0)

    def all_nodes(self) -> dict[str, dict]:
        r = self.http.get(f"{self.url}/nodes")
        r.raise_for_status()
        return {n["name"]: n for n in r.json()}

    def all_pods(self) -> list[dict]:
        r = self.http.get(f"{self.url}/pods")
        r.raise_for_status()
        return r.json()


class KubeSource(ClusterSource):
    """Real cluster: pods from the API server (label prism/workload), signals from Prometheus."""

    def __init__(self, prometheus_url: str):
        from kubernetes import client, config
        try:
            config.load_incluster_config()
        except Exception:
            config.load_kube_config()
        self.v1 = client.CoreV1Api()
        from runner.k8s.signals import Prometheus
        self.prom = Prometheus(prometheus_url, timeout=1.5)

    def all_nodes(self) -> dict[str, dict]:
        out = {}
        for n in self.v1.list_node(label_selector="prism.lab/role=experiment").items:
            labels = n.metadata.labels or {}
            cap = n.status.capacity
            mem_kib = float(str(cap.get("memory", "8Gi")).rstrip("Ki") or 0) if str(cap.get("memory", "")).endswith("Ki") else 8 * 1024 * 1024
            sig = self.prom.node_state_now(n.metadata.name)
            out[n.metadata.name] = {"name": n.metadata.name, "instance_type": labels.get("prism.lab/instance-type") or labels.get("node.kubernetes.io/instance-type", "unknown"),
                                    "cores": float(cap.get("cpu", 2)), "mem_gb": mem_kib / 1024 / 1024,
                                    "signals": {k: (0.0 if v != v else v) for k, v in sig.items()}}
        return out

    def all_pods(self) -> list[dict]:
        pods = self.v1.list_pod_for_all_namespaces(label_selector="prism/workload", field_selector="status.phase=Running").items
        return [{"name": p.metadata.name, "workload": p.metadata.labels["prism/workload"],
                 "load_frac": float(p.metadata.labels.get("prism/load-frac", "0.6")), "node": p.spec.node_name} for p in pods]


class State:
    """Cached view the extender uses on every call."""

    def __init__(self, source):
        self.source = source
        self.cache = TTLCache()

    def nodes(self) -> tuple[dict[str, dict], float]:
        return self.cache.get("nodes", SIGNALS_TTL, self.source.all_nodes, max_age=SIGNALS_MAX_AGE)

    def pods_by_node(self) -> dict[str, list[dict]]:
        pods, _ = self.cache.get("pods", PODS_TTL, self.source.all_pods, max_age=SIGNALS_MAX_AGE)
        out: dict[str, list[dict]] = {}
        for p in pods:
            if p.get("node"):
                out.setdefault(p["node"], []).append(p)
        return out

    def fingerprints(self) -> dict[str, tuple[dict, dict | None]]:
        def load():
            out = {}
            with session_scope() as s:
                rows = s.execute(select(Workload.name, Fingerprint.features, Fingerprint.graph)
                                 .join(Fingerprint, Fingerprint.workload_id == Workload.id)
                                 .order_by(Fingerprint.collected_at)).all()
            for name, f, g in rows:
                out[name] = (f, g)
            return out
        fps, _ = self.cache.get("fps", FP_TTL, load, max_age=600)
        return fps


def make_source():
    s = get_settings()
    if s.cluster_backend == "sim":
        return SimSource(s.simcluster_url)
    return KubeSource(s.prometheus_url)
