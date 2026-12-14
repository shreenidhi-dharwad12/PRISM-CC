"""Live events over PostgreSQL LISTEN/NOTIFY.

Any process (API, worker, predictor) publishes with pg_notify; the API listens on the
channel and fans events out to dashboard WebSocket clients. No extra broker to run.
"""
from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable

import psycopg
from sqlalchemy import text

from .db import engine, raw_psycopg_dsn

CHANNEL = "prism_events"
log = logging.getLogger("prism.events")


def publish(kind: str, payload: dict | None = None) -> None:
    body = json.dumps({"type": kind, **(payload or {})}, default=str)
    if len(body) > 7500:  # NOTIFY payload limit is 8000 bytes
        body = json.dumps({"type": kind, "truncated": True}, default=str)
    try:
        with engine().begin() as conn:
            conn.execute(text("SELECT pg_notify(:c, :p)"), {"c": CHANNEL, "p": body})
    except Exception as e:  # events are best effort and must never break the caller
        log.warning("event publish failed: %s", e)


class Listener(threading.Thread):
    """Background thread that calls `on_event(dict)` for every notification."""

    def __init__(self, on_event: Callable[[dict], None]):
        super().__init__(daemon=True, name="prism-events-listener")
        self.on_event = on_event
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                with psycopg.connect(raw_psycopg_dsn(), autocommit=True) as conn:
                    conn.execute(f"LISTEN {CHANNEL}")
                    log.info("listening on %s", CHANNEL)
                    while not self._stop.is_set():
                        for n in conn.notifies(timeout=1.0):
                            try:
                                self.on_event(json.loads(n.payload))
                            except Exception as e:
                                log.warning("bad event: %s", e)
            except Exception as e:
                log.warning("listener reconnecting after error: %s", e)
                self._stop.wait(2.0)
