"""AWS Lambda handler for Andaaz Se.

Handles two entry points using only the Lambda IAM Execution Role for S3:
1. S3 ObjectCreated events for `recordings/{session_id}/original.{ext}`:
   - Validates bucket, key pattern, UUID4 session_id, file type, and size.
   - Creates an S3 conditional-write idempotency lock (`IfNoneMatch="*"`).
   - Generates a short-lived pre-signed GET URL and notifies FastAPI via HMAC.
2. Lambda Function URL requests from FastAPI:
   - Authenticates requests with timestamped HMAC (`LAMBDA_PRESIGN_SHARED_SECRET`).
   - Issues short-lived pre-signed POST/PUT/GET URLs for approved prefixes.
   - Supports controlled re-dispatch for stale or failed jobs.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

logger = logging.getLogger("andaaz_se_lambda")
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

UUID4_RE = r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
RECORDING_KEY_RE = re.compile(
    rf"^recordings/({UUID4_RE})/original\.(mp4|webm|mov|m4v|mkv|mp3|wav|m4a|aac|ogg|flac)$"
)
APPROVED_PUT_KEY_RE = re.compile(
    rf"^(?:"
    rf"jobs/{UUID4_RE}/(?:status|heartbeat|consent|transcript|visual-observations|cooking-events|raw-debug)\.json|"
    rf"recipes/{UUID4_RE}/recipe\.(?:ai|final)\.json|"
    rf"recordings/{UUID4_RE}/audio-track\.wav|"
    rf"recordings/{UUID4_RE}/frames/[a-zA-Z0-9_-]+\.jpg|"
    rf"users/[a-z0-9_.-]+\.json"
    rf")$"
)
APPROVED_GET_KEY_RE = re.compile(
    rf"^(?:"
    rf"recordings/{UUID4_RE}/(?:original\.(?:mp4|webm|mov|m4v|mkv|mp3|wav|m4a|aac|ogg|flac)|audio-track\.wav|frames/[a-zA-Z0-9_-]+\.jpg)|"
    rf"jobs/{UUID4_RE}/(?:status|heartbeat|consent|transcript|visual-observations|cooking-events|lock|raw-debug|aws-transcribe)\.json|"
    rf"recipes/{UUID4_RE}/recipe\.(?:ai|final)\.json|"
    rf"users/[a-z0-9_.-]+\.json|"
    rf"demo/[a-zA-Z0-9_.-]+"
    rf")$"
)
ALLOWED_VIDEO_CONTENT_TYPES = {
    "video/mp4",
    "video/webm",
    "video/quicktime",
    "video/x-m4v",
    "video/x-matroska",
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/x-wav",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/aac",
    "audio/ogg",
    "audio/flac",
    "audio/webm",
}
ALLOWED_EXTENSIONS = {"mp4", "webm", "mov", "m4v", "mkv", "mp3", "wav", "m4a", "aac", "ogg", "flac"}
HMAC_MAX_SKEW_SECONDS = 300


def _get_s3_client():
    region = os.environ.get("AWS_REGION", "ap-south-1")
    return boto3.client(
        "s3",
        region_name=region,
        endpoint_url=f"https://s3.{region}.amazonaws.com",
        config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
    )


def _get_transcribe_client():
    return boto3.client("transcribe", region_name=os.environ.get("AWS_REGION", "ap-south-1"))


def _config() -> dict[str, Any]:
    return {
        "bucket": os.environ["S3_BUCKET_NAME"],
        "backend_process_url": os.environ.get("BACKEND_PROCESS_URL", ""),
        "internal_job_secret": os.environ.get("INTERNAL_JOB_SECRET", ""),
        "presign_shared_secret": os.environ.get("LAMBDA_PRESIGN_SHARED_SECRET", ""),
        "post_expiry": int(os.environ.get("PRESIGN_POST_EXPIRY_SECONDS", "300")),
        "get_expiry": int(os.environ.get("PRESIGN_GET_EXPIRY_SECONDS", "600")),
        "put_expiry": int(os.environ.get("PRESIGN_PUT_EXPIRY_SECONDS", "300")),
        "max_upload_mb": int(os.environ.get("MAX_UPLOAD_MB", "100")),
    }


def sign_hmac(secret: str, timestamp: str, body: str) -> str:
    """Compute hex HMAC-SHA256 over `timestamp.body`."""
    payload = f"{timestamp}.{body}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def verify_hmac(secret: str, timestamp_str: str | None, signature: str | None, body: str) -> bool:
    """Verify timestamp freshness and constant-time HMAC signature."""
    if not secret or not timestamp_str or not signature:
        return False
    try:
        ts = int(timestamp_str)
    except ValueError:
        return False
    if abs(int(time.time()) - ts) > HMAC_MAX_SKEW_SECONDS:
        return False
    expected = sign_hmac(secret, timestamp_str, body)
    return hmac.compare_digest(expected, signature)


def _json_response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload),
    }


def _notify_backend(
    backend_url: str,
    internal_secret: str,
    payload: dict[str, Any],
) -> tuple[int, str]:
    body = json.dumps(payload)
    timestamp = str(int(time.time()))
    signature = sign_hmac(internal_secret, timestamp, body)
    req = urllib.request.Request(
        backend_url,
        data=body.encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Timestamp": timestamp,
            "X-Signature": signature,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def _handle_s3_event(event: dict[str, Any], s3_client: Any, cfg: dict[str, Any]) -> dict[str, Any]:
    results = []
    max_bytes = cfg["max_upload_mb"] * 1024 * 1024

    for record in event.get("Records", []):
        bucket = record.get("s3", {}).get("bucket", {}).get("name", "")
        raw_key = record.get("s3", {}).get("object", {}).get("key", "")
        key = urllib.parse.unquote_plus(raw_key)

        if bucket != cfg["bucket"]:
            logger.warning("Ignoring event for unexpected bucket=%s", bucket)
            results.append({"key": key, "status": "ignored_bucket"})
            continue

        match = RECORDING_KEY_RE.match(key)
        if not match:
            logger.warning("Ignoring event for non-recording key=%s", key)
            results.append({"key": key, "status": "ignored_key"})
            continue

        session_id = match.group(1)

        try:
            head = s3_client.head_object(Bucket=bucket, Key=key)
        except ClientError as exc:
            logger.error("head_object failed for session=%s: %s", session_id, exc)
            results.append({"session_id": session_id, "status": "head_failed"})
            continue

        size_bytes = int(head.get("ContentLength", 0))
        content_type = (head.get("ContentType") or "").split(";")[0].strip().lower()

        if size_bytes <= 0 or size_bytes > max_bytes:
            logger.warning("Rejected recording size=%d for session=%s", size_bytes, session_id)
            results.append({"session_id": session_id, "status": "invalid_size"})
            continue

        if content_type and content_type not in ALLOWED_VIDEO_CONTENT_TYPES:
            logger.warning("Rejected content_type=%s for session=%s", content_type, session_id)
            results.append({"session_id": session_id, "status": "invalid_content_type"})
            continue

        lock_key = f"jobs/{session_id}/lock.json"
        lock_body = json.dumps({"session_id": session_id, "object_key": key, "created_at": int(time.time())})
        try:
            s3_client.put_object(
                Bucket=bucket,
                Key=lock_key,
                Body=lock_body.encode("utf-8"),
                ContentType="application/json",
                IfNoneMatch="*",
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in ("PreconditionFailed", "412"):
                logger.info("Duplicate S3 event ignored for session=%s", session_id)
                results.append({"session_id": session_id, "status": "duplicate_ignored"})
                continue
            logger.error("Failed to create idempotency lock for session=%s: %s", session_id, exc)
            results.append({"session_id": session_id, "status": "lock_error"})
            continue

        get_url = s3_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": key},
            ExpiresIn=cfg["get_expiry"],
        )

        notify_payload = {
            "session_id": session_id,
            "object_key": key,
            "content_type": content_type or "application/octet-stream",
            "size_bytes": size_bytes,
            "get_url": get_url,
            "redispatch": False,
        }
        status_code, resp_text = _notify_backend(
            cfg["backend_process_url"],
            cfg["internal_job_secret"],
            notify_payload,
        )
        if status_code not in (200, 202):
            logger.error(
                "Backend notification failed for session=%s status=%s body=%s",
                session_id,
                status_code,
                resp_text[:300],
            )
            results.append({"session_id": session_id, "status": "notify_failed", "http_status": status_code})
        else:
            results.append({"session_id": session_id, "status": "dispatched", "http_status": status_code})

    return {"ok": True, "results": results}


def _handle_function_url(event: dict[str, Any], s3_client: Any, cfg: dict[str, Any]) -> dict[str, Any]:
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    raw_body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        import base64

        raw_body = base64.b64decode(raw_body).decode("utf-8")

    if not verify_hmac(
        cfg["presign_shared_secret"],
        headers.get("x-timestamp"),
        headers.get("x-signature"),
        raw_body,
    ):
        return _json_response(401, {"error": "Invalid or expired HMAC signature"})

    try:
        req = json.loads(raw_body) if raw_body else {}
    except json.JSONDecodeError:
        return _json_response(400, {"error": "Invalid JSON body"})

    action = req.get("action")
    bucket = cfg["bucket"]

    if action == "presign_post":
        session_id = req.get("session_id", "")
        ext = (req.get("extension") or "").lower().lstrip(".")
        content_type = (req.get("content_type") or "").split(";")[0].strip().lower()

        if not re.fullmatch(UUID4_RE, session_id):
            return _json_response(400, {"error": "Invalid UUID4 session_id"})
        if ext not in ALLOWED_EXTENSIONS:
            return _json_response(400, {"error": "Unsupported recording extension"})
        if content_type not in ALLOWED_VIDEO_CONTENT_TYPES:
            return _json_response(400, {"error": "Unsupported video content_type"})

        object_key = f"recordings/{session_id}/original.{ext}"
        max_bytes = cfg["max_upload_mb"] * 1024 * 1024
        post_data = s3_client.generate_presigned_post(
            Bucket=bucket,
            Key=object_key,
            Fields={"Content-Type": content_type},
            Conditions=[
                {"Content-Type": content_type},
                ["content-length-range", 1, max_bytes],
            ],
            ExpiresIn=cfg["post_expiry"],
        )
        return _json_response(
            200,
            {
                "object_key": object_key,
                "url": post_data["url"],
                "fields": post_data["fields"],
                "expires_in": cfg["post_expiry"],
                "max_upload_mb": cfg["max_upload_mb"],
            },
        )

    if action == "presign_put":
        key = req.get("key", "")
        content_type = req.get("content_type", "application/json")
        if not APPROVED_PUT_KEY_RE.match(key):
            return _json_response(400, {"error": "Key not permitted for PUT"})
        put_url = s3_client.generate_presigned_url(
            "put_object",
            Params={"Bucket": bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=cfg["put_expiry"],
        )
        return _json_response(200, {"url": put_url, "key": key, "expires_in": cfg["put_expiry"]})

    if action == "presign_get":
        key = req.get("key", "")
        if not APPROVED_GET_KEY_RE.match(key):
            return _json_response(400, {"error": "Key not permitted for GET"})
        get_url = s3_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": key},
            ExpiresIn=cfg["get_expiry"],
        )
        return _json_response(200, {"url": get_url, "key": key, "expires_in": cfg["get_expiry"]})

    if action == "redispatch":
        session_id = req.get("session_id", "")
        object_key = req.get("object_key", "")
        match = RECORDING_KEY_RE.match(object_key)
        if not re.fullmatch(UUID4_RE, session_id) or not match or match.group(1) != session_id:
            return _json_response(400, {"error": "Invalid session_id or object_key"})

        try:
            head = s3_client.head_object(Bucket=bucket, Key=object_key)
        except ClientError:
            return _json_response(404, {"error": "Recording object not found in S3"})

        get_url = s3_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": object_key},
            ExpiresIn=cfg["get_expiry"],
        )
        notify_payload = {
            "session_id": session_id,
            "object_key": object_key,
            "content_type": (head.get("ContentType") or "application/octet-stream").split(";")[0].strip(),
            "size_bytes": int(head.get("ContentLength", 0)),
            "get_url": get_url,
            "redispatch": True,
        }
        status_code, resp_text = _notify_backend(
            cfg["backend_process_url"],
            cfg["internal_job_secret"],
            notify_payload,
        )
        return _json_response(
            202 if status_code in (200, 202) else 502,
            {"dispatched": status_code in (200, 202), "backend_status": status_code, "detail": resp_text[:200]},
        )

    if action == "transcribe_start":
        session_id = req.get("session_id", "")
        audio_key = req.get("audio_key", "")
        languages = req.get("languages") or ["hi-IN", "en-IN"]
        if not re.fullmatch(UUID4_RE, session_id) or audio_key != f"recordings/{session_id}/audio-track.wav":
            return _json_response(400, {"error": "Invalid session_id or audio_key"})

        job_name = f"andaaz-{session_id}"
        output_key = f"jobs/{session_id}/aws-transcribe.json"
        tc = _get_transcribe_client()
        try:
            tc.start_transcription_job(
                TranscriptionJobName=job_name,
                Media={"MediaFileUri": f"s3://{bucket}/{audio_key}"},
                MediaFormat="wav",
                OutputBucketName=bucket,
                OutputKey=output_key,
                IdentifyMultipleLanguages=True,
                LanguageOptions=languages,
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code != "ConflictException":
                return _json_response(500, {"error": f"Transcribe start failed: {code}"})
        return _json_response(200, {"job_name": job_name, "output_key": output_key})

    if action == "transcribe_status":
        job_name = req.get("job_name", "")
        if not re.fullmatch(rf"andaaz-{UUID4_RE}", job_name):
            return _json_response(400, {"error": "Invalid job_name"})
        tc = _get_transcribe_client()
        resp = tc.get_transcription_job(TranscriptionJobName=job_name)
        job = resp["TranscriptionJob"]
        status = job["TranscriptionJobStatus"]
        return _json_response(
            200,
            {
                "job_name": job_name,
                "status": status,
                "failure_reason": job.get("FailureReason"),
            },
        )

    return _json_response(400, {"error": "Unsupported action"})


def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Unified AWS Lambda entrypoint for S3 events and Function URL requests."""
    cfg = _config()
    s3_client = _get_s3_client()

    if "Records" in event:
        return _handle_s3_event(event, s3_client, cfg)
    return _handle_function_url(event, s3_client, cfg)
