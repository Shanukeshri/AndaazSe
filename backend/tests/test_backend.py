"""Backend unit tests for Andaaz Se."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings, validate_uuid4  # noqa: E402
from app.main import app  # noqa: E402
from app.models.schemas import (  # noqa: E402
    TranscriptResult,
    TranscriptSegment,
    VisualObservation,
    VisualObservationsResult,
)
from app.services.alignment import align_speech_and_visuals  # noqa: E402
from app.services.gemini_keys import GeminiKeyManager  # noqa: E402
from app.services.security import sign_hmac, verify_hmac_request  # noqa: E402


def test_uuid4_validation():
    valid = "12345678-1234-4123-8123-123456789abc"
    assert validate_uuid4(valid) == valid
    with pytest.raises(ValueError):
        validate_uuid4("not-a-uuid")
    with pytest.raises(ValueError):
        validate_uuid4("../../../etc/passwd")


def test_gemini_key_project_grouping_and_pinning():
    settings = Settings(
        gemini_api_keys="keyA1,keyA2,keyB1",
        gemini_key_project_ids="proj-a,proj-a,proj-b",
    )
    mgr = GeminiKeyManager(settings)
    slot1 = mgr.assign_job_slot()
    slot2 = mgr.assign_job_slot()
    assert slot1.project_id == "proj-a"
    assert slot2.project_id == "proj-b"
    assert slot1.api_key == "keyA1"
    assert slot2.api_key == "keyB1"


def test_speech_and_visual_alignment_preserves_thoda_sa():
    sid = "12345678-1234-4123-8123-123456789abc"
    transcript = TranscriptResult(
        session_id=sid,
        model_id="gemini-transcribe-1",
        script_policy="romanised_hinglish",
        segments=[
            TranscriptSegment(
                segment_id="seg_001",
                start_sec=35.0,
                end_sec=37.0,
                text="Thoda sa ghee daal do.",
            )
        ],
    )
    visuals = VisualObservationsResult(
        session_id=sid,
        model_id="gemini-4-hydrogen",
        observations=[
            VisualObservation(
                frame_id="frame_0001",
                timestamp_sec=38.0,
                s3_key=f"recordings/{sid}/frames/frame_0001.jpg",
                visible_ingredients=["ghee", "kadhai"],
                observable_action="pouring ghee into pan",
            )
        ],
    )
    res = align_speech_and_visuals(sid, transcript, visuals)
    assert len(res.events) == 1
    evt = res.events[0]
    assert evt.match_status == "matched"
    assert "Thoda sa ghee" in (evt.spoken_instruction or "")
    assert evt.supporting_frame_ids == ["frame_0001"]


def test_hmac_replay_protection():
    secret = "test-secret-xyz"
    ts = str(int(time.time()))
    body = json.dumps({"hello": "world"})
    sig = sign_hmac(secret, ts, body)
    assert verify_hmac_request(secret, ts, sig, body) is True
    # Replay of exact same signature must be rejected
    assert verify_hmac_request(secret, ts, sig, body) is False


def test_demo_fallback_endpoint_requires_access_code():
    from app.config import get_settings

    client = TestClient(app)
    resp_unauth = client.get("/api/demo-fallback")
    assert resp_unauth.status_code == 401

    code = get_settings().demo_access_code
    resp_ok = client.get("/api/demo-fallback", headers={"X-Demo-Access-Code": code})
    assert resp_ok.status_code == 200
    data = resp_ok.json()
    assert data["is_demo_fallback"] is True
    assert "Gajar ka Halwa" in data["dish_name"]
