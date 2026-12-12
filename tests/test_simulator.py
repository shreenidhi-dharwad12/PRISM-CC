"""The simulator is a test fixture for the platform, so its basic physics are checked too."""
import numpy as np
from fastapi.testclient import TestClient

from simcluster.engine import Simulator
from simcluster.service import Cluster, PodIn, create_app


def _slow(sim, target, nbs, nt="m5.large", lf=0.6, n=7):
    rng = np.random.default_rng(0)
    solo = np.median([sim.latency(target, lf, [], nt, rng)["p99_ms"] for _ in range(n)])
    co = np.median([sim.latency(target, lf, [(k, None) for k in nbs], nt, rng)["p99_ms"] for _ in range(n)])
    return co / solo


def test_more_pressure_means_more_slowdown():
    sim = Simulator()
    assert _slow(sim, "probe-mem", ["stress-stream@2"]) > _slow(sim, "probe-mem", ["stress-stream@1"]) > 1.0


def test_resource_specific_sensitivity():
    sim = Simulator()
    # the IO-bound app suffers from disk neighbours, the CPU-bound one from CPU neighbours
    assert _slow(sim, "probe-io", ["stress-hdd@2"]) > _slow(sim, "probe-io", ["stress-cpu@1"])
    assert _slow(sim, "probe-cpu", ["stress-cpu@1"]) > _slow(sim, "probe-cpu", ["stress-hdd@2"])


def test_slowdowns_stay_in_a_realistic_range():
    sim = Simulator()
    s = _slow(sim, "redis", ["stress-cache@2", "numpy-batch@2"])
    assert 1.1 < s < 3.5


def test_signals_reflect_contention():
    sim = Simulator()
    quiet = sim.node_signals([], "m5.large")
    busy = sim.node_signals([("stress-cpu@2", None), ("stress-stream@2", None)], "m5.large")
    assert busy["psi_cpu"] > quiet["psi_cpu"] and busy["psi_mem"] > quiet["psi_mem"]


def test_probe_reports_fingerprint_and_graph():
    sim = Simulator()
    fp, graph = sim.probe("online-boutique", np.random.default_rng(3))
    assert {"cpu_cores", "sens_cpu", "sens_membw", "sens_cache", "sens_io", "solo_p99_ms"} <= set(fp)
    assert len(graph["nodes"]) == 11 and len(graph["edges"]) > 10
    fp2, g2 = sim.probe("stress-cache@1", np.random.default_rng(3))
    assert g2 is None and "sens_cpu" not in fp2


def test_default_scheduler_spreads_by_requests_and_fits_resources():
    cl = Cluster([{"name": "a", "instance_type": "m5.large"}, {"name": "b", "instance_type": "c5.large"}], None)
    p1 = cl.schedule(PodIn(workload="redis", load_frac=0.5))
    p2 = cl.schedule(PodIn(workload="nginx", load_frac=0.5))
    assert p1["node"] != p2["node"]           # LeastAllocated spreads
    for i in range(20):
        cl.schedule(PodIn(workload="stress-cpu@2", name=f"x{i}"))
    pend = cl.schedule(PodIn(workload="redis", name="late"))
    assert pend["status"] == "Pending"


def test_extender_is_ignorable_when_unreachable():
    cl = Cluster([{"name": "a", "instance_type": "m5.large"}], "http://127.0.0.1:9", timeout_s=0.2)
    p = cl.schedule(PodIn(workload="redis", scheduler_name="noisy-neighbour-scheduler"))
    assert p["status"] == "Running" and "extender ignored" in p["note"]


def test_service_endpoints(monkeypatch):
    monkeypatch.setenv("NN_PREDICTOR_URL", "http://127.0.0.1:9")
    c = TestClient(create_app())
    assert c.get("/healthz").json()["simulated"] is True
    r = c.post("/pods", json={"workload": "redis", "load_frac": 0.6, "name": "r1"})
    assert r.status_code == 201 and r.json()["status"] == "Running"
    assert c.post("/pods", json={"workload": "redis", "name": "r1"}).status_code == 409
    assert c.post("/pods", json={"workload": "nope"}).status_code == 422
    m = c.get("/pods/r1/measure").json()
    assert 0.8 < m["slowdown"] < 1.3
    assert "nn_sim_node_signal" in c.get("/metrics").text
    assert c.delete("/pods/r1").status_code == 204
