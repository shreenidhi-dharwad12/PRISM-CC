"""Static checks of the cloud configuration (Kubernetes manifests, Terraform, Compose).

These cannot replace `terraform validate` or a real cluster, but they catch the mistakes
that would break the deployment or weaken its security.
"""
import glob
import os
import re

import hcl2
import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K8S = os.path.join(ROOT, "deploy", "k8s")


def docs():
    out = []
    for f in sorted(glob.glob(os.path.join(K8S, "*.yaml"))):
        for d in yaml.safe_load_all(open(f)):
            if d and d.get("kind") != "Kustomization":
                out.append((os.path.basename(f), d))
    return out


def _clean(x):
    """python-hcl2 keeps the quotes of string literals and labels; strip them."""
    if isinstance(x, dict):
        return {_clean(k): _clean(v) for k, v in x.items() if k not in ("__is_block__", "__comments__")}
    if isinstance(x, list):
        return [_clean(v) for v in x]
    if isinstance(x, str) and len(x) >= 2 and x[0] == x[-1] == '"':
        return x[1:-1]
    return x


def tf():
    merged: dict = {}
    for f in glob.glob(os.path.join(ROOT, "infra", "terraform", "*.tf")):
        with open(f) as fh:
            for k, v in _clean(hcl2.load(fh)).items():
                merged.setdefault(k, []).extend(v if isinstance(v, list) else [v])
    return merged


def test_all_manifests_parse_and_are_listed_in_kustomization():
    k = yaml.safe_load(open(os.path.join(K8S, "kustomization.yaml")))
    files = {os.path.basename(f) for f in glob.glob(os.path.join(K8S, "*.yaml"))} - {"kustomization.yaml", "secret.example.yaml"}
    assert set(k["resources"]) == files
    assert len(docs()) > 30


def test_workloads_are_hardened_and_on_the_control_node():
    for f, d in docs():
        if d["kind"] not in ("Deployment", "Job"):
            continue
        spec = d["spec"]["template"]["spec"]
        assert spec.get("nodeSelector", {}).get("prism.lab/role") == "control", f"{f} {d['metadata']['name']}"
        assert spec.get("securityContext", {}).get("runAsNonRoot") is True, d["metadata"]["name"]
        for c in spec["containers"]:
            assert c["securityContext"]["allowPrivilegeEscalation"] is False
            assert "requests" in c["resources"], c["name"]


def test_secrets_are_not_in_configmaps():
    for _, d in docs():
        if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "prism-config":
            for k in d["data"]:
                assert not re.search("SECRET|PASSWORD|DATABASE_URL", k), k


def test_scheduler_extender_points_at_the_predictor_and_fails_open():
    cm = next(d for _, d in docs() if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "prism-scheduler-config")
    cfg = yaml.safe_load(cm["data"]["config.yaml"])
    ext = cfg["extenders"][0]
    assert cfg["profiles"][0]["schedulerName"] == "prism-scheduler"
    assert ext["ignorable"] is True and ext["httpTimeout"] == "2s" and ext["weight"] == 5
    assert ext["urlPrefix"].startswith("http://prism-predictor.prism-system.svc.cluster.local:8000/")
    svc = next(d for _, d in docs() if d["kind"] == "Service" and d["metadata"]["name"] == "prism-predictor")
    assert svc["spec"]["ports"][0]["port"] == 8000
    # the predictor serves <urlPrefix>/<prioritizeVerb>
    from predictor.main import create_app
    os.environ.setdefault("PRISM_PREDICTOR_AUTOCREATE", "0")
    paths = create_app(start_background=False).openapi()["paths"]
    assert "/" + ext["urlPrefix"].split("/", 3)[3] + "/" + ext["prioritizeVerb"] in paths


def test_default_deny_network_policies():
    pols = [d for _, d in docs() if d["kind"] == "NetworkPolicy"]
    denied = {p["metadata"]["namespace"] for p in pols if p["metadata"]["name"] == "default-deny" and p["spec"]["podSelector"] == {}}
    assert {"prism-system", "prism-lab"} <= denied


def test_high_availability_for_the_scheduling_path():
    kinds = {(d["kind"], d["metadata"]["name"]) for _, d in docs()}
    for name in ("prism-api", "prism-predictor"):
        assert ("HorizontalPodAutoscaler", name) in kinds and ("PodDisruptionBudget", name) in kinds
    pred = next(d for _, d in docs() if d["kind"] == "Deployment" and d["metadata"]["name"] == "prism-predictor")
    assert pred["spec"]["replicas"] >= 2


def test_terraform_security_and_cost_rules():
    t = tf()
    res = {}
    for block in t["resource"]:
        for typ, items in block.items():
            for name, body in items.items():
                res[(typ, name)] = body
    # no SSH open anywhere
    for (typ, name), body in res.items():
        if typ == "aws_security_group":
            for ing in body.get("ingress", []):
                assert not (ing["from_port"] <= 22 <= ing["to_port"] and ing.get("protocol") != "-1"), name
    assert ("aws_s3_bucket_public_access_block", "lab") in res
    assert res[("aws_db_instance", "pg")]["publicly_accessible"] is False
    assert res[("aws_db_instance", "pg")]["storage_encrypted"] is True
    pg = res[("aws_db_parameter_group", "pg")]
    assert any(p["name"] == "rds.force_ssl" and p["value"] == "1" for p in pg["parameter"])
    assert ("aws_budgets_budget", "lab") in res and ("aws_vpc_endpoint", "s3") in res
    # IMDSv2 on every instance
    for key in [("aws_instance", "control"), ("aws_instance", "agent")]:
        mo = res[key]["metadata_options"]
        assert (mo[0] if isinstance(mo, list) else mo)["http_tokens"] == "required"
    var = {k: v for block in t["variable"] for k, v in block.items()}
    for node, typ in var["instance_types"]["default"].items():
        assert not typ.startswith("t"), f"{node}: burstable instance types corrupt interference measurements"


def test_user_data_labels_match_what_the_code_reads():
    srv = open(os.path.join(ROOT, "infra", "terraform", "templates", "k3s-server.sh.tpl")).read()
    agt = open(os.path.join(ROOT, "infra", "terraform", "templates", "k3s-agent.sh.tpl")).read()
    assert "prism.lab/role=control" in srv and "prism.lab/control=true:NoSchedule" in srv
    assert "--disable traefik" not in srv            # Traefik is the ingress
    assert "prism.lab/role=${role}" in agt and "prism.lab/instance-type" in agt


def test_compose_stack():
    c = yaml.safe_load(open(os.path.join(ROOT, "docker-compose.yml")))
    assert {"postgres", "s3", "migrate", "api", "worker", "predictor", "simcluster", "web"} == set(c["services"])
    env = dict(line.split("=", 1) for line in open(os.path.join(ROOT, ".env.compose")) if "=" in line and not line.startswith("#"))
    assert env["PRISM_S3_ENDPOINT"].strip() == "http://s3:9000"


@pytest.mark.parametrize("path", ["deploy/argocd/root.yaml", "deploy/argocd/apps/prism.yaml", "deploy/monitoring/values.yaml"])
def test_gitops_files_parse(path):
    assert list(yaml.safe_load_all(open(os.path.join(ROOT, path))))
