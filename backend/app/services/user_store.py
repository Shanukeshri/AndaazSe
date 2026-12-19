"""User storage backed by AWS S3 (Free Tier) via LambdaBroker."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from app.config import Settings
from app.services.lambda_broker import LambdaBroker
from app.services.security import hash_password, verify_password

logger = logging.getLogger("andaaz_se.user_store")

# Used only when Lambda/S3 is not configured (e.g., local unit tests)
_DEV_MEMORY_USERS: dict[str, dict[str, Any]] = {}


def normalize_username(username: str) -> str:
    return username.strip().lower()


def _user_s3_key(username: str) -> str:
    return f"users/{normalize_username(username)}.json"


def _s3_configured(settings: Settings) -> bool:
    url = settings.lambda_presign_function_url.strip()
    return bool(url) and not url.startswith("REPLACE_")


async def get_user(username: str, settings: Settings) -> dict[str, Any] | None:
    norm = normalize_username(username)
    if _s3_configured(settings):
        broker = LambdaBroker(settings)
        try:
            user = await broker.get_json(_user_s3_key(norm))
            if user is not None:
                return user
        except Exception as exc:  # noqa: BLE001
            logger.warning("S3 get_user fallback for %s (%s)", norm, exc)
    return _DEV_MEMORY_USERS.get(norm)


async def create_user(username: str, password: str, settings: Settings) -> dict[str, Any]:
    norm = normalize_username(username)
    record: dict[str, Any] = {
        "username": norm,
        "password_hash": hash_password(password),
        "created_at_iso": datetime.now(timezone.utc).isoformat(),
    }
    if _s3_configured(settings):
        broker = LambdaBroker(settings)
        try:
            await broker.put_json(_user_s3_key(norm), record)
        except Exception as exc:  # noqa: BLE001
            logger.warning("S3 create_user failed (%s); storing in memory fallback", exc)
            _DEV_MEMORY_USERS[norm] = record
    else:
        _DEV_MEMORY_USERS[norm] = record
    return record


async def authenticate_user(username: str, password: str, settings: Settings) -> dict[str, Any] | None:
    user = await get_user(username, settings)
    if not user:
        return None
    if not verify_password(password, str(user.get("password_hash", ""))):
        return None
    return user


async def get_user_cookbook(username: str, settings: Settings) -> list[dict[str, Any]]:
    user = await get_user(username, settings)
    if not user:
        return []
    entries = user.get("cookbook")
    return entries if isinstance(entries, list) else []


async def upsert_user_cookbook_entry(
    username: str,
    entry: dict[str, Any],
    settings: Settings,
) -> list[dict[str, Any]]:
    norm = normalize_username(username)
    user = await get_user(norm, settings)
    if not user:
        return []
    existing = [e for e in (user.get("cookbook") or []) if e.get("recipe_id") != entry.get("recipe_id")]
    updated = [entry, *existing]
    user["cookbook"] = updated
    if _s3_configured(settings):
        broker = LambdaBroker(settings)
        try:
            await broker.put_json(_user_s3_key(norm), user)
        except Exception as exc:  # noqa: BLE001
            logger.warning("S3 upsert_user_cookbook_entry failed (%s); updating memory fallback", exc)
            _DEV_MEMORY_USERS[norm] = user
    else:
        _DEV_MEMORY_USERS[norm] = user
    return updated
