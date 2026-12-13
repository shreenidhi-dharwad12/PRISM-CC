"""Keyset (cursor) pagination: stable and index-friendly, unlike OFFSET."""
from __future__ import annotations

import base64
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import or_


def _enc(ts: datetime, id_) -> str:
    return base64.urlsafe_b64encode(f"{ts.isoformat()}|{id_}".encode()).decode()


def _dec(cursor: str):
    try:
        ts, id_ = base64.b64decode(cursor.encode(), altchars=b"-_", validate=True).decode().split("|", 1)
        return datetime.fromisoformat(ts), id_
    except Exception:
        raise HTTPException(400, "bad cursor")


def paginate(db, q, ts_col, id_col, limit: int, cursor: str | None, scalars: bool = False):
    limit = max(1, min(int(limit), 500))
    if cursor:
        ts, id_ = _dec(cursor)
        try:
            id_ = id_col.type.python_type(id_)      # int or uuid.UUID
        except (ValueError, TypeError):
            raise HTTPException(400, "bad cursor")
        q = q.where(or_(ts_col < ts, (ts_col == ts) & (id_col < id_)))
    q = q.order_by(ts_col.desc(), id_col.desc()).limit(limit + 1)
    rows = list(db.scalars(q) if scalars else db.execute(q))
    nxt = None
    if len(rows) > limit:
        rows = rows[:limit]
        last = rows[-1] if scalars else rows[-1][0]
        nxt = _enc(getattr(last, ts_col.key), getattr(last, id_col.key))
    return rows, nxt
