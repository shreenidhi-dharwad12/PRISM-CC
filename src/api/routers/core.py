"""Auth, users, audit, jobs."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from prism_core.models import AuditLog, Job, RefreshToken, User
from prism_core.settings import get_settings

from ..deps import admin, audit, client_ip, current_user, get_db, viewer
from ..pagination import paginate
from ..schemas import JobOut, LoginIn, RefreshIn, TokenOut, UserIn, UserOut, UserPatch
from ..security import hash_password, hash_refresh, login_limiter, make_access_token, new_refresh_token, verify_password

router = APIRouter()


def _issue(db: Session, user: User) -> TokenOut:
    access, ttl = make_access_token(str(user.id), user.role)
    raw, h = new_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=h,
                        expires_at=datetime.now(UTC) + timedelta(days=get_settings().refresh_token_days)))
    return TokenOut(access_token=access, refresh_token=raw, expires_in=ttl, user=UserOut.model_validate(user))


@router.post("/auth/login", response_model=TokenOut, tags=["auth"])
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    if not login_limiter.allow(client_ip(request)):
        raise HTTPException(429, "too many login attempts, try again in a minute")
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        audit(db, None, "auth.login_failed", body.email.lower())
        db.commit()
        raise HTTPException(401, "wrong email or password")
    audit(db, user, "auth.login", user.email)
    return _issue(db, user)


@router.post("/auth/refresh", response_model=TokenOut, tags=["auth"])
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh(body.refresh_token)))
    if rt is None or rt.revoked_at is not None or rt.expires_at < datetime.now(UTC):
        raise HTTPException(401, "refresh token invalid or expired")
    user = db.get(User, rt.user_id)
    if user is None or not user.is_active:
        raise HTTPException(401, "user disabled")
    rt.revoked_at = datetime.now(UTC)          # rotation: each refresh token works once
    return _issue(db, user)


@router.post("/auth/logout", status_code=204, tags=["auth"])
def logout(body: RefreshIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh(body.refresh_token),
                                              RefreshToken.user_id == user.id))
    if rt and rt.revoked_at is None:
        rt.revoked_at = datetime.now(UTC)
    audit(db, user, "auth.logout", user.email)


@router.get("/auth/me", response_model=UserOut, tags=["auth"])
def me(user: User = Depends(current_user)):
    return user


@router.get("/users", response_model=list[UserOut], tags=["users"])
def list_users(db: Session = Depends(get_db), _: User = Depends(admin)):
    return db.scalars(select(User).order_by(User.created_at)).all()


@router.post("/users", response_model=UserOut, status_code=201, tags=["users"])
def create_user(body: UserIn, db: Session = Depends(get_db), user: User = Depends(admin)):
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "a user with this email exists")
    u = User(email=body.email.lower(), password_hash=hash_password(body.password), role=body.role)
    db.add(u)
    db.flush()
    audit(db, user, "user.create", u.email, role=body.role)
    return u


@router.patch("/users/{user_id}", response_model=UserOut, tags=["users"])
def update_user(user_id: uuid.UUID, body: UserPatch, db: Session = Depends(get_db), user: User = Depends(admin)):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "user not found")
    if u.id == user.id and (body.role not in (None, "admin") or body.is_active is False):
        raise HTTPException(409, "you cannot demote or disable yourself")
    changes = body.model_dump(exclude_none=True)
    if "password" in changes:
        u.password_hash = hash_password(changes.pop("password"))
        changes["password"] = "changed"
    for k, v in changes.items():
        if k != "password":
            setattr(u, k, v)
    audit(db, user, "user.update", u.email, **changes)
    return u


@router.get("/audit", tags=["audit"])
def list_audit(limit: int = 50, cursor: str | None = None, db: Session = Depends(get_db), _: User = Depends(admin)):
    q = select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.user_id)
    rows, nxt = paginate(db, q, AuditLog.at, AuditLog.id, limit, cursor)
    return {"items": [{"id": a.id, "user": email, "action": a.action, "target": a.target, "detail": a.detail, "at": a.at}
                      for a, email in rows], "next_cursor": nxt}


@router.get("/jobs", tags=["jobs"])
def list_jobs(limit: int = 50, cursor: str | None = None, kind: str | None = None, status: str | None = None,
              db: Session = Depends(get_db), _: User = Depends(viewer)):
    q = select(Job)
    if kind:
        q = q.where(Job.kind == kind)
    if status:
        q = q.where(Job.status == status)
    rows, nxt = paginate(db, q, Job.created_at, Job.id, limit, cursor, scalars=True)
    return {"items": [JobOut.model_validate(j) for j in rows], "next_cursor": nxt}


@router.get("/jobs/{job_id}", response_model=JobOut, tags=["jobs"])
def get_job(job_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(viewer)):
    j = db.get(Job, job_id)
    if j is None:
        raise HTTPException(404, "job not found")
    return j
