"""Queue worker. Run several replicas for parallelism (stateless, horizontally scalable).

    python -m worker.main            poll the jobs table forever
    python -m worker.main --once     process queued jobs until the queue is empty (tests)
    python -m worker.main --job ID   run exactly one job (used by the Kubernetes Job launcher)

Claiming uses SELECT ... FOR UPDATE SKIP LOCKED so two workers never take the same job.
A heartbeat is written while a job runs; jobs whose worker died (no heartbeat for
PRISM_JOB_STALE_S seconds) are put back in the queue, up to max_attempts.
"""
from __future__ import annotations

import argparse
import logging
import os
import socket
import threading
import time
import traceback
import uuid

from sqlalchemy import text

from prism_core import events
from prism_core import logging as nnlog
from prism_core.db import engine, session_scope
from prism_core.models import Job, now

from .jobs import HANDLERS

log = logging.getLogger("prism.worker")
WORKER_ID = f"{socket.gethostname()}-{os.getpid()}"
STALE_S = int(os.environ.get("PRISM_JOB_STALE_S", "120"))

CLAIM_SQL = text("""
UPDATE jobs SET status='running', attempts=attempts+1, worker=:w, started_at=now(), heartbeat_at=now()
WHERE id = (SELECT id FROM jobs WHERE status='queued' AND (CAST(:jid AS uuid) IS NULL OR id = CAST(:jid AS uuid))
            ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)
RETURNING id, kind, payload
""")


def claim(job_id: uuid.UUID | None = None):
    with engine().begin() as conn:
        row = conn.execute(CLAIM_SQL, {"w": WORKER_ID, "jid": str(job_id) if job_id else None}).first()
    return row


def requeue_stale() -> int:
    with engine().begin() as conn:
        r = conn.execute(text("""
            UPDATE jobs SET status = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
                            error = coalesce(error, '') || 'worker lost (no heartbeat); '
            WHERE status='running' AND heartbeat_at < now() - make_interval(secs => :s)"""), {"s": STALE_S})
        return r.rowcount or 0


def execute(job_id, kind: str, payload: dict) -> None:
    stop = threading.Event()

    def beat():
        with session_scope() as s:
            j = s.get(Job, job_id)
            if j:
                j.heartbeat_at = now()

    def pulse():
        while not stop.wait(15):
            try:
                beat()
            except Exception as e:
                log.warning("heartbeat failed: %s", e)

    t = threading.Thread(target=pulse, daemon=True)
    t.start()
    log.info("job start", extra={"job_id": str(job_id)})
    events.publish("job.status", {"job_id": str(job_id), "kind": kind, "status": "running"})
    try:
        handler = HANDLERS[kind]
        result = handler(payload, beat)
        with session_scope() as s:
            j = s.get(Job, job_id)
            j.status, j.result, j.finished_at = "done", result or {}, now()
        events.publish("job.status", {"job_id": str(job_id), "kind": kind, "status": "done"})
        log.info("job done", extra={"job_id": str(job_id)})
    except Exception as e:
        tb = traceback.format_exc(limit=5)
        log.error("job failed: %s", e, extra={"job_id": str(job_id)})
        with session_scope() as s:
            j = s.get(Job, job_id)
            # deterministic errors (bad input) are not retried; infrastructure errors are
            retry = j.attempts < j.max_attempts and not isinstance(e, (ValueError, KeyError))
            j.status = "queued" if retry else "failed"
            j.error = f"{type(e).__name__}: {e}\n{tb}"[-4000:]
            j.finished_at = None if retry else now()
        events.publish("job.status", {"job_id": str(job_id), "kind": kind, "status": "queued" if retry else "failed"})
    finally:
        stop.set()


def run_once(max_jobs: int = 1000) -> int:
    n = 0
    while n < max_jobs:
        row = claim()
        if row is None:
            return n
        execute(row.id, row.kind, row.payload or {})
        n += 1
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--job")
    ap.add_argument("--poll", type=float, default=1.0)
    a = ap.parse_args()
    nnlog.setup(os.environ.get("PRISM_LOG_LEVEL", "INFO"))
    if a.job:
        row = claim(uuid.UUID(a.job))
        if row:
            execute(row.id, row.kind, row.payload or {})
        return
    if a.once:
        run_once()
        return
    log.info("worker %s polling", WORKER_ID)
    last_reap = 0.0
    while True:
        if time.time() - last_reap > 30:
            n = requeue_stale()
            if n:
                log.warning("requeued %d stale jobs", n)
            last_reap = time.time()
        row = claim()
        if row is None:
            time.sleep(a.poll)
            continue
        execute(row.id, row.kind, row.payload or {})


if __name__ == "__main__":
    main()
