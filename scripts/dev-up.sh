#!/usr/bin/env bash
# Start the whole platform as local processes (no Docker needed):
#   PostgreSQL must be running (see README); object storage is a moto S3 server.
# Logs go to .run/*.log, PIDs to .run/*.pid. Stop with scripts/dev-down.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .run
set -a; [ -f .env ] && . ./.env || . ./.env.example; set +a
export PYTHONPATH="$PWD/src"

start() {  # name, command...
  local name=$1; shift
  if [ -f ".run/$name.pid" ] && kill -0 "$(cat .run/$name.pid)" 2>/dev/null; then echo "$name already running"; return; fi
  nohup "$@" > ".run/$name.log" 2>&1 &
  echo $! > ".run/$name.pid"
  echo "started $name (pid $!)"
}
wait_http() { for _ in $(seq 1 60); do curl -fs "$1" >/dev/null 2>&1 && return 0; sleep 0.5; done; echo "timeout waiting for $1"; return 1; }

if [[ "${PRISM_S3_ENDPOINT:-}" == http://localhost:9000* ]] && ! curl -fs localhost:9000 >/dev/null 2>&1; then
  start s3 python -m moto.server -H 127.0.0.1 -p 9000
  wait_http http://localhost:9000/moto-api/ || true
fi
python - <<'PY'
from prism_core.storage import ObjectStore; ObjectStore().ensure_bucket(); print("bucket ok")
PY
alembic upgrade head
python -m prism_core.seed --demo-users

start simcluster uvicorn simcluster.service:app --host 0.0.0.0 --port 8200
start predictor  uvicorn predictor.main:app --host 0.0.0.0 --port 8100
start api        uvicorn api.main:app --host 0.0.0.0 --port 8000 --proxy-headers
start worker-1   python -m worker.main
start worker-2   python -m worker.main
wait_http http://localhost:8000/readyz
wait_http http://localhost:8100/healthz
wait_http http://localhost:8200/healthz
if [ -d web/dist ]; then start web npm --prefix web run preview -- --host 0.0.0.0; else start web npm --prefix web run dev -- --host 0.0.0.0; fi
echo
echo "Dashboard  http://localhost:8080 (or :5173 in dev mode)"
echo "API docs   http://localhost:8000/api/v1/docs"
echo "Login      ${PRISM_ADMIN_EMAIL} / ${PRISM_ADMIN_PASSWORD}   (also researcher@prism.local / researcher-pass, viewer@prism.local / viewer-pass)"
