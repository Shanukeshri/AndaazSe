"""Security helpers: HMAC verification, replay protection, demo access code, and per-IP rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import time
from collections import defaultdict, deque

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
