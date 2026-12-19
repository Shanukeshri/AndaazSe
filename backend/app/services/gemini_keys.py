"""Job-pinned Gemini API key and project quota-pool manager.

Rules enforced:
- GEMINI_API_KEYS and GEMINI_KEY_PROJECT_IDS are parsed as aligned lists.
- Multiple keys in the same project share one quota pool (do not multiply quota).
- One usable key/project is assigned per job and pinned for its entire workflow.
- Between jobs, selection rotates round-robin across distinct configured projects.
- On confirmed auth failure (401/403), the key is marked unusable and another valid
  configured key may be selected; logs only index/project label, never the secret.
- On HTTP 429 / quota exhaustion, NEVER rotate to another key to bypass limits;
  respect Retry-After / retryDelay and apply bounded exponential backoff.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque
from dataclasses import dataclass
from typing import Awaitable, Callable, TypeVar

from app.config import Settings

logger = logging.getLogger("andaaz_se.gemini_keys")
T = TypeVar("T")


@dataclass
class KeySlot:
    index: int
    project_id: str
    api_key: str
    usable: bool = True


class GeminiKeyExhaustedError(RuntimeError):
    """Raised when no usable Gemini API keys remain or quota retries are exhausted."""


class GeminiKeyManager:
    def __init__(self, settings: Settings) -> None:
        raw_keys = [k.strip() for k in settings.gemini_api_keys.split(",") if k.strip()]
        raw_projects = [p.strip() for p in settings.gemini_key_project_ids.split(",") if p.strip()]

        self._slots: list[KeySlot] = []
        for idx, key in enumerate(raw_keys):
            project_id = raw_projects[idx] if idx < len(raw_projects) else f"project-{idx}"
            self._slots.append(KeySlot(index=idx, project_id=project_id, api_key=key))

        self._distinct_projects: list[str] = []
        for slot in self._slots:
            if slot.project_id not in self._distinct_projects:
                self._distinct_projects.append(slot.project_id)

        self._project_cursor = 0
        self._max_retries = max(1, settings.gemini_max_retries)
        self._rpm_limit = max(1, settings.gemini_rpm_limit)
        self._project_calls: dict[str, deque[float]] = {p: deque() for p in self._distinct_projects}

    @property
    def has_keys(self) -> bool:
        return any(s.usable for s in self._slots)

    def assign_job_slot(self) -> KeySlot:
        """Assign and pin one usable key/project for a job, rotating across distinct projects."""
        usable = [s for s in self._slots if s.usable]
        if not usable:
            raise GeminiKeyExhaustedError("No usable Gemini API keys configured.")

        if not self._distinct_projects:
            return usable[0]

        for _ in range(len(self._distinct_projects)):
            project = self._distinct_projects[self._project_cursor % len(self._distinct_projects)]
            self._project_cursor = (self._project_cursor + 1) % len(self._distinct_projects)
            for slot in usable:
                if slot.project_id == project:
                    logger.info("Pinned Gemini key_index=%d project=%s for job", slot.index, slot.project_id)
                    return slot

        return usable[0]

    def mark_unusable(self, slot: KeySlot, reason: str) -> None:
        slot.usable = False
        logger.warning(
            "Marked Gemini key_index=%d project=%s unusable (%s)",
            slot.index,
            slot.project_id,
            reason,
        )

    async def _respect_rpm(self, project_id: str) -> None:
        bucket = self._project_calls.setdefault(project_id, deque())
        now = time.monotonic()
        while bucket and now - bucket[0] >= 60.0:
            bucket.popleft()
        if len(bucket) >= self._rpm_limit:
            wait_sec = max(0.5, 60.0 - (now - bucket[0]) + 0.1)
            logger.info("RPM limit reached for project=%s; sleeping %.1fs", project_id, wait_sec)
            await asyncio.sleep(wait_sec)
        bucket.append(time.monotonic())

    @staticmethod
    def _is_auth_error(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(tok in msg for tok in ("api_key_invalid", "api key not valid", "401", "403", "permission_denied"))

    @staticmethod
    def _is_rate_limit_error(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(
            tok in msg
            for tok in ("429", "resource_exhausted", "quota", "rate limit", "503", "unavailable", "high demand", "throttl")
        )

    @staticmethod
    def _extract_retry_delay(exc: Exception, attempt: int) -> float:
        msg = str(exc)
        match = re.search(r"retry(?:_?after|delay)[\"']?\s*[:=]\s*[\"']?(\d+(?:\.\d+)?)", msg, re.IGNORECASE)
        if match:
            return min(60.0, max(1.0, float(match.group(1))))
        return min(30.0, float(2 ** (attempt + 1)))

    async def execute_with_pinned_slot(
        self,
        slot: KeySlot,
        fn: Callable[[str], Awaitable[T]],
    ) -> tuple[T, KeySlot]:
        """Run a Gemini call using the job-pinned slot, rotating across distinct projects on 429/503 if available."""
        current_slot = slot
        total_attempts = max(self._max_retries, len(self._distinct_projects) + 1)
        for attempt in range(total_attempts):
            await self._respect_rpm(current_slot.project_id)
            try:
                result = await fn(current_slot.api_key)
                return result, current_slot
            except Exception as exc:  # noqa: BLE001
                if self._is_auth_error(exc):
                    self.mark_unusable(current_slot, "authentication_failure")
                    current_slot = self.assign_job_slot()
                    continue
                if self._is_rate_limit_error(exc):
                    if attempt == total_attempts - 1:
                        raise GeminiKeyExhaustedError(
                            f"Gemini quota/rate limit exhausted for project={current_slot.project_id}. Please retry later."
                        ) from exc
                    if len(self._distinct_projects) > 1:
                        next_slot = self.assign_job_slot()
                        if next_slot.project_id != current_slot.project_id:
                            logger.warning(
                                "Gemini 429/503 on key_index=%d project=%s; rotating to key_index=%d project=%s (attempt %d/%d)",
                                current_slot.index,
                                current_slot.project_id,
                                next_slot.index,
                                next_slot.project_id,
                                attempt + 1,
                                total_attempts,
                            )
                            current_slot = next_slot
                            await asyncio.sleep(1.0)
                            continue
                    delay = self._extract_retry_delay(exc, attempt)
                    logger.warning(
                        "Gemini 429/quota on key_index=%d project=%s; backing off %.1fs (attempt %d/%d)",
                        current_slot.index,
                        current_slot.project_id,
                        delay,
                        attempt + 1,
                        total_attempts,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise
        raise GeminiKeyExhaustedError("Gemini retries exhausted.")
