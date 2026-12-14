"""Reads workloads/catalog.yaml and renders Kubernetes manifests from the templates."""
import os
import re

import jinja2
import yaml

from .schema import fp_key

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
WORKLOADS = os.environ.get("PRISM_WORKLOADS_DIR", os.path.join(REPO, "workloads"))


def _mem_mb(s):
    """'512Mi' -> 512.0, '1Gi' -> 1024.0"""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(Mi|Gi|M|G)?", str(s))
    if not m:
        raise ValueError(f"can't parse memory {s!r}")
    v, unit = float(m.group(1)), m.group(2) or "Mi"
    return v * (1024 if unit in ("Gi", "G") else 1)


class Catalog:
    def __init__(self, path=None, registry=None, tag=None):
        path = path or os.path.join(WORKLOADS, "catalog.yaml")
        with open(path) as f:
            self.raw = yaml.safe_load(f)
        self.registry = registry or os.environ.get("PRISM_REGISTRY") or self.raw["registry"]
        self.tag = tag or os.environ.get("PRISM_TAG") or str(self.raw.get("image_tag", "0.1"))
        self.targets = self.raw["targets"]
        self.neighbours = self.raw["neighbours"]
        # YAML manifests require YAML-safe values, not HTML escaping.
        self.env = jinja2.Environment(  # noqa: S701  # nosemgrep: python.jinja2.security.audit.missing-autoescape-disabled.missing-autoescape-disabled
            loader=jinja2.FileSystemLoader(os.path.join(WORKLOADS, "templates")),
            undefined=jinja2.StrictUndefined,
            keep_trailing_newline=True,
        )

    def image(self, s):
        return s.replace("{registry}", self.registry).replace("{tag}", self.tag)

    # ---- targets ------------------------------------------------------------------

    def target_manifest(self, app, name, run_id, namespace, node_name=None,
                        scheduler_name=None, load_frac=0.6):
        t = self.targets[app]
        load = t["load"]
        return self.env.get_template("target.yaml.j2").render(
            name=name,
            app=app,
            run_id=run_id,
            namespace=namespace,
            node_name=node_name,
            scheduler_name=scheduler_name,
            image=self.image(t["image"]),
            port=t["port"],
            env=t.get("env") or {},
            cpu=t["resources"]["cpu"],
            memory=t["resources"]["memory"],
            load_mode=load["mode"],
            health_path="/healthz" if t["image"].startswith("{registry}") else load.get("path", "/"),
            scratch=t.get("scratch", False),
            load_frac=load_frac,
        )

    def target_requests(self, app):
        r = self.targets[app]["resources"]
        return {"req_cpu": float(r["cpu"]), "req_mem_mb": _mem_mb(r["memory"])}

    # ---- neighbours ---------------------------------------------------------------

    def neighbour_keys(self, apps=None):
        keys = []
        for app, spec in self.neighbours.items():
            if apps and app not in apps:
                continue
            for n in spec["intensities"]:
                keys.append(fp_key(app, n))
        return keys

    def neighbour_requests(self, app, n):
        spec = self.neighbours[app]
        cpu = float(spec.get("cpu_request_per_unit", 0.25)) * n
        mem = _mem_mb(spec.get("memory_per_unit", "256Mi")) * n
        return {"req_cpu": cpu, "req_mem_mb": mem}

    def neighbour_manifest(self, app, n, name, run_id, namespace, node_name, iperf_server=None):
        spec = self.neighbours[app]

        def fill(items):
            out = []
            for x in items or []:
                x = str(x).replace("{n}", str(n))
                if "{iperf_server}" in x:
                    if not iperf_server:
                        raise ValueError(f"{app} needs an iperf server")
                    x = x.replace("{iperf_server}", iperf_server)
                out.append(x)
            return out

        req = self.neighbour_requests(app, n)
        return self.env.get_template("neighbour.yaml.j2").render(
            name=name,
            app=app,
            intensity=n,
            run_id=run_id,
            namespace=namespace,
            node_name=node_name,
            image=self.image(spec["image"]),
            command=fill(spec.get("command")),
            args=fill(spec.get("args")),
            cpu=f"{int(req['req_cpu'] * 1000)}m",
            memory=f"{int(req['req_mem_mb'])}Mi",
            scratch=spec.get("scratch", False),
        )

    def needs_iperf(self, app):
        return bool(self.neighbours.get(app, {}).get("needs_iperf_server"))

    # ---- helpers ------------------------------------------------------------------

    def loadgen_args(self, app, service, rps, duration, pattern="constant", warmup=5):
        t = self.targets[app]
        load = t["load"]
        procs = int(self.raw.get("loadgen", {}).get("procs", 2))
        args = ["--mode", load["mode"], "--rps", str(rps), "--duration", str(duration),
                "--warmup", str(warmup), "--procs", str(procs), "--pattern", pattern]
        if load["mode"] == "http":
            args += ["--url", f"http://{service}:{t['port']}{load.get('path', '/')}"]
        else:
            args += ["--host", service, "--port", str(t["port"])]
        return args

    def loadgen_manifest(self, name, run_id, namespace, args):
        lg = self.raw.get("loadgen", {})
        return self.env.get_template("loadgen-job.yaml.j2").render(
            name=name, run_id=run_id, namespace=namespace,
            image=self.image(lg.get("image", "{registry}/loadgen:{tag}")),
            procs=int(lg.get("procs", 2)), args=args,
        )

    def iperf_manifest(self, name, run_id, namespace):
        img = self.neighbours.get("net-iperf", {}).get("image", "{registry}/stress:{tag}")
        return self.env.get_template("iperf-server.yaml.j2").render(
            name=name, run_id=run_id, namespace=namespace, image=self.image(img))
