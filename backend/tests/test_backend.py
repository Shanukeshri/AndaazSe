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


def test_jwt_auth_register_login_and_protected_endpoint(monkeypatch):
    monkeypatch.setattr("app.services.user_store._s3_configured", lambda _s: False)
    client = TestClient(app)

    # Unauthenticated request must fail with 401
    resp_unauth = client.get("/api/demo-fallback")
    assert resp_unauth.status_code == 401

    # Register a new user
    resp_reg = client.post("/api/auth/register", json={"username": "shanu_test", "password": "secret-password"})
    assert resp_reg.status_code == 200
    reg_data = resp_reg.json()
    assert reg_data["username"] == "shanu_test"
    assert reg_data["token_type"] == "bearer"
    token = reg_data["access_token"]

    # Wrong password must fail
    resp_bad = client.post("/api/auth/login", json={"username": "shanu_test", "password": "wrong-password"})
    assert resp_bad.status_code == 401

    # Valid login returns JWT
    resp_login = client.post("/api/auth/login", json={"username": "shanu_test", "password": "secret-password"})
    assert resp_login.status_code == 200
    login_token = resp_login.json()["access_token"]

    # Protected endpoints succeed with Bearer JWT
    resp_me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {login_token}"})
    assert resp_me.status_code == 200
    assert resp_me.json()["username"] == "shanu_test"

    resp_ok = client.get("/api/demo-fallback", headers={"Authorization": f"Bearer {token}"})
    assert resp_ok.status_code == 200
    data = resp_ok.json()
    assert data["is_demo_fallback"] is True
    assert "Gajar ka Halwa" in data["dish_name"]

    # Per-username cookbook isolation
    resp_save = client.post(
        "/api/cookbook",
        headers={"Authorization": f"Bearer {token}"},
        json={"recipe_id": "rec-1", "session_id": "ses-1", "dish_name": "Ven Pongal", "created_at_iso": "2026-12-19T00:00:00Z"},
    )
    assert resp_save.status_code == 200
    assert len(resp_save.json()) == 1

    resp_reg2 = client.post("/api/auth/register", json={"username": "other_cook", "password": "secret-password"})
    token2 = resp_reg2.json()["access_token"]
    resp_list2 = client.get("/api/cookbook", headers={"Authorization": f"Bearer {token2}"})
    assert resp_list2.status_code == 200
    assert resp_list2.json() == []


@pytest.mark.asyncio
async def test_audio_only_pipeline_skips_video_phase(monkeypatch, tmp_path):
    from app.models.schemas import InternalProcessRequest, JobStage, RecipeDocument
    from app.services.job_runner import JobRunner

    settings = Settings(gemini_api_keys="test-key", gemini_key_project_ids="proj-1")
    runner = JobRunner(settings)

    recorded_stages: list[tuple[JobStage, str]] = []

    async def fake_write_status(session_id, recipe_id, object_key, stage, message, error=None):
        recorded_stages.append((stage, message))

    class FakeBroker:
        async def get_json(self, key):
            if key.endswith("status.json"):
                return {"recipe_id": "rec-audio-1"}
            if key.endswith("consent.json"):
                return {"accepted": True, "context": {"dish_name": "Masala Chai"}}
            return None

        async def download_to_path(self, url, dest):
            dest.write_bytes(b"fake-mp3")

        async def put_file(self, key, file_path, content_type):
            return None

        async def put_json(self, key, payload):
            return None

    async def fake_transcribe(*args, **kwargs):
        return (
            TranscriptResult(
                session_id="12345678-1234-4123-8123-123456789abc",
                model_id="test",
                script_policy="romanised_hinglish",
                segments=[TranscriptSegment(segment_id="seg_001", start_sec=0.0, end_sec=2.0, text="Doodh ubalo")],
            ),
            args[5],
        )

    async def fake_synthesize(**kwargs):
        return (
            RecipeDocument(
                recipe_id="rec-audio-1",
                session_id="12345678-1234-4123-8123-123456789abc",
                version="ai",
                is_demo_fallback=False,
                dish_name="Masala Chai",
                created_at_iso="2026-12-19T00:00:00Z",
                updated_at_iso="2026-12-19T00:00:00Z",
                limitations_note="Audio-only",
            ),
            None,
            kwargs["slot"],
        )

    def fail_if_called(*args, **kwargs):
        raise AssertionError("Video frame extraction/visual analysis must be skipped for audio-only uploads")

    monkeypatch.setattr(runner, "_broker", FakeBroker())
    monkeypatch.setattr(runner, "write_status_and_heartbeat", fake_write_status)
    monkeypatch.setattr("app.services.job_runner.run_ffmpeg_extract_audio", lambda src, dst: dst.write_bytes(b"wav"))
    monkeypatch.setattr("app.services.job_runner.transcribe_audio", fake_transcribe)
    monkeypatch.setattr("app.services.job_runner.extract_transcript_anchored_frames", fail_if_called)
    monkeypatch.setattr("app.services.job_runner.analyse_visual_frames", fail_if_called)
    monkeypatch.setattr("app.services.job_runner.synthesize_recipe_with_strands", fake_synthesize)

    req = InternalProcessRequest(
        session_id="12345678-1234-4123-8123-123456789abc",
        object_key="recordings/12345678-1234-4123-8123-123456789abc/original.mp3",
        content_type="audio/mpeg",
        size_bytes=1234,
        get_url="https://example.com/audio.mp3",
    )
    await runner.process_job(req)

    stages = [s for s, _ in recorded_stages]
    assert JobStage.ANALYSING_VISUALS not in stages
    assert JobStage.ALIGNING_EVENTS not in stages
    assert stages == [
        JobStage.EXTRACTING_MEDIA,
        JobStage.TRANSCRIBING,
        JobStage.BUILDING_RECIPE,
        JobStage.READY_FOR_REVIEW,
    ]


@pytest.mark.asyncio
async def test_job_runner_retries_3_times_without_backoff(monkeypatch):
    from app.models.schemas import InternalProcessRequest, JobStage
    from app.services.job_runner import JobRunner

    settings = Settings(gemini_api_keys="test-key", gemini_key_project_ids="proj-1")
    runner = JobRunner(settings)

    attempts = 0
    recorded_stages: list[JobStage] = []

    async def flaky_pipeline(req):
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise RuntimeError("transient error")

    async def fake_write_status(session_id, recipe_id, object_key, stage, message, error=None):
        recorded_stages.append(stage)

    sleep_calls: list[float] = []

    async def fake_sleep(delay):
        sleep_calls.append(delay)

    monkeypatch.setattr(runner, "_run_pipeline", flaky_pipeline)
    monkeypatch.setattr(runner, "write_status_and_heartbeat", fake_write_status)
    monkeypatch.setattr("app.services.job_runner.asyncio.sleep", fake_sleep)

    req = InternalProcessRequest(
        session_id="12345678-1234-4123-8123-123456789abc",
        object_key="recordings/12345678-1234-4123-8123-123456789abc/original.mp3",
        content_type="audio/mpeg",
        size_bytes=1234,
        get_url="https://example.com/audio.mp3",
    )
    await runner.process_job(req)

    assert attempts == 3
    assert sleep_calls == []
    assert JobStage.FAILED not in recorded_stages


@pytest.mark.asyncio
async def test_gemini_key_manager_retries_3_times_without_backoff(monkeypatch):
    settings = Settings(
        gemini_api_keys="key1",
        gemini_key_project_ids="proj-1",
        gemini_max_retries=3,
    )
    mgr = GeminiKeyManager(settings)
    slot = mgr.assign_job_slot()

    sleep_calls: list[float] = []

    async def fake_sleep(delay):
        sleep_calls.append(delay)

    monkeypatch.setattr("app.services.gemini_keys.asyncio.sleep", fake_sleep)

    calls = 0

    async def flaky_call(_api_key: str) -> str:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
        return "ok"

    result, _ = await mgr.execute_with_pinned_slot(slot, flaky_call)
    assert result == "ok"
    assert calls == 3
    assert sleep_calls == []


def test_format_extracted_evidence_text_dumps_all_sections():
    from app.models.schemas import CookingEvent, CookingEventsResult, PreRecordingContext, QuantitySource
    from app.services.recipe_agent import _format_extracted_evidence_text

    sid = "12345678-1234-4123-8123-123456789abc"
    ctx = PreRecordingContext(
        dish_name="Gajar Ka Halwa",
        cook_name="Dadi",
        servings=4,
        primary_ingredient="carrots",
        primary_quantity="500 g",
        quantity_source=QuantitySource.WEIGHED,
        note="Keep sugar moderate",
    )
    transcript = TranscriptResult(
        session_id=sid,
        model_id="test",
        script_policy="romanised_hinglish",
        segments=[TranscriptSegment(segment_id="seg_001", start_sec=1.0, end_sec=3.0, text="Thoda sa ghee daal do")],
    )
    visuals = VisualObservationsResult(
        session_id=sid,
        model_id="test",
        observations=[
            VisualObservation(
                frame_id="frame_0001",
                timestamp_sec=2.0,
                visible_ingredients=["ghee"],
                visible_utensils=["kadhai"],
                observable_action="pouring ghee",
                gesture_quantity_cue="2 tbsp ladle pour",
            )
        ],
    )
    events = CookingEventsResult(
        session_id=sid,
        events=[
            CookingEvent(
                event_id="evt_001",
                start_sec=1.0,
                end_sec=3.0,
                spoken_instruction="Thoda sa ghee daal do",
                visual_action="pouring ghee",
                gesture_quantity_cue="2 tbsp ladle pour",
                ingredients=["ghee"],
                utensils=["kadhai"],
                match_status="matched",
            )
        ],
    )

    dumped = _format_extracted_evidence_text(ctx, transcript, events, visuals)
    assert "=== PRE-RECORDING CONTEXT ===" in dumped
    assert "Gajar Ka Halwa" in dumped
    assert "=== FULL TRANSCRIPT" in dumped
    assert "Thoda sa ghee daal do" in dumped
    assert "=== VISUAL FRAME OBSERVATIONS ===" in dumped
    assert "2 tbsp ladle pour" in dumped
    assert "=== ALIGNED COOKING EVENTS ===" in dumped
    assert "evt_001" in dumped
