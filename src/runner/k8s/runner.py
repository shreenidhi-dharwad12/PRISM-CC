"""Executes runs on the cluster and records the results.

Everything for one run is labelled prism.lab/run=<run_id> so cleanup is a single
`kubectl delete -l`. Prometheus is queried *after* the run (once the last scrape
has landed) using the timestamps recorded during the run.
"""
import csv
import json
import math
import os
import time

from .schema import FP_FIELDS, NODE_FIELDS, RUN_COLUMNS, split_key

DEFAULT_TIMING = {
    "warmup_s": 30,        # neighbours running before we look at the node
    "pre_window_s": 45,    # node state the scheduler would see
    "target_ready_s": 10,  # after the target reports Ready
    "load_s": 60,          # measured load
    "cooldown_s": 15,      # between runs
    "fp_window_s": 60,     # fingerprint measurement
    "scrape_lag_s": 20,    # wait before querying Prometheus about the last seconds
}

RATE_W = 30  # seconds, must match interference.signals.RATE_WINDOW


def parse_result(logs):
    """Pull the RESULT {...} line out of the load generator's logs."""
    for line in reversed(logs.splitlines()):
        line = line.strip()
        if line.startswith("RESULT "):
            return json.loads(line[len("RESULT "):])
    return None


def _w(start, end):
    """Shrink a window so every rate() point inside it only uses data from inside it."""
    return start + RATE_W, end


class Runner:
    def __init__(self, kube, prom, catalog, data_dir, node, timing=None, capacity=None):
        self.kube = kube
        self.prom = prom
        self.cat = catalog
        self.data_dir = data_dir
        self.node = node
        self.t = {**DEFAULT_TIMING, **(timing or {})}
        self.capacity = capacity or {}
        os.makedirs(data_dir, exist_ok=True)
        self.runs_path = os.path.join(data_dir, "runs.csv")
        self.fp_path = os.path.join(data_dir, "fingerprints.json")
        self.idle_path = os.path.join(data_dir, "idle.json")

    # ---- bookkeeping --------------------------------------------------------------

    def done_run_ids(self):
        if not os.path.exists(self.runs_path):
            return set()
        with open(self.runs_path) as f:
            return {row["run_id"] for row in csv.DictReader(f)}

    def _write_row(self, row):
        new = not os.path.exists(self.runs_path)
        with open(self.runs_path, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=RUN_COLUMNS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerow(row)

    def load_fingerprints(self):
        if os.path.exists(self.fp_path):
            with open(self.fp_path) as f:
                return json.load(f)
        return {}

    def save_fingerprint(self, key, fp):
        fps = self.load_fingerprints()
        fps[key] = fp
        with open(self.fp_path, "w") as f:
            json.dump(fps, f, indent=1, sort_keys=True)

    def rps_for(self, target, load_frac):
        cap = self.capacity.get(target)
        if not cap:
            raise SystemExit(f"no capacity for {target}; run `python -m collector calibrate` first")
        return round(cap * load_frac, 1)

    # ---- building blocks ----------------------------------------------------------

    def _sleep(self, s):
        if not self.kube.dry_run:
            time.sleep(s)

    def _deploy_target(self, app, name, run_id, load_frac):
        self.kube.apply(self.cat.target_manifest(app, name, run_id, self.kube.ns,
                                                 node_name=self.node, load_frac=load_frac))
        self.kube.wait_rollout(name)

    def _start_load(self, app, service, run_id, job, rps, duration, pattern="constant"):
        args = self.cat.loadgen_args(app, service, rps, duration, pattern)
        self.kube.apply(self.cat.loadgen_manifest(job, run_id, self.kube.ns, args))

    def _finish_load(self, job, duration):
        ok = self.kube.wait_job(job, timeout=duration + 180)
        res = parse_result(self.kube.job_logs(job)) if ok else None
        return res

    def start_neighbours(self, run_id, keys):
        iperf = None
        for i, key in enumerate(keys):
            app, n = split_key(key)
            name = f"nb{i}-{run_id}"
            if app in self.cat.targets:
                # another latency-sensitive app as the neighbour, with its own steady load
                self._deploy_target(app, name, run_id, 0.5)
                bg_rps = self.rps_for(app, 0.5)
                self._start_load(app, name, run_id, f"bg{i}-{run_id}", bg_rps, 86400)
                continue
            if self.cat.needs_iperf(app) and iperf is None:
                iperf = f"ip-{run_id}"
                self.kube.apply(self.cat.iperf_manifest(iperf, run_id, self.kube.ns))
                self.kube.wait_pods_ready(f"prism.lab/pod={iperf}")
            self.kube.apply(self.cat.neighbour_manifest(app, n, name, run_id, self.kube.ns, self.node,
                                                        iperf_server=iperf))
        if any(split_key(k)[0] not in self.cat.targets for k in keys):
            self.kube.wait_pods_ready(f"prism.lab/run={run_id},prism.lab/kind=neighbour", timeout=240)

    def node_window(self, start, end):
        return self.prom.node_state(self.node, *_w(start, end))

    # ---- one run ------------------------------------------------------------------

    def execute(self, spec):
        """Run one RunSpec and append it to runs.csv. Returns the row."""
        run_id = spec.run_id
        rps = self.rps_for(spec.target, spec.load_frac)
        row = {c: None for c in RUN_COLUMNS}
        row.update(run_id=run_id, kind=spec.kind, target=spec.target, load_frac=spec.load_frac,
                   rps=rps, neighbours=json.dumps(spec.neighbours), node=self.node, pattern=spec.pattern)
        try:
            self.start_neighbours(run_id, spec.neighbours)
            self._sleep(self.t["warmup_s"] if spec.neighbours else 5)

            row["t_pre_start"] = time.time()
            self._sleep(self.t["pre_window_s"])
            row["t_pre_end"] = time.time()

            tname = f"t-{run_id}"
            self._deploy_target(spec.target, tname, run_id, spec.load_frac)
            self._sleep(self.t["target_ready_s"])
            job = f"lg-{run_id}"
            self._start_load(spec.target, tname, run_id, job, rps, self.t["load_s"], spec.pattern)
            res = self._finish_load(job, self.t["load_s"])
            if res:
                for k in ("p50_ms", "p90_ms", "p99_ms", "mean_ms", "errors", "count", "rps_achieved"):
                    row[k] = res.get(k)
                row["t_load_start"], row["t_load_end"] = res.get("t_start"), res.get("t_end")
            else:
                print(f"  {run_id}: load generator failed, logs:\n{self.kube.job_logs(job)}")
        finally:
            self.kube.delete_run(run_id)

        self._sleep(max(self.t["cooldown_s"], self.t["scrape_lag_s"]))
        if not self.kube.dry_run and row["t_pre_start"]:
            pre = self.node_window(row["t_pre_start"], row["t_pre_end"])
            for f in NODE_FIELDS:
                row[f"pre_{f}"] = pre[f]
            if row["t_load_start"]:
                dur = self.node_window(row["t_load_start"], row["t_load_end"])
                for f in NODE_FIELDS:
                    row[f"dur_{f}"] = dur[f]
        self._write_row(row)
        return row

    # ---- idle node and fingerprints -----------------------------------------------

    def measure_idle(self):
        """Node state with nothing of ours running; fingerprints are deltas against it."""
        self.kube.delete_all()
        self._sleep(self.t["cooldown_s"])
        start = time.time()
        self._sleep(self.t["fp_window_s"])
        end = time.time()
        self._sleep(self.t["scrape_lag_s"])
        idle = self.node_window(start, end) if not self.kube.dry_run else {}
        with open(self.idle_path, "w") as f:
            json.dump({"node": self.node, "measured_at": end, "state": idle}, f, indent=1)
        return idle

    def _idle(self):
        if not os.path.exists(self.idle_path):
            return self.measure_idle()
        with open(self.idle_path) as f:
            return json.load(f)["state"]

    def _fingerprint_from(self, pod, start, end, requests):
        idle = self._idle()
        usage = self.prom.pod_usage(self.kube.ns, pod, *_w(start, end))
        node = self.node_window(start, end)
        fp = {k: usage.get(k, math.nan) for k in ("cpu_cores", "mem_mb", "net_mbps", "disk_mbps")}
        for f in ("psi_cpu", "psi_mem", "psi_io", "sched_wait", "llc_miss_mps"):
            a, b = node.get(f, math.nan), idle.get(f, math.nan)
            fp[f] = max(a - b, 0.0) if not (math.isnan(a) or math.isnan(b)) else math.nan
        fp.update(requests)
        fp["measured_at"] = end
        return {k: fp.get(k) for k in FP_FIELDS + ["req_cpu", "req_mem_mb", "measured_at"]}

    def fingerprint_target(self, app, load_frac=0.6):
        run_id = f"fp-{app}"[:40]
        name = f"t-{run_id}"
        rps = self.rps_for(app, load_frac)
        try:
            self._deploy_target(app, name, run_id, load_frac)
            self._sleep(self.t["target_ready_s"])
            job = f"lg-{run_id}"
            self._start_load(app, name, run_id, job, rps, self.t["fp_window_s"] + RATE_W)
            pod = self.kube.pod_name(f"prism.lab/pod={name}")
            res = self._finish_load(job, self.t["fp_window_s"] + RATE_W)
        finally:
            self.kube.delete_run(run_id)
        if self.kube.dry_run or not res:
            return None
        self._sleep(self.t["scrape_lag_s"])
        fp = self._fingerprint_from(pod, res["t_start"], res["t_end"], self.cat.target_requests(app))
        self.save_fingerprint(app, fp)
        return fp

    def fingerprint_neighbour(self, key):
        app, n = split_key(key)
        run_id = f"fp-{app}-{n}"
        try:
            self.start_neighbours(run_id, [key])
            self._sleep(15)
            start = time.time()
            self._sleep(self.t["fp_window_s"] + RATE_W)
            end = time.time()
            pod = f"nb0-{run_id}"
        finally:
            self.kube.delete_run(run_id)
        if self.kube.dry_run:
            return None
        self._sleep(self.t["scrape_lag_s"])
        fp = self._fingerprint_from(pod, start, end, self.cat.neighbour_requests(app, n))
        self.save_fingerprint(key, fp)
        return fp

    # ---- capacity -----------------------------------------------------------------

    def calibrate(self, app, start_rps=None, factor=1.5, step_s=20, max_steps=16):
        """Raise the request rate until the target clearly saturates.

        Saturated = the generator can't keep up (achieved < 95% of planned), errors > 1%,
        or P99 is more than 5x what it was at the lowest rate. Capacity is the last good rate.
        """
        mode = self.cat.targets[app]["load"]["mode"]
        rps = start_rps or (300 if mode == "redis" else 20)
        run_id = f"cal-{app}"[:40]
        name = f"t-{run_id}"
        good, p99_low = None, None
        try:
            self._deploy_target(app, name, run_id, 0.5)
            self._sleep(self.t["target_ready_s"])
            for i in range(max_steps):
                job = f"lg-{run_id}-{i}"
                self._start_load(app, name, run_id, job, rps, step_s)
                res = self._finish_load(job, step_s)
                if self.kube.dry_run:
                    return None
                if not res or res["p99_ms"] is None:
                    break
                p99_low = p99_low or res["p99_ms"]
                err = res["errors"] / max(res["count"], 1)
                print(f"  {app}: {rps:>8.1f} rps  p99={res['p99_ms']:.2f} ms  achieved={res['rps_achieved']}  err={err:.2%}")
                if res["rps_achieved"] < 0.95 * rps or err > 0.01 or res["p99_ms"] > 5 * p99_low:
                    break
                good = rps
                rps = round(rps * factor, 1)
        finally:
            self.kube.delete_run(run_id)
        return good
