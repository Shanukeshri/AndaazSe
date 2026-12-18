"""Unit tests for AWS Lambda presign and S3 trigger handler."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import handler  # noqa: E402

VALID_SESSION_ID = "12345678-1234-4123-8123-123456789abc"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    monkeypatch.setenv("S3_BUCKET_NAME", "andaaz-test-bucket")
    monkeypatch.setenv("BACKEND_PROCESS_URL", "https://backend.example.com/internal/process")
    monkeypatch.setenv("INTERNAL_JOB_SECRET", "internal-secret-123")
    monkeypatch.setenv("LAMBDA_PRESIGN_SHARED_SECRET", "presign-secret-456")
    monkeypatch.setenv("MAX_UPLOAD_MB", "100")


def _make_signed_url_event(body_dict: dict, secret: str = "presign-secret-456", ts: int | None = None):
    body = json.dumps(body_dict)
    timestamp = str(ts if ts is not None else int(time.time()))
    sig = handler.sign_hmac(secret, timestamp, body)
    return {
        "headers": {"x-timestamp": timestamp, "x-signature": sig},
        "body": body,
        "isBase64Encoded": False,
    }


def test_presign_post_enforces_size_limit():
    mock_s3 = MagicMock()
    mock_s3.generate_presigned_post.return_value = {
        "url": "https://s3.example.com/andaaz-test-bucket",
        "fields": {"key": f"recordings/{VALID_SESSION_ID}/original.mp4"},
    }
    event = _make_signed_url_event(
        {
            "action": "presign_post",
            "session_id": VALID_SESSION_ID,
            "extension": "mp4",
            "content_type": "video/mp4",
        }
    )
    with patch.object(handler, "_get_s3_client", return_value=mock_s3):
        resp = handler.lambda_handler(event)

    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["object_key"] == f"recordings/{VALID_SESSION_ID}/original.mp4"
    conditions = mock_s3.generate_presigned_post.call_args.kwargs["Conditions"]
    assert ["content-length-range", 1, 100 * 1024 * 1024] in conditions


def test_presign_rejects_expired_hmac():
    event = _make_signed_url_event(
        {"action": "presign_get", "key": f"jobs/{VALID_SESSION_ID}/status.json"},
        ts=int(time.time()) - 900,
    )
    with patch.object(handler, "_get_s3_client", return_value=MagicMock()):
        resp = handler.lambda_handler(event)
    assert resp["statusCode"] == 401


def test_s3_event_duplicate_ignored_via_conditional_lock():
    mock_s3 = MagicMock()
    mock_s3.head_object.return_value = {"ContentLength": 10240, "ContentType": "video/mp4"}
    mock_s3.put_object.side_effect = ClientError(
        {"Error": {"Code": "PreconditionFailed", "Message": "At least one pre-condition did not hold"}},
        "PutObject",
    )

    s3_event = {
        "Records": [
            {
                "s3": {
                    "bucket": {"name": "andaaz-test-bucket"},
                    "object": {"key": f"recordings/{VALID_SESSION_ID}/original.mp4"},
                }
            }
        ]
    }
    with patch.object(handler, "_get_s3_client", return_value=mock_s3), patch.object(
        handler, "_notify_backend"
    ) as mock_notify:
        res = handler.lambda_handler(s3_event)

    assert res["results"][0]["status"] == "duplicate_ignored"
    mock_notify.assert_not_called()


def test_s3_event_dispatches_backend_with_hmac():
    mock_s3 = MagicMock()
    mock_s3.head_object.return_value = {"ContentLength": 20480, "ContentType": "video/webm"}
    mock_s3.generate_presigned_url.return_value = "https://s3.example.com/signed-get"

    s3_event = {
        "Records": [
            {
                "s3": {
                    "bucket": {"name": "andaaz-test-bucket"},
                    "object": {"key": f"recordings/{VALID_SESSION_ID}/original.webm"},
                }
            }
        ]
    }
    with patch.object(handler, "_get_s3_client", return_value=mock_s3), patch.object(
        handler, "_notify_backend", return_value=(202, '{"accepted":true}')
    ) as mock_notify:
        res = handler.lambda_handler(s3_event)

    assert res["results"][0]["status"] == "dispatched"
    mock_s3.put_object.assert_called_once()
    assert mock_s3.put_object.call_args.kwargs["IfNoneMatch"] == "*"
    mock_notify.assert_called_once()
