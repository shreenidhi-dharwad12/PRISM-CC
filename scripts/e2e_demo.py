"""End-to-end check against running services (scripts/dev-up.sh or docker compose).

Drives the system only through its public HTTP and WebSocket interfaces, as a user would:
login -> probe workloads -> run an experiment -> build a dataset -> train models A-D ->
activate the best -> schedule pods with both schedulers -> measure outcomes -> online A/B.

    python scripts/e2e_demo.py [--api http://localhost:8000] [--quick]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time

import httpx
import websockets

ok = True


def step(msg):
    print(f"\n== {msg}", flush=True)


def check(cond, msg):
    global ok
    print(("  PASS " if cond else "  FAIL ") + msg, flush=True)
    ok &= bool(cond)


def wait(fn, what, timeout=900, every=1.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = fn()
        if v:
            return v
        time.sleep(every)
    raise SystemExit(f"timed out waiting for {what}")


async def collect_events(url: str, token: str, sink: list, stop: asyncio.Event):
    async with websockets.connect(f"{url}?token={token}") as ws:
        while not stop.is_set():
            try:
                sink.append(json.loads(await asyncio.wait_for(ws.recv(), 0.5)))
            except TimeoutError:
                pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--email", default="researcher@nn.local")
    ap.add_argument("--password", default="researcher-pass")
    ap.add_argument("--quick", action="store_true", help="smaller campaign")
    ap.add_argument("--predictor-pidfile", help="if given, the predictor is stopped at the end to test fail-open")
    a = ap.parse_args()
    c = httpx.Client(base_url=a.api + "/api/v1", timeout=60)

    step("login")
    r = c.post("/auth/login", json={"email": a.email, "password": a.password})
    check(r.status_code == 200, f"login as {a.email}")
    tok = r.json()["access_token"]
    c.headers["Authorization"] = f"Bearer {tok}"
    events: list = []
    stop = asyncio.Event()
    loop = asyncio.new_event_loop()
    import threading
    ws_url = a.api.replace("http", "ws", 1) + "/api/v1/ws/events"
    th = threading.Thread(target=lambda: loop.run_until_complete(collect_events(ws_url, tok, events, stop)), daemon=True)
    th.start()

    step("fingerprint every workload (short probe)")
    jobs = c.post("/workloads/probe-all").json()["jobs"]
    wait(lambda: all(c.get(f"/jobs/{j}").json()["status"] in ("done", "failed") for j in jobs), "probes")
    wl = c.get("/workloads").json()
    check(all(w["fingerprint"] for w in wl), f"{len(wl)} workloads fingerprinted")

    step("experiment campaign")
    targets = ["nginx", "redis", "probe-cpu", "probe-mem", "probe-io", "ml-infer", "online-boutique"]
    mixes = [["stress-cpu@1"], ["stress-cache@1"], ["stress-cache@2"], ["stress-stream@1"], ["stress-stream@2"], ["stress-hdd@1"],
             ["numpy-batch@1"], ["stress-vm@1", "stress-cpu@1"], ["stress-cache@1", "numpy-batch@1"], ["net-iperf@1"]]
    plan = {"targets": targets, "neighbour_mixes": mixes[:6] if a.quick else mixes, "load_fracs": [0.3, 0.6, 0.85],
            "nodes": ["exp-1", "exp-2"], "repeats": 2, "solo_repeats": 3, "duration_s": 60}
    exp = c.post("/experiments", json={"name": f"e2e-{int(time.time())}", "plan": plan}).json()
    check(exp["status"] == "draft", f"experiment created with {exp['planned_runs']} planned runs")
    c.post(f"/experiments/{exp['id']}/start")
    t0 = time.time()
    exp = wait(lambda: (e := c.get(f"/experiments/{exp['id']}").json())["status"] in ("done", "failed") and e, "experiment", every=2)
    check(exp["status"] == "done" and exp["done_runs"] == exp["planned_runs"], f"{exp['done_runs']} runs measured in {time.time() - t0:.0f} s")
    check(any(e["type"] == "run.completed" for e in events), f"live progress events received over WebSocket ({sum(e['type'] == 'run.completed' for e in events)})")

    step("dataset")
    ds = c.post("/datasets", json={"experiment_ids": [exp["id"]]}).json()
    ds = wait(lambda: (d := c.get(f"/datasets/{ds['id']}").json())["status"] != "building" and d, "dataset")
    check(ds["status"] == "ready", f"dataset {ds['version']} with {ds['row_count']} rows at {ds['s3_uri']}")
    url = c.get(f"/datasets/{ds['id']}/download").json()["url"]
    check(httpx.get(url).status_code == 200, "presigned S3 download works")

    step("train models A, B, C, D")
    models = [c.post("/models/train", json={"family": f, "dataset_id": ds["id"]}).json() for f in "ABCD"]
    t0 = time.time()
    models = wait(lambda: (ms := [c.get(f"/models/{m['id']}").json() for m in models]) and all(m["status"] != "training" for m in ms) and ms,
                  "training", timeout=1800, every=3)
    for m in models:
        ev = {e["protocol"]: e for e in m["evaluations"]}
        lo = ev.get("loao", {})
        check(m["status"] == "ready", f"{m['family']} {m['name']}: LOAO mae {lo.get('mae', 0):.3f}, spearman {lo.get('spearman', 0):.2f}, "
                                      f"pairwise {lo.get('pairwise_acc', 0):.1%}, coverage {lo.get('coverage_90', 0):.1%} ({m['train_seconds']} s)")
    print(f"  (all four trained in {time.time() - t0:.0f} s on two workers)")
    lb = c.get("/evaluations/leaderboard?protocol=loao").json()["items"]
    best = lb[0]
    print("  leaderboard (LOAO):", ", ".join(f"{r['family']} {r['pairwise_acc']:.3f}" for r in lb))

    step(f"activate the best model ({best['family']}) - predictor hot-swaps it")
    c.post(f"/models/{best['model_id']}/activate")
    wait(lambda: (c.get("/predictor/info").json().get("active_model") or {}).get("model_id") == best["model_id"], "predictor reload", timeout=60)
    check(True, "predictor serves the new model without restart")

    step("live scheduling through the extender")
    c.post("/cluster/reset")
    for w in ["stress-stream@2", "stress-cache@2", "numpy-batch@1"]:
        c.post("/cluster/pods", json={"workload": w, "scheduler": "default-scheduler"})
    ex = c.post("/cluster/explain", json={"workload": "probe-mem", "load_frac": 0.6}).json()
    print("  predicted for probe-mem:", ", ".join(f"{x['node']} mean {x['mean']:.2f} upper {x['upper']:.2f} score {x['score']}" for x in ex["candidates"]))
    p = c.post("/cluster/pods", json={"workload": "probe-mem", "load_frac": 0.6, "scheduler": "noisy-neighbour-scheduler"}).json()
    best_node = max(ex["candidates"], key=lambda x: x["score"])["node"]
    check(p["status"] == "Running" and p["scores"][p["node"]]["extender"] is not None, f"pod {p['name']} placed on {p['node']} with extender scores {({k: v['extender'] for k, v in p['scores'].items()})}")
    check(p["node"] == best_node or p["scores"][p["node"]]["extender"] == p["scores"][best_node]["extender"], "placement follows the prediction")
    d = wait(lambda: (x := c.get("/decisions?limit=20").json()["items"]) and next((i for i in x if i["pod_name"] == p["name"] and i["outcome"]), None),
             "decision + outcome", timeout=60)
    check(not d["fallback"], f"decision recorded: chosen {d['chosen_node']}, latency {d['latency_ms']:.1f} ms")
    check(d["outcome"] is not None, f"outcome measured: slowdown {d['outcome']['observed_slowdown']:.3f} vs predicted upper {d['outcome']['predicted_upper']:.3f}")
    check(any(e["type"] == "decision.created" for e in events), "decision events pushed to the dashboard")

    step("online A/B against the default scheduler")
    ab = c.post("/abtests", json={"name": "e2e-ab", "sequences": 30}).json()
    res = wait(lambda: (x := c.get(f"/abtests/{ab['id']}").json())["status"] in ("done", "failed") and x, "A/B", timeout=600, every=2)
    s = res["results"]["summary"]
    check(res["status"] == "done", f"default mean {s['default']['mean']:.3f} / p95 {s['default']['p95']:.3f}  vs  ours mean {s['nn']['mean']:.3f} / p95 {s['nn']['p95']:.3f}")
    print(f"  improvement: mean {s['mean_improvement_pct']:.1f}%, p95 {s['p95_improvement_pct']:.1f}%, SLO violations {s['default']['slo_violation_rate']:.1%} -> {s['nn']['slo_violation_rate']:.1%}, "
          f"better/same/worse {s['better']}/{s['same']}/{s['worse']}, Wilcoxon p={s['wilcoxon_p']}")

    ov = c.get("/overview").json()
    check(ov["decisions_last_hour"] > 0, f"overview: {ov['decisions_last_hour']} decisions, p95 extender {ov['extender_p95_ms']} ms, fallback rate {ov['fallback_rate']}")

    if a.predictor_pidfile:
        step("fail-open: stop the predictor, scheduling must continue")
        import os
        import signal
        os.kill(int(open(a.predictor_pidfile).read()), signal.SIGTERM)
        time.sleep(2)
        p = c.post("/cluster/pods", json={"workload": "redis", "load_frac": 0.5, "scheduler": "noisy-neighbour-scheduler"}).json()
        check(p["status"] == "Running" and "extender ignored" in (p.get("note") or ""), f"pod {p['name']} still placed on {p['node']} ({p.get('note')})")
        print("  (restart the predictor with scripts/dev-up.sh)")

    stop.set()
    print("\nRESULT:", "ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
