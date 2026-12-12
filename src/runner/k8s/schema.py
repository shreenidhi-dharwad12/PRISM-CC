"""Column names shared by the collector (writer) and the ML code (reader)."""

# Measured per workload when it runs alone (a "fingerprint").
# Container-level: cpu_cores, mem_mb, net_mbps, disk_mbps
# Node-level change vs. an idle node: psi_*, sched_wait, llc_miss_mps
FP_FIELDS = [
    "cpu_cores",
    "mem_mb",
    "net_mbps",
    "disk_mbps",
    "psi_cpu",
    "psi_mem",
    "psi_io",
    "sched_wait",
    "llc_miss_mps",
]

# Node state as the scheduler would see it right before placing the pod.
NODE_FIELDS = [
    "cpu_util",
    "mem_util",
    "psi_cpu",
    "psi_mem",
    "psi_io",
    "sched_wait",
    "net_mbps",
    "disk_mbps",
    "llc_miss_mps",
    "ipc",
]

# Only available when node-exporter runs with --collector.perf
PERF_FIELDS = {"llc_miss_mps", "ipc"}

# One row per run in data/runs.csv
RUN_COLUMNS = (
    [
        "run_id",
        "kind",          # "solo" or "coloc"
        "target",
        "load_frac",
        "rps",
        "neighbours",    # JSON list of fingerprint keys, e.g. ["stress-cache@2", "nginx"]
        "node",
        "t_pre_start",
        "t_pre_end",
        "t_load_start",
        "t_load_end",
        "p50_ms",
        "p90_ms",
        "p99_ms",
        "mean_ms",
        "errors",
        "count",
        "rps_achieved",
        "pattern",
    ]
    + [f"pre_{f}" for f in NODE_FIELDS]
    + [f"dur_{f}" for f in NODE_FIELDS]
)


def fp_key(app, intensity=None):
    """Fingerprint key: 'stress-cache@2' for a neighbour at intensity 2, 'nginx' otherwise."""
    return f"{app}@{intensity}" if intensity not in (None, "", 0) else app


def split_key(key):
    if "@" in key:
        app, n = key.rsplit("@", 1)
        return app, int(n)
    return key, None
