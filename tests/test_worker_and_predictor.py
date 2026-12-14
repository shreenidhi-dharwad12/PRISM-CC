"""Job queue semantics, the predictor (extender) and the online A/B driver."""
import threading
import time
import uuid

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from predictor.main import create_app, to_score
from prism_core.db import engine, session_scope
from prism_core.models import Job, SchedulingDecision
from worker import main as W


# ------------------------------------------------------------------------- queue
def _job(kind="probe", payload=None, **kw):
    with session_scope() as s:
        j = Job(kind=kind, payload=payload or {}, **kw)
        s.add(j)
        s.flush()
        return j.id


def test_skip_locked_claims_each_job_once():
    with engine().begin() as c:
        c.execute(text("DELETE FROM jobs WHERE status='queued'"))
    ids = {_job() for _ in range(6)}
    got, lock = [], threading.Lock()

    def worker():
        while True:
            row = W.claim()
            if row is None:
                return
            with lock:
                got.append(row.id)

    ts = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(got) == sorted(ids) and len(got) == len(set(got))


def test_bad_input_fails_without_retry_and_infra_error_retries(monkeypatch):
    jid = _job("probe", {"workload_id": str(uuid.uuid4())})
    W.execute(jid, "probe", {"workload_id": str(uuid.uuid4())})
    with session_scope() as s:
        j = s.get(Job, jid)
        assert j.status == "failed" and "ValueError" in j.error

    def boom(payload, hb):
        raise ConnectionError("database went away")
    monkeypatch.setitem(W.HANDLERS, "flaky", boom)
    jid = _job("flaky", attempts=1, max_attempts=3)
    W.execute(jid, "flaky", {})
    with session_scope() as s:
        assert s.get(Job, jid).status == "queued"       # retried later


def test_stale_running_jobs_are_requeued():
    jid = _job("probe", status="running", attempts=1)
    with engine().begin() as c:
        c.execute(text("UPDATE jobs SET heartbeat_at = now() - interval '1 hour' WHERE id = :i"), {"i": jid})
    assert W.requeue_stale() >= 1
    with session_scope() as s:
        assert s.get(Job, jid).status == "queued"
    with engine().begin() as c:
        c.execute(text("DELETE FROM jobs WHERE id = :i"), {"i": jid})


# --------------------------------------------------------------------- predictor
class FakeSource:
    def __init__(self, nodes, pods):
        self._nodes, self._pods = nodes, pods

    def all_nodes(self):
        return self._nodes

    def all_pods(self):
        return self._pods


def _args(workload="redis", nodes=("exp-1", "exp-2"), lf="0.6"):
    return {"Pod": {"metadata": {"name": f"p-{uuid.uuid4().hex[:5]}", "uid": "u1", "labels": {"prism/workload": workload, "prism/load-frac": lf}}},
            "NodeNames": list(nodes)}


def test_score_mapping():
    assert to_score(1.0) == 10 and to_score(2.0) == 5 and to_score(3.0) == 0 and to_score(4.0) == 0 and to_score(0.9) == 10
    assert to_score(1.5) > to_score(1.8) > to_score(2.4)


def test_fail_open_without_model():
    from predictor.sources import State
    app = create_app(State(FakeSource({}, [])), start_background=False)
    app.state.holder.current = None
    c = TestClient(app)
    r = c.post("/extender/prioritize", json=_args())
    assert r.status_code == 200 and r.json() == [{"Host": "exp-1", "Score": 5}, {"Host": "exp-2", "Score": 5}]
    assert c.post("/extender/prioritize", content=b"not json").status_code == 400


@pytest.fixture()
def predictor(trained):
    """Predictor with the active model from the API workflow and a fake cluster where exp-1 is noisy."""
    from predictor.sources import State
    from simcluster.engine import Simulator
    sim = Simulator()
    noisy = [("stress-stream@2", None), ("stress-cache@2", None)]
    nodes = {"exp-1": {"name": "exp-1", "instance_type": "m5.large", "cores": 2, "mem_gb": 8, "signals": sim.node_signals(noisy, "m5.large")},
             "exp-2": {"name": "exp-2", "instance_type": "c5.large", "cores": 2, "mem_gb": 4, "signals": sim.node_signals([], "c5.large")}}
    pods = [{"name": "nb1", "workload": "stress-stream@2", "node": "exp-1"}, {"name": "nb2", "workload": "stress-cache@2", "node": "exp-1"}]
    app = create_app(State(FakeSource(nodes, pods)), start_background=False)
    app.state.holder.reload(force=True)
    return app


def test_predictor_prefers_the_quiet_node(predictor):
    c = TestClient(predictor)
    scores = {h["Host"]: h["Score"] for h in c.post("/extender/prioritize", json=_args("probe-mem")).json()}
    assert scores["exp-2"] > scores["exp-1"]
    info = c.get("/info").json()
    assert info["active_model"]["family"] in "ABCD"
    ex = c.post("/explain", json={"workload": "probe-mem", "load_frac": 0.6}).json()
    assert {x["node"] for x in ex["candidates"]} == {"exp-1", "exp-2"}
    assert "prism_extender_decisions_total" in c.get("/metrics").text


def test_unknown_workload_falls_back(predictor):
    c = TestClient(predictor)
    r = c.post("/extender/prioritize", json=_args("never-probed"))
    assert all(h["Score"] == 5 for h in r.json())


def test_decisions_are_written_asynchronously(predictor):
    w = predictor.state.writer
    w.start()
    c = TestClient(predictor)
    a = _args("redis")
    c.post("/extender/prioritize", json=a)
    name = a["Pod"]["metadata"]["name"]
    for _ in range(50):
        with session_scope() as s:
            d = s.scalar(select(SchedulingDecision).where(SchedulingDecision.pod_name == name))
        if d:
            break
        time.sleep(0.1)
    assert d is not None and not d.fallback and d.chosen_node in ("exp-1", "exp-2") and len(d.candidates) == 2


def test_admin_reload_needs_token(predictor):
    c = TestClient(predictor)
    assert c.post("/admin/reload").status_code == 403


# ------------------------------------------------------------------- online A/B
def test_online_ab_improves_over_default(predictor):
    """Full scheduling loop: simulated kube-scheduler -> HTTP extender (predictor) -> placement -> measured slowdown."""
    from evaluation.online_ab import run_ab
    from predictor.sources import State
    from simcluster.service import Cluster

    cl = Cluster([{"name": "exp-1", "instance_type": "m5.large"}, {"name": "exp-2", "instance_type": "c5.large"}], "http://predictor")
    pred = TestClient(create_app(State(cl_source(cl)), start_background=False))
    pred.app.state.holder.current = predictor.state.holder.current
    cl.http = pred   # route the scheduler's extender calls into the predictor app

    class Client:
        simulated = True
        def reset(self): cl.pods.clear(); pred.app.state.state.cache.clear()
        def create_pod(self, w, lf, sched, name=None):
            from simcluster.service import PodIn
            p = cl.schedule(PodIn(workload=w, load_frac=lf, scheduler_name=sched, name=name))
            pred.app.state.state.cache.clear()
            return p
        def measure(self, name): return cl.measure(name)

    res = run_ab({"sequences": 10, "seed": 5}, client=Client())
    s = res["summary"]
    assert s["nn"]["n"] == s["default"]["n"] >= 20
    assert s["nn"]["mean"] < s["default"]["mean"], s
    assert s["extender_fallbacks"] == 0


def cl_source(cl):
    class Src:
        def all_nodes(self):
            return {n: cl.node_view(n) for n in cl.nodes}

        def all_pods(self):
            return list(cl.pods.values())
    return Src()


def test_simulator_noise_is_deterministic_per_pod():
    from simcluster.service import Cluster, PodIn
    cl = Cluster([{"name": "a", "instance_type": "m5.large"}], None)
    cl.schedule(PodIn(workload="redis", name="r"))
    assert cl.measure("r") == cl.measure("r")
    assert np.isfinite(cl.measure("r")["slowdown"])
