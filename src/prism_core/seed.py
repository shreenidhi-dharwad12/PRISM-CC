"""Create the first admin (and optional demo users) and register the workload catalogue.

    python -m prism_core.seed                 admin + workloads
    python -m prism_core.seed --demo-users    also researcher@prism.local / viewer@prism.local
Safe to run repeatedly (idempotent).
"""
from __future__ import annotations

import argparse
import os

import yaml
from sqlalchemy import select

from prism_core.db import session_scope
from prism_core.models import User, Workload
from prism_core.settings import get_settings


def _hash(pw: str) -> str:
    from argon2 import PasswordHasher
    return PasswordHasher().hash(pw)


def catalogue(backend: str) -> list[dict]:
    """Workloads to register. Simulator catalogue locally, workloads/catalog.yaml for a real cluster."""
    if backend == "sim":
        from simcluster.engine import default_catalog
        return [{"name": k, "kind": p.kind, "resources": {"requests": p.requests}, "description": p.description,
                 "image": None, "slo_p99_ms": None} for k, p in default_catalog().items()]
    path = os.environ.get("PRISM_WORKLOADS_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "workloads"))
    with open(os.path.join(path, "catalog.yaml")) as f:
        raw = yaml.safe_load(f)
    out = []
    for name, t in raw["targets"].items():
        out.append({"name": name, "kind": "target", "image": t["image"], "resources": {"requests": t["resources"]},
                    "description": None, "slo_p99_ms": None})
    for app, n in raw["neighbours"].items():
        for i in n["intensities"]:
            out.append({"name": f"{app}@{i}", "kind": "neighbour", "image": n["image"], "resources": {},
                        "description": " ".join(map(str, n.get("command", n.get("args", [])))), "slo_p99_ms": None})
    return out


def seed(demo_users: bool = False, backend: str | None = None) -> dict:
    s = get_settings()
    backend = backend or s.cluster_backend
    created = {"users": 0, "workloads": 0}
    with session_scope() as db:
        users = [(s.admin_email, s.admin_password, "admin")]
        if demo_users:
            users += [("researcher@prism.local", "researcher-pass", "researcher"), ("viewer@prism.local", "viewer-pass", "viewer")]
        for email, pw, role in users:
            if db.scalar(select(User).where(User.email == email)) is None:
                db.add(User(email=email, password_hash=_hash(pw), role=role))
                created["users"] += 1
        have = set(db.scalars(select(Workload.name)))
        for w in catalogue(backend):
            if w["name"] not in have:
                db.add(Workload(**w))
                created["workloads"] += 1
    return created


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo-users", action="store_true")
    ap.add_argument("--backend", choices=["sim", "kubernetes"])
    a = ap.parse_args()
    print(seed(a.demo_users, a.backend))
