"""Password hashing (Argon2id), JWT access tokens, rotating refresh tokens, login rate limit."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

from prism_core.settings import get_settings

_ph = PasswordHasher()   # argon2id with library defaults (memory-hard)
ALGO = "HS256"


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except (VerificationError, Exception):
        return False


def make_access_token(user_id: str, role: str) -> tuple[str, int]:
    s = get_settings()
    exp = datetime.now(UTC) + timedelta(minutes=s.access_token_minutes)
    tok = jwt.encode({"sub": user_id, "role": role, "exp": exp, "iat": datetime.now(UTC), "typ": "access"},
                     s.jwt_secret, algorithm=ALGO)
    return tok, s.access_token_minutes * 60


def decode_access_token(token: str) -> dict:
    data = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGO])
    if data.get("typ") != "access":
        raise jwt.InvalidTokenError("not an access token")
    return data


def new_refresh_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(48)
    return raw, hash_refresh(raw)


def hash_refresh(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


class RateLimiter:
    """Sliding-window limiter (per process). 5 login attempts per minute per client."""

    def __init__(self, limit: int = 5, window_s: float = 60.0):
        self.limit, self.window = limit, window_s
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True

    def reset(self):
        with self.lock:
            self.hits.clear()


login_limiter = RateLimiter()
