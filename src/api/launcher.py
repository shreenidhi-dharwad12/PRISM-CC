"""How a queued job gets executed.

queue    (default) a pool of worker processes/pods polls the jobs table
k8s-job  the API also creates a Kubernetes Job that runs exactly this job
         (`python -m worker.main --job <id>`), so heavy work gets its own pod and resources
"""
from __future__ import annotations

import logging

from prism_core.models import Job
from prism_core.settings import get_settings

log = logging.getLogger("prism.api.launcher")

JOB_RESOURCES = {"train": {"cpu": "1", "memory": "2Gi"}, "experiment": {"cpu": "250m", "memory": "512Mi"}}


def k8s_job_manifest(job: Job) -> dict:
    s = get_settings()
    res = JOB_RESOURCES.get(job.kind, {"cpu": "250m", "memory": "512Mi"})
    return {
        "apiVersion": "batch/v1", "kind": "Job",
        "metadata": {"name": f"prism-{job.kind}-{str(job.id)[:8]}", "namespace": s.k8s_system_namespace,
                     "labels": {"app.kubernetes.io/part-of": "prism", "prism/job-kind": job.kind}},
        "spec": {
            "backoffLimit": 2, "ttlSecondsAfterFinished": 3600,
            "template": {
                "metadata": {"labels": {"app": "prism-job", "prism/job-kind": job.kind}},
                "spec": {
                    "restartPolicy": "Never", "serviceAccountName": "prism-runner",
                    "tolerations": [{"key": "prism.lab/control", "operator": "Exists", "effect": "NoSchedule"}],
                    "nodeSelector": {"prism.lab/role": "control"},
                    "securityContext": {"runAsNonRoot": True, "runAsUser": 10001},
                    "containers": [{
                        "name": "job", "image": s.worker_image,
                        "command": ["python", "-m", "worker.main", "--job", str(job.id)],
                        "envFrom": [{"configMapRef": {"name": "prism-config"}}, {"secretRef": {"name": "prism-secrets"}}],
                        "resources": {"requests": res, "limits": {"memory": res["memory"]}},
                        "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": False},
                    }],
                },
            },
        },
    }


def launch(job: Job) -> None:
    if get_settings().job_launcher != "k8s-job":
        return
    try:
        from kubernetes import client, config
        try:
            config.load_incluster_config()
        except Exception:
            config.load_kube_config()
        client.BatchV1Api().create_namespaced_job(get_settings().k8s_system_namespace, k8s_job_manifest(job))
    except Exception as e:  # the queue worker will still pick the job up
        log.warning("could not create Kubernetes Job for %s, leaving it to the worker pool: %s", job.id, e)
