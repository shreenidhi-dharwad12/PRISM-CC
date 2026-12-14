"""Experiment plans: validation, expansion into runs, and the plan hash used for idempotency."""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass

from pydantic import BaseModel, Field, field_validator


class PlanIn(BaseModel):
    targets: list[str] = Field(min_length=1, max_length=20)
    neighbour_mixes: list[list[str]] = Field(min_length=1, max_length=60)
    load_fracs: list[float] = Field(default=[0.3, 0.6, 0.85], min_length=1, max_length=6)
    nodes: list[str] = Field(min_length=1, max_length=10)
    repeats: int = Field(default=2, ge=1, le=10)
    solo_repeats: int = Field(default=3, ge=1, le=10)
    duration_s: int = Field(default=60, ge=10, le=900)
    seed: int = Field(default=7, ge=0)

    @field_validator("targets", "nodes")
    @classmethod
    def _unique_names(cls, v):
        if len(v) != len(set(v)):
            raise ValueError("duplicate targets or nodes are not allowed")
        return v

    @field_validator("load_fracs")
    @classmethod
    def _lf(cls, v):
        for x in v:
            if not 0.05 <= x <= 1.0:
                raise ValueError("load fractions must be between 0.05 and 1.0")
        return sorted(set(round(x, 3) for x in v))

    @field_validator("neighbour_mixes")
    @classmethod
    def _mix(cls, v):
        out = []
        for mix in v:
            if len(mix) > 4:
                raise ValueError("at most 4 neighbours per mix")
            if len(mix) != len(set(mix)):
                raise ValueError("duplicate neighbours are not allowed")
            out.append(sorted(mix))
        if len(out) != len({tuple(mix) for mix in out}):
            raise ValueError("duplicate neighbour mixes are not allowed")
        return out


@dataclass(frozen=True)
class RunSpec:
    kind: str                # solo | coloc
    target: str
    neighbours: tuple[str, ...]
    node: str
    load_frac: float
    repeat: int

    @property
    def key(self) -> str:
        nb = "+".join(self.neighbours) or "solo"
        return f"{self.kind}|{self.target}|{nb}|{self.node}|{self.load_frac}|r{self.repeat}"

    @property
    def run_id(self) -> str:   # DNS-safe id for Kubernetes object names
        # Non-cryptographic identifier; preserve existing experiment IDs.
        return "r" + hashlib.sha1(self.key.encode(), usedforsecurity=False).hexdigest()[:10]  # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1

    @property
    def pattern(self) -> str:
        return "constant"


def plan_hash(name: str, plan: dict, backend: str) -> str:
    return hashlib.sha256(json.dumps({"name": name, "plan": plan, "backend": backend}, sort_keys=True).encode()).hexdigest()


def expand(plan: PlanIn | dict) -> list[RunSpec]:
    """Solo baselines first (needed to compute slowdowns), then co-located runs.

    Each block is shuffled with the plan seed so a partially finished experiment is still
    balanced across targets and nodes (time-of-day effects on cloud VMs are spread out).
    """
    p = plan if isinstance(plan, PlanIn) else PlanIn(**plan)
    rng = random.Random(p.seed)
    solos, colocs = [], []
    for t in p.targets:
        for node in p.nodes:
            for lf in p.load_fracs:
                for r in range(p.solo_repeats):
                    solos.append(RunSpec("solo", t, (), node, lf, r))
                for mix in p.neighbour_mixes:
                    if not mix:
                        continue
                    for r in range(p.repeats):
                        colocs.append(RunSpec("coloc", t, tuple(mix), node, lf, r))
    rng.shuffle(solos)
    rng.shuffle(colocs)
    return solos + colocs
