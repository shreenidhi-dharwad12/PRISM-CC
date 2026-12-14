"""Request dependencies: database session, current user, role checks, audit, pagination, jobs."""
from __future__ import annotations

import uuid
from collections.abc import Iterator

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from prism_core import events
from prism_core.db import SessionLocal
from prism_core.models import AuditLog, Job, User

from .launcher import launch
from .security import decode_access_token

bearer = HTTPBearer(auto_error=False)
ROLE_RANK = {"viewer": 0, "researcher": 1, "admin": 2}


def get_db() -> Iterator[Session]:
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if creds is None:
        raise HTTPException(401, "missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    try:
        data = decode_access_token(creds.credentials)
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "token expired", headers={"WWW-Authenticate": "Bearer"})
    except jwt.InvalidTokenError:
        raise HTTPException(401, "invalid token", headers={"WWW-Authenticate": "Bearer"})
    user = db.get(User, uuid.UUID(data["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(401, "user disabled")
    return user


def require(role: str):
    def dep(user: User = Depends(current_user)) -> User:
        if ROLE_RANK[user.role] < ROLE_RANK[role]:
            raise HTTPException(403, f"requires role {role}")
        return user
    return dep


viewer = require("viewer")
researcher = require("researcher")
admin = require("admin")


def audit(db: Session, user: User | None, action: str, target: str | None = None, **detail) -> None:
    db.add(AuditLog(user_id=user.id if user else None, action=action, target=target, detail=detail))


def enqueue(db: Session, kind: str, payload: dict, user: User | None = None, max_attempts: int = 3) -> Job:
    job = Job(kind=kind, payload=payload, created_by=user.id if user else None, max_attempts=max_attempts)
    db.add(job)
    db.flush()
    db.commit()             # the worker must see it
    launch(job)
    events.publish("job.status", {"job_id": str(job.id), "kind": kind, "status": "queued"})
    return job


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")
