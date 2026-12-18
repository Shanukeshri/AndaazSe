"""Client for the HMAC-protected AWS Lambda presigning & re-dispatch Function URL.

Render holds zero permanent AWS credentials; every S3 read/write/upload goes
through short-lived pre-signed URLs issued by Lambda.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx

from app.config import Settings
from app.services.security import sign_hmac


class LambdaBrokerError(RuntimeError):
    """Raised when the Lambda presigning broker returns an error."""


class LambdaBroker:
    def __init__(self, settings: Settings) -> None:
        self._url = settings.lambda_presign_function_url
        self._secret = settings.lambda_presign_shared_secret

    async def _call_lambda(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not self._url or not self._secret:
            raise LambdaBrokerError("LAMBDA_PRESIGN_FUNCTION_URL or LAMBDA_PRESIGN_SHARED_SECRET is not configured")
        body = json.dumps(payload, separators=(",", ":"))
        ts = str(int(time.time()))
        sig = sign_hmac(self._secret, ts, body)
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                self._url,
                content=body.encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "X-Timestamp": ts,
                    "X-Signature": sig,
                },
            )
        if resp.status_code >= 400:
            raise LambdaBrokerError(f"Lambda broker error {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    async def presign_post(self, session_id: str, extension: str, content_type: str) -> dict[str, Any]:
        return await self._call_lambda(
            {
                "action": "presign_post",
                "session_id": session_id,
                "extension": extension,
                "content_type": content_type,
            }
        )

    async def presign_put(self, key: str, content_type: str = "application/json") -> str:
        data = await self._call_lambda({"action": "presign_put", "key": key, "content_type": content_type})
        return data["url"]

    async def presign_get(self, key: str) -> str:
        data = await self._call_lambda({"action": "presign_get", "key": key})
        return data["url"]

    async def redispatch(self, session_id: str, object_key: str) -> dict[str, Any]:
        return await self._call_lambda(
            {"action": "redispatch", "session_id": session_id, "object_key": object_key}
        )

    async def transcribe_start(self, session_id: str, audio_key: str, languages: list[str]) -> dict[str, Any]:
        return await self._call_lambda(
            {
                "action": "transcribe_start",
                "session_id": session_id,
                "audio_key": audio_key,
                "languages": languages,
            }
        )

    async def transcribe_status(self, job_name: str) -> dict[str, Any]:
        return await self._call_lambda({"action": "transcribe_status", "job_name": job_name})

    async def put_json(self, key: str, payload: Any) -> None:
        put_url = await self.presign_put(key, content_type="application/json")
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.put(put_url, content=body, headers={"Content-Type": "application/json"})
            resp.raise_for_status()

    async def put_file(self, key: str, file_path: Path, content_type: str) -> None:
        put_url = await self.presign_put(key, content_type=content_type)
        data = file_path.read_bytes()
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.put(put_url, content=data, headers={"Content-Type": content_type})
            resp.raise_for_status()

    async def get_json(self, key: str) -> dict[str, Any] | None:
        get_url = await self.presign_get(key)
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(get_url)
            if resp.status_code in (403, 404):
                return None
            resp.raise_for_status()
            return resp.json()

    async def download_to_path(self, url: str, dest: Path) -> None:
        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream("GET", url) as resp:
                resp.raise_for_status()
                with dest.open("wb") as f:
                    async for chunk in resp.aiter_bytes(chunk_size=1024 * 256):
                        f.write(chunk)
