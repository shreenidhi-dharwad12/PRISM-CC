"""Database schema (SQLAlchemy 2). Migrations in migrations/ are generated from this file."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def now() -> datetime:
    return datetime.now(UTC)


def new_id() -> uuid.UUID:
    return uuid.uuid4()


class Base(DeclarativeBase):
    pass


UID = UUID(as_uuid=True)
TS = DateTime(timezone=True)

ROLES = ("admin", "researcher", "viewer")


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UID, primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="viewer")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)
    __table_args__ = (CheckConstraint("role in ('admin','researcher','viewer')", name="ck_users_role"),)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    id: Mapped[uuid.UUID] = mapped_column(UID, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(UID, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(TS)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UID, ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str | None] = mapped_column(String(255))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)
    __table_args__ = (Index("ix_audit_user_at", "user_id", "at"),)


class Workload(Base):
    __tablename__ = "workloads"
    id: Mapped[uuid.UUID] = mapped_column(UID, primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)   # e.g. "redis", "stress-cache@2"
    kind: Mapped[str] = mapped_column(String(20), nullable=False)                  # target | neighbour
    image: Mapped[str | None] = mapped_column(String(255))
    resources: Mapped[dict] = mapped_column(JSONB, default=dict)                   # requests used by the scheduler
    slo_p99_ms: Mapped[float | None] = mapped_column(Float)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)
    fingerprints: Mapped[list[Fingerprint]] = relationship(back_populates="workload", order_by="Fingerprint.collected_at.desc()")
    __table_args__ = (CheckConstraint("kind in ('target','neighbour')", name="ck_workloads_kind"),)


class Fingerprint(Base):
    __tablename__ = "fingerprints"
    id: Mapped[uuid.UUID] = mapped_column(UID, primary_key=True, default=new_id)
    workload_id: Mapped[uuid.UUID] = mapped_column(UID, ForeignKey("workloads.id", ondelete="CASCADE"), nullable=False)
    features: Mapped[dict] = mapped_column(JSONB, nullable=False)
    graph: Mapped[dict | None] = mapped_column(JSONB)
    node: Mapped[str | None] = mapped_column(String(64))
    backend: Mapped[str] = mapped_column(String(20), nullable=False, default="sim")
    collected_at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)
    workload: Mapped[Workload] = relationship(back_populates="fingerprints")
    __table_args__ = (Index("ix_fingerprints_workload", "workload_id", "collected_at"),)


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[uuid.UUID] = mapped_column(UID, primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    plan: Mapped[dict] = mapped_column(JSONB, nullable=False)
    plan_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    backend: Mapped[str] = mapped_column(String(20), nullable=False, default="sim")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    planned_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    done_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UID, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(TS)
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    __table_args__ = (CheckConstraint("status in ('draft','queued','running','paused','done','failed','cancelled')",
                                      name="ck_experiments_status"),)


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[uuid.UUID] = mapped_column(UID, primary_key=True, default=new_id)
    experiment_id: Mapped[uuid.UUID] = mapped_column(UID, ForeignKey("experiments.id", ondelete="CASCADE"), nullable=False)
    run_key: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)          # solo | coloc
    target_id: Mapped[uuid.UUID] = mapped_column(UID, ForeignKey("workloads.id"), nullable=False)
    node: Mapped[str] = mapped_column(String(64), nullable=False)
    node_type: Mapped[str | None] = mapped_column(String(40))
    load_frac: Mapped[float] = mapped_column(Float, nullable=False)
    rps: Mapped[float | None] = mapped_column(Float)
    neighbours: Mapped[list] = mapped_column(JSONB, default=list)
    repeat: Mapped[int] = mapped_column(Integer, default=0)
    p50_ms: Mapped[float | None] = mapped_column(Float)
    p90_ms: Mapped[float | None] = mapped_column(Float)
    p99_ms: Mapped[float | None] = mapped_column(Float)
    solo_p99_ms: Mapped[float | None] = mapped_column(Float)
    slowdown: Mapped[float | None] = mapped_column(Float)
    signals: Mapped[dict] = mapped_column(JSONB, default=dict)             # node state before placement
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="ok")   # ok | failed | discarded
    error: Mapped[str | None] = mapped_column(Text)
    t_start: Mapped[datetime | None] = mapped_column(TS)
    t_end: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)
    target: Mapped[Workload] = relationship()
    __table_args__ = (UniqueConstraint("experiment_id", "run_key", name="uq_runs_experiment_key"),
                      Index("ix_runs_target_node", "target_id", "node"))


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[uuid.UUID] = mapped_column(UID, primary_key=True, default=new_id)
    version: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="building")   # building | ready | failed
    s3_uri: Mapped[str | None] = mapped_column(String(500))
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    experiment_ids: Mapped[list] = mapped_column(JSONB, default=list)
    split_seed: Mapped[int] = mapped_column(Integer, default=7)
    stats: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UID, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)


class Model(Base):
    __tablename__ = "models"
    id: Mapped[uuid.UUID] = mapped_column(UID, primary_key=True, default=new_id)
    family: Mapped[str] = mapped_column(String(1), nullable=False)            # A | B | C | D
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    dataset_id: Mapped[uuid.UUID] = mapped_column(UID, ForeignKey("datasets.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="training")  # training | ready | failed
    s3_uri: Mapped[str | None] = mapped_column(String(500))
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    feature_level: Mapped[str] = mapped_column(String(20), default="full")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    train_seconds: Mapped[float | None] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UID, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)
    evaluations: Mapped[list[Evaluation]] = relationship(back_populates="model", cascade="all, delete-orphan")
    dataset: Mapped[Dataset] = relationship()
    __table_args__ = (
        CheckConstraint("family in ('A','B','C','D')", name="ck_models_family"),
        UniqueConstraint("family", "version", name="uq_models_family_version"),
        # at most one active model
        Index("uq_models_one_active", "is_active", unique=True, postgresql_where=text("is_active")),
    )


class Evaluation(Base):
    __tablename__ = "evaluations"
    id: Mapped[uuid.UUID] = mapped_column(UID, primary_key=True, default=new_id)
    model_id: Mapped[uuid.UUID] = mapped_column(UID, ForeignKey("models.id", ondelete="CASCADE"), nullable=False)
    protocol: Mapped[str] = mapped_column(String(20), nullable=False)          # random | loao | lono
    mae: Mapped[float | None] = mapped_column(Float)
    spearman: Mapped[float | None] = mapped_column(Float)
    pairwise_acc: Mapped[float | None] = mapped_column(Float)
    coverage_90: Mapped[float | None] = mapped_column(Float)
    n: Mapped[int] = mapped_column(Integer, default=0)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)
    model: Mapped[Model] = relationship(back_populates="evaluations")
    __table_args__ = (UniqueConstraint("model_id", "protocol", name="uq_eval_model_protocol"),)


class SchedulingDecision(Base):
    __tablename__ = "scheduling_decisions"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    pod_uid: Mapped[str | None] = mapped_column(String(64))
    pod_name: Mapped[str] = mapped_column(String(253), nullable=False)
    workload: Mapped[str | None] = mapped_column(String(120))
    model_id: Mapped[uuid.UUID | None] = mapped_column(UID, ForeignKey("models.id", ondelete="SET NULL"))
    candidates: Mapped[list] = mapped_column(JSONB, default=list)   # [{node, mean, upper, score}]
    chosen_node: Mapped[str | None] = mapped_column(String(64))
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str | None] = mapped_column(String(255))
    at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)
    outcome: Mapped[PlacementOutcome | None] = relationship(back_populates="decision", uselist=False)
    __table_args__ = (Index("ix_decisions_at", "at"), Index("ix_decisions_pod", "pod_name"))


class PlacementOutcome(Base):
    __tablename__ = "placement_outcomes"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    decision_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("scheduling_decisions.id", ondelete="CASCADE"),
                                             unique=True, nullable=False)
    observed_p99_ms: Mapped[float | None] = mapped_column(Float)
    observed_slowdown: Mapped[float | None] = mapped_column(Float)
    predicted_slowdown: Mapped[float | None] = mapped_column(Float)
    predicted_upper: Mapped[float | None] = mapped_column(Float)
    measured_at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)
    decision: Mapped[SchedulingDecision] = relationship(back_populates="outcome")


class AbTest(Base):
    """Online comparison: same arrival sequence placed by the default scheduler and by ours."""
    __tablename__ = "ab_tests"
    id: Mapped[uuid.UUID] = mapped_column(UID, primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    model_id: Mapped[uuid.UUID | None] = mapped_column(UID, ForeignKey("models.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    config: Mapped[dict] = mapped_column(JSONB, default=dict)
    results: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UID, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)


class Job(Base):
    """Work queue. Workers claim rows with SELECT ... FOR UPDATE SKIP LOCKED."""
    __tablename__ = "jobs"
    id: Mapped[uuid.UUID] = mapped_column(UID, primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    worker: Mapped[str | None] = mapped_column(String(120))
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UID, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TS, default=now, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(TS)
    heartbeat_at: Mapped[datetime | None] = mapped_column(TS)
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    __table_args__ = (Index("ix_jobs_status_created", "status", "created_at"),
                      CheckConstraint("status in ('queued','running','done','failed','cancelled')", name="ck_jobs_status"))
