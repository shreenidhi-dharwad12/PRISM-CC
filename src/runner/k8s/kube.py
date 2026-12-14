"""Thin wrapper around kubectl.

Shelling out to kubectl keeps this readable and means the commands can be copied
into a terminal when something needs debugging. Set dry_run=True to only print.
"""
import json
import shlex
import subprocess
import time


class KubeError(RuntimeError):
    pass


class Kube:
    def __init__(self, namespace="prism-lab", context=None, dry_run=False, verbose=False):
        self.ns = namespace
        self.context = context
        self.dry_run = dry_run
        self.verbose = verbose

    def _cmd(self, args):
        base = ["kubectl"]
        if self.context:
            base += ["--context", self.context]
        return base + args

    def run(self, args, input=None, check=True, timeout=300):
        cmd = self._cmd(args)
        if self.verbose or self.dry_run:
            print("$", " ".join(shlex.quote(c) for c in cmd))
        if self.dry_run:
            return ""
        p = subprocess.run(cmd, input=input, capture_output=True, text=True, timeout=timeout)
        if check and p.returncode != 0:
            raise KubeError(f"{' '.join(cmd)}\n{p.stderr.strip()}")
        return p.stdout

    # ---- objects ------------------------------------------------------------------

    def apply(self, manifest):
        if self.dry_run:
            print(manifest)
        return self.run(["apply", "-f", "-"], input=manifest)

    def delete_run(self, run_id, wait=True):
        """Delete everything labelled with this run id."""
        self.run(["-n", self.ns, "delete", "deploy,pod,svc,job", "-l", f"prism.lab/run={run_id}",
                  "--ignore-not-found", f"--wait={'true' if wait else 'false'}",
                  "--grace-period=1"], check=False, timeout=180)

    def delete_all(self):
        self.run(["-n", self.ns, "delete", "deploy,pod,svc,job", "-l", "prism.lab/run",
                  "--ignore-not-found", "--grace-period=1"], check=False, timeout=300)

    # ---- waiting ------------------------------------------------------------------

    def wait_pods_ready(self, selector, timeout=180):
        self.run(["-n", self.ns, "wait", "--for=condition=Ready", "pod", "-l", selector,
                  f"--timeout={timeout}s"], timeout=timeout + 30)

    def wait_rollout(self, deployment, timeout=180):
        self.run(["-n", self.ns, "rollout", "status", f"deploy/{deployment}", f"--timeout={timeout}s"],
                 timeout=timeout + 30)

    def wait_job(self, job, timeout):
        """Wait until the job completes or fails. Returns True on success."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.dry_run:
                return True
            out = self.run(["-n", self.ns, "get", "job", job, "-o", "json"], check=False)
            if out:
                st = json.loads(out).get("status", {})
                if st.get("succeeded"):
                    return True
                if st.get("failed"):
                    return False
            time.sleep(3)
        return False

    # ---- reading ------------------------------------------------------------------

    def job_logs(self, job):
        return self.run(["-n", self.ns, "logs", f"job/{job}", "--tail=50"], check=False)

    def pod_node(self, selector):
        """Node a pod (matched by label selector) ended up on, or None if it isn't scheduled yet."""
        out = self.run(["-n", self.ns, "get", "pod", "-l", selector, "-o", "json"], check=False)
        if not out:
            return None
        items = json.loads(out).get("items", [])
        for it in items:
            node = it.get("spec", {}).get("nodeName")
            if node:
                return node
        return None

    def pod_name(self, selector):
        out = self.run(["-n", self.ns, "get", "pod", "-l", selector, "-o", "jsonpath={.items[0].metadata.name}"],
                       check=False)
        return out.strip() or None

    def nodes(self, role):
        out = self.run(["get", "nodes", "-l", f"prism.lab/role={role}", "-o", "jsonpath={.items[*].metadata.name}"])
        return out.split()

    def configmap_from_file(self, name, namespace, key, path):
        """Create or update a ConfigMap holding one file."""
        manifest = self.run(["-n", namespace, "create", "configmap", name, f"--from-file={key}={path}",
                             "--dry-run=client", "-o", "yaml"])
        return self.apply(manifest)
