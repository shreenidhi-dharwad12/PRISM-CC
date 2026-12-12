"""PromQL for every signal we use, and a tiny Prometheus client.

All node-exporter series carry a `node` label (see cluster/monitoring/values.yaml).
Each query is evaluated as a range query over a window and averaged, both in the
collector and in the predictor, so the numbers are comparable.
"""
import math
import time

import requests

RATE_WINDOW = "30s"

_NODE = 'node="{node}"'
_NET_DEV = 'device!~"lo|veth.*|cni.*|flannel.*|cali.*|docker.*|cilium.*|vxlan.*"'

NODE_QUERIES = {
    "cpu_util": '1 - avg(rate(node_cpu_seconds_total{%s,mode="idle"}[{w}]))' % _NODE,
    "mem_util": "1 - sum(node_memory_MemAvailable_bytes{%s}) / sum(node_memory_MemTotal_bytes{%s})" % (_NODE, _NODE),
    "psi_cpu": "sum(rate(node_pressure_cpu_waiting_seconds_total{%s}[{w}]))" % _NODE,
    "psi_mem": "sum(rate(node_pressure_memory_waiting_seconds_total{%s}[{w}]))" % _NODE,
    "psi_io": "sum(rate(node_pressure_io_waiting_seconds_total{%s}[{w}]))" % _NODE,
    # average fraction of time a runnable task waited for a CPU, per CPU
    "sched_wait": (
        "sum(rate(node_schedstat_waiting_seconds_total{%s}[{w}])) "
        '/ count(node_cpu_seconds_total{%s,mode="idle"})' % (_NODE, _NODE)
    ),
    "net_mbps": (
        "(sum(rate(node_network_receive_bytes_total{%s,%s}[{w}])) "
        "+ sum(rate(node_network_transmit_bytes_total{%s,%s}[{w}]))) * 8 / 1e6" % (_NODE, _NET_DEV, _NODE, _NET_DEV)
    ),
    "disk_mbps": (
        "(sum(rate(node_disk_read_bytes_total{%s}[{w}])) "
        "+ sum(rate(node_disk_written_bytes_total{%s}[{w}]))) / 1e6" % (_NODE, _NODE)
    ),
    "llc_miss_mps": "sum(rate(node_perf_cache_misses_total{%s}[{w}])) / 1e6" % _NODE,
    "ipc": (
        "sum(rate(node_perf_instructions_total{%s}[{w}])) "
        "/ sum(rate(node_perf_cpucycles_total{%s}[{w}]))" % (_NODE, _NODE)
    ),
}

_POD = 'namespace="{ns}",pod="{pod}"'
_CTR = _POD + ',container!="",container!="POD"'

POD_QUERIES = {
    "cpu_cores": "sum(rate(container_cpu_usage_seconds_total{%s}[{w}]))" % _CTR,
    "mem_mb": "sum(container_memory_working_set_bytes{%s}) / 1e6" % _CTR,
    "net_mbps": (
        "(sum(rate(container_network_receive_bytes_total{%s}[{w}])) "
        "+ sum(rate(container_network_transmit_bytes_total{%s}[{w}]))) * 8 / 1e6" % (_POD, _POD)
    ),
    "disk_mbps": (
        "(sum(rate(container_fs_reads_bytes_total{%s}[{w}])) "
        "+ sum(rate(container_fs_writes_bytes_total{%s}[{w}]))) / 1e6" % (_CTR, _CTR)
    ),
}


def _fmt(template, **kw):
    # the queries contain PromQL braces, so we can't use str.format directly
    out = template
    for k, v in kw.items():
        out = out.replace("{" + k + "}", str(v))
    return out


class Prometheus:
    def __init__(self, url, timeout=10):
        self.url = url.rstrip("/")
        self.timeout = timeout

    def range_mean(self, expr, start, end, step=5):
        """Mean of a range query. NaN if Prometheus has no data for it."""
        if end - start < step:
            start = end - step
        r = requests.get(
            f"{self.url}/api/v1/query_range",
            params={"query": expr, "start": start, "end": end, "step": step},
            timeout=self.timeout,
        )
        r.raise_for_status()
        result = r.json()["data"]["result"]
        values = []
        for series in result:
            for _, v in series["values"]:
                try:
                    f = float(v)
                except ValueError:
                    continue
                if not math.isnan(f) and not math.isinf(f):
                    values.append(f)
        return sum(values) / len(values) if values else float("nan")

    def ok(self):
        try:
            r = requests.get(f"{self.url}/-/ready", timeout=self.timeout)
            return r.status_code == 200
        except requests.RequestException:
            return False

    def node_state(self, node, start, end, window=RATE_WINDOW):
        return {
            name: self.range_mean(_fmt(q, node=node, w=window), start, end)
            for name, q in NODE_QUERIES.items()
        }

    def node_state_now(self, node, lookback=30, window=RATE_WINDOW):
        now = time.time()
        return self.node_state(node, now - lookback, now, window)

    def pod_usage(self, namespace, pod, start, end, window=RATE_WINDOW):
        return {
            name: self.range_mean(_fmt(q, ns=namespace, pod=pod, w=window), start, end)
            for name, q in POD_QUERIES.items()
        }
