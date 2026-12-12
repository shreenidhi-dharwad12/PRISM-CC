# Modules and owners

How the blueprint's modules map to the code in V1.

| Module | Owner | Code |
|---|---|---|
| M1 Cloud infrastructure (Terraform) | Vaishnavi | `infra/terraform/` |
| M2 Cluster platform and observability | Vaishnavi, Suhas | `deploy/k8s/`, `deploy/monitoring/`, `deploy/argocd/`, `deploy/bootstrap.sh` |
| M3 Workloads and load generator | Adarsh | `workloads/`, simulator catalogue in `src/simcluster/engine.py` |
| M4 Experiment orchestrator (runner) | Shreenidhi | `src/runner/`, `src/worker/` |
| M5 Control-plane API | Shreenidhi | `src/api/` |
| M6 Data layer (PostgreSQL, Alembic, S3) | Shreenidhi | `src/nncore/models.py`, `migrations/`, `src/nncore/storage.py` |
| M7 Feature and training pipeline, model registry | Vaishnavi | `src/nn_pipeline/` (features, evaluation, conformal, bundle, train), registry tables |
| M8 Models | A Adarsh · B Shreenidhi · C Vaishnavi · D Suhas | `src/nn_pipeline/models/` |
| M9 Predictor service and scheduler extender | Vaishnavi | `src/predictor/`, `deploy/k8s/60-scheduler.yaml` |
| M10 Web dashboard | Suhas (core, live updates), Adarsh (pages) | `web/` |
| M11 CI/CD and GitOps | Suhas | `.github/workflows/`, `Dockerfile`, `web/Dockerfile`, `deploy/argocd/` |
| M12 Evaluation harness (offline and online) | Shreenidhi, Suhas | `src/nn_pipeline/evaluation.py`, `src/evaluation/online_ab.py` |
| M13 Documentation | Adarsh | `README.md`, `docs/`, `notebooks/` |
