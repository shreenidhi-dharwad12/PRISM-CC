"""All configuration comes from environment variables (12-factor).

See .env.example for the full list with local defaults.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name, default)


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in (_env(name, default) or "").split(",") if x.strip()]


@dataclass(frozen=True)
class Settings:
    env: str = field(default_factory=lambda: _env("NN_ENV", "local"))
    database_url: str = field(default_factory=lambda: _env("NN_DATABASE_URL", "postgresql+psycopg://nn:nn@localhost:5432/nn"))
    # object storage (Amazon S3 in the cloud, a moto S3 server locally)
    s3_bucket: str = field(default_factory=lambda: _env("NN_S3_BUCKET", "nn-lab-local"))
    s3_endpoint: str | None = field(default_factory=lambda: _env("NN_S3_ENDPOINT") or None)
    s3_region: str = field(default_factory=lambda: _env("AWS_DEFAULT_REGION", "us-east-1"))
    # auth
    jwt_secret: str = field(default_factory=lambda: _env("NN_JWT_SECRET", "dev-only-change-me-0123456789abcdef"))
    access_token_minutes: int = field(default_factory=lambda: int(_env("NN_ACCESS_TOKEN_MINUTES", "15")))
    refresh_token_days: int = field(default_factory=lambda: int(_env("NN_REFRESH_TOKEN_DAYS", "7")))
    admin_email: str = field(default_factory=lambda: _env("NN_ADMIN_EMAIL", "admin@nn.local"))
    admin_password: str = field(default_factory=lambda: _env("NN_ADMIN_PASSWORD", "admin-change-me"))
    cors_origins: list[str] = field(default_factory=lambda: _list("NN_CORS_ORIGINS", "http://localhost:5173,http://localhost:8080"))
    # where workloads run: "sim" = local cluster simulator, "kubernetes" = real cluster
    cluster_backend: str = field(default_factory=lambda: _env("NN_CLUSTER_BACKEND", "sim"))
    simcluster_url: str = field(default_factory=lambda: _env("NN_SIMCLUSTER_URL", "http://localhost:8200"))
    predictor_url: str = field(default_factory=lambda: _env("NN_PREDICTOR_URL", "http://localhost:8100"))
    prometheus_url: str = field(default_factory=lambda: _env("NN_PROMETHEUS_URL", "http://kps-prometheus.monitoring:9090"))
    k8s_lab_namespace: str = field(default_factory=lambda: _env("NN_K8S_LAB_NAMESPACE", "nn-lab"))
    k8s_system_namespace: str = field(default_factory=lambda: _env("NN_K8S_SYSTEM_NAMESPACE", "nn-system"))
    # how background jobs are run: "queue" (worker pool polls the jobs table) or "k8s-job"
    job_launcher: str = field(default_factory=lambda: _env("NN_JOB_LAUNCHER", "queue"))
    worker_image: str = field(default_factory=lambda: _env("NN_WORKER_IMAGE", "ghcr.io/change-me/nn-backend:latest"))
    # predictor
    extender_timeout_s: float = field(default_factory=lambda: float(_env("NN_EXTENDER_TIMEOUT_S", "2")))
    model_poll_s: float = field(default_factory=lambda: float(_env("NN_MODEL_POLL_S", "10")))
    # simulator: seconds of wall time per simulated run (0 = as fast as possible)
    sim_seconds_per_run: float = field(default_factory=lambda: float(_env("NN_SIM_SECONDS_PER_RUN", "0")))


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings() -> None:
    """Re-read the environment (used by tests)."""
    global _settings
    _settings = None
