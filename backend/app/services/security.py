"""Security helpers: HMAC verification, replay protection, password hashing, JWT auth, and rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from collections import defaultdict, deque
from typing import Any

from fastapi import Depends, Header, HTTPException, Request

from app.config import Settings, get_settings

HMAC_MAX_SKEW_SECONDS = 300


class ReplayCache:
    """Bounded in-memory replay cache for HMAC signatures."""

    def __init__(self, max_entries: int = 2048) -> None:
        self._seen: dict[str, int] = {}
        self._order: deque[str] = deque()
        self._max_entries = max_entries

    def check_and_record(self, signature: str, now: int) -> bool:
        if signature in self._seen and now - self._seen[signature] <= HMAC_MAX_SKEW_SECONDS:
            return False
        self._seen[signature] = now
        self._order.append(signature)
        while len(self._order) > self._max_entries:
            oldest = self._order.popleft()
            self._seen.pop(oldest, None)
        return True


class SlidingWindowRateLimiter:
    """Per-IP sliding-window rate limiter for public endpoints."""

    def __init__(self, max_requests: int = 60, window_seconds: int = 60) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, client_ip: str) -> None:
        now = time.monotonic()
        bucket = self._hits[client_ip]
        while bucket and now - bucket[0] > self._window_seconds:
            bucket.popleft()
        if len(bucket) >= self._max_requests:
            raise HTTPException(status_code=429, detail="Rate limit exceeded. Please wait a moment.")
        bucket.append(now)


_replay_cache = ReplayCache()
_rate_limiter = SlidingWindowRateLimiter(max_requests=60, window_seconds=60)


def sign_hmac(secret: str, timestamp: str, body: str) -> str:
    payload = f"{timestamp}.{body}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def verify_hmac_request(secret: str, timestamp_str: str | None, signature: str | None, body: str) -> bool:
    if not secret or not timestamp_str or not signature:
        return False
    try:
        ts = int(timestamp_str)
    except ValueError:
        return False
    now = int(time.time())
    if abs(now - ts) > HMAC_MAX_SKEW_SECONDS:
        return False
    expected = sign_hmac(secret, timestamp_str, body)
    if not hmac.compare_digest(expected, signature):
        return False
    return _replay_cache.check_and_record(signature, now)


def hash_password(password: str) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return f"{salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        salt_hex, dk_hex = stored_hash.split("$", 1)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
    except ValueError:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return hmac.compare_digest(actual, expected)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _effective_jwt_secret(settings: Settings) -> str:
    return settings.jwt_secret or settings.internal_job_secret or settings.demo_access_code or "andaaz-se-dev-jwt-secret"


def create_jwt(username: str, secret: str, ttl_seconds: int = 604800) -> str:
    """Create a signed HS256 JWT token."""
    now = int(time.time())
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    payload = _b64url_encode(
        json.dumps({"sub": username, "iat": now, "exp": now + ttl_seconds}, separators=(",", ":")).encode("utf-8")
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = _b64url_encode(hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def verify_jwt(token: str, secret: str) -> dict[str, Any]:
    """Verify an HS256 JWT token and return its claims."""
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail="Invalid JWT format")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = _b64url_encode(hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest())
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise HTTPException(status_code=401, detail="Invalid JWT signature")
    try:
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Malformed JWT payload") from exc
    if header.get("alg") != "HS256":
        raise HTTPException(status_code=401, detail="Unsupported JWT algorithm")
    exp = payload.get("exp")
    if not isinstance(exp, int) or int(time.time()) >= exp:
        raise HTTPException(status_code=401, detail="JWT token expired")
    if not payload.get("sub"):
        raise HTTPException(status_code=401, detail="JWT missing subject")
    return payload


def require_auth(
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> str:
    """Authenticate API requests via Bearer JWT and return the username."""
    client_ip = request.client.host if request.client else "unknown"
    _rate_limiter.check(client_ip)
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    token = authorization.split(" ", 1)[1].strip()
    claims = verify_jwt(token, _effective_jwt_secret(settings))
    return str(claims["sub"])


def require_demo_access(
    request: Request,
    x_demo_access_code: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    client_ip = request.client.host if request.client else "unknown"
    _rate_limiter.check(client_ip)
    if not settings.demo_access_code:
        return
    if not x_demo_access_code or not hmac.compare_digest(x_demo_access_code, settings.demo_access_code):
        raise HTTPException(status_code=401, detail="Invalid or missing demo access code")
