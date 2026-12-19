"""Single-concurrency background job runner with S3 status & heartbeat persistence."""

from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from app.config import Settings
from app.models.schemas import (
    HeartbeatRecord,
    InternalProcessRequest,
    JobStage,
    JobStatus,
    PreRecordingContext,
    VisualObservationsResult,
)
from app.services.ai_pipeline import analyse_visual_frames, transcribe_audio
from app.services.alignment import align_speech_and_visuals
from app.services.gemini_keys import GeminiKeyManager
from app.services.lambda_broker import LambdaBroker
from app.services.media import extract_transcript_anchored_frames, run_ffmpeg_extract_audio
from app.services.recipe_agent import synthesize_recipe_with_strands
from app.services.user_store import upsert_user_cookbook_entry

logger = logging.getLogger("andaaz_se.job_runner")

STAGE_LABELS: dict[JobStage, str] = {
    JobStage.UPLOAD_COMPLETED: "Upload completed",
    JobStage.EXTRACTING_MEDIA: "Extracting audio and video frames",
    JobStage.TRANSCRIBING: "Transcribing Dadi's speech",
    JobStage.ANALYSING_VISUALS: "Analysing cooking visuals",
    JobStage.ALIGNING_EVENTS: "Matching speech with actions",
    JobStage.BUILDING_RECIPE: "Building the recipe",
    JobStage.READY_FOR_REVIEW: "Ready for review",
    JobStage.INTERRUPTED: "Interrupted (stale heartbeat)",
    JobStage.FAILED: "Processing failed",
}


class JobRunner:
    """Runs one active processing job at a time (Render Free 512 MB RAM constraint)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._semaphore = asyncio.Semaphore(1)
        self._key_manager = GeminiKeyManager(settings)
        self._broker = LambdaBroker(settings)

    async def write_status_and_heartbeat(
        self,
        session_id: str,
        recipe_id: str,
        object_key: str | None,
        stage: JobStage,
        message: str,
        error: str | None = None,
    ) -> None:
        now_epoch = int(time.time())
        now_iso = datetime.now(timezone.utc).isoformat()
        status = JobStatus(
            session_id=session_id,
            recipe_id=recipe_id,
            object_key=object_key,
            stage=stage,
            stage_label=STAGE_LABELS[stage],
            message=message,
            updated_at_iso=now_iso,
            updated_at_epoch=now_epoch,
            error=error,
        )
        heartbeat = HeartbeatRecord(
            session_id=session_id,
            stage=stage,
            updated_at_epoch=now_epoch,
            updated_at_iso=now_iso,
            message=message,
        )
        await self._broker.put_json(f"jobs/{session_id}/status.json", status.model_dump())
        await self._broker.put_json(f"jobs/{session_id}/heartbeat.json", heartbeat.model_dump())

    async def process_job(self, req: InternalProcessRequest) -> None:
        async with self._semaphore:
            await self._run_pipeline(req)

    async def _run_pipeline(self, req: InternalProcessRequest) -> None:
        session_id = req.session_id
        tmp_dir = Path(tempfile.mkdtemp(prefix=f"andaaz_{session_id[:8]}_"))
        recipe_id = session_id  # fallback if status.json not found

        try:
            existing_status = await self._broker.get_json(f"jobs/{session_id}/status.json")
            if existing_status and existing_status.get("recipe_id"):
                recipe_id = existing_status["recipe_id"]

            # Verify consent was recorded before processing
            consent = await self._broker.get_json(f"jobs/{session_id}/consent.json")
            if not consent or not consent.get("accepted"):
                await self.write_status_and_heartbeat(
                    session_id,
                    recipe_id,
                    req.object_key,
                    JobStage.FAILED,
                    "Explicit recording consent was not found.",
                    error="Consent required before AI processing.",
                )
                return

            context_data = consent.get("context") or {}
            context = PreRecordingContext.model_validate(context_data)

            # Stage 2: Download video & extract audio first
            await self.write_status_and_heartbeat(
                session_id,
                recipe_id,
                req.object_key,
                JobStage.EXTRACTING_MEDIA,
                "Downloading recording and extracting audio track...",
            )
            ext = req.object_key.rsplit(".", 1)[-1]
            video_path = tmp_dir / f"original.{ext}"
            await self._broker.download_to_path(req.get_url, video_path)

            audio_path = tmp_dir / "audio-track.wav"
            await asyncio.to_thread(run_ffmpeg_extract_audio, video_path, audio_path)
            audio_s3_key = f"recordings/{session_id}/audio-track.wav"
            await self._broker.put_file(
                audio_s3_key,
                audio_path,
                "audio/wav",
            )

            # Assign & pin one Gemini key/project for this job
            slot = self._key_manager.assign_job_slot()

            # Stage 3: Transcribe audio (Amazon Transcribe first if configured, Gemini fallback)
            await self.write_status_and_heartbeat(
                session_id,
                recipe_id,
                req.object_key,
                JobStage.TRANSCRIBING,
                "Transcribing spoken instructions and Hinglish cues...",
            )
            transcript, slot = await transcribe_audio(
                session_id,
                audio_path,
                context,
                self._settings,
                self._key_manager,
                slot,
                broker=self._broker,
                audio_s3_key=audio_s3_key,
            )
            await self._broker.put_json(f"jobs/{session_id}/transcript.json", transcript.model_dump())

            # Transcript-first frame extraction
            await self.write_status_and_heartbeat(
                session_id,
                recipe_id,
                req.object_key,
                JobStage.EXTRACTING_MEDIA,
                "Selecting transcript-anchored cooking frames...",
            )
            frames_dir = tmp_dir / "frames"
            selected_frames = await asyncio.to_thread(
                extract_transcript_anchored_frames,
                video_path,
                transcript,
                frames_dir,
                self._settings.max_frames_per_job,
                self._settings.frame_sample_seconds,
            )

            for meta, fpath in selected_frames:
                s3_frame_key = f"recordings/{session_id}/frames/{meta.frame_id}.jpg"
                meta.s3_key = s3_frame_key
                await self._broker.put_file(s3_frame_key, fpath, "image/jpeg")

            # Stage 4: Visual cooking understanding (skip cleanly for audio-only uploads)
            if selected_frames:
                await self.write_status_and_heartbeat(
                    session_id,
                    recipe_id,
                    req.object_key,
                    JobStage.ANALYSING_VISUALS,
                    f"Analysing {len(selected_frames)} selected cooking frames...",
                )
                visuals, slot = await analyse_visual_frames(
                    session_id, selected_frames, context, self._settings, self._key_manager, slot
                )
            else:
                await self.write_status_and_heartbeat(
                    session_id,
                    recipe_id,
                    req.object_key,
                    JobStage.ANALYSING_VISUALS,
                    "Audio-only upload detected; building recipe from spoken cues...",
                )
                visuals = VisualObservationsResult(
                    session_id=session_id,
                    model_id="audio-only",
                    observations=[],
                )
            await self._broker.put_json(f"jobs/{session_id}/visual-observations.json", visuals.model_dump())

            # Stage 5: Deterministic speech + action alignment
            await self.write_status_and_heartbeat(
                session_id,
                recipe_id,
                req.object_key,
                JobStage.ALIGNING_EVENTS,
                "Matching spoken instructions with visible cooking actions...",
            )
            cooking_events = align_speech_and_visuals(session_id, transcript, visuals)
            await self._broker.put_json(f"jobs/{session_id}/cooking-events.json", cooking_events.model_dump())

            # Stage 6: Single bounded Strands Agent recipe synthesis
            await self.write_status_and_heartbeat(
                session_id,
                recipe_id,
                req.object_key,
                JobStage.BUILDING_RECIPE,
                "Building beginner-friendly recipe with evidence and uncertainty notes...",
            )
            recipe, raw_debug, slot = await synthesize_recipe_with_strands(
                session_id=session_id,
                recipe_id=recipe_id,
                recording_object_key=req.object_key,
                context=context,
                transcript=transcript,
                events=cooking_events,
                settings=self._settings,
                key_manager=self._key_manager,
                slot=slot,
                visuals=visuals,
            )
            if raw_debug:
                await self._broker.put_json(f"jobs/{session_id}/raw-debug.json", {"raw_error": raw_debug})

            # Save immutable AI recipe
            await self._broker.put_json(f"recipes/{recipe_id}/recipe.ai.json", recipe.model_dump())

            # Persist recipe to the user's cookbook in S3 even if they closed the browser tab
            owner_username = consent.get("username")
            if isinstance(owner_username, str) and owner_username.strip():
                first_frame_key = next(
                    (s.evidence_frame_keys[0] for s in recipe.steps if s.evidence_frame_keys),
                    None,
                )
                await upsert_user_cookbook_entry(
                    owner_username,
                    {
                        "recipe_id": recipe.recipe_id,
                        "session_id": recipe.session_id,
                        "dish_name": recipe.dish_name,
                        "cook_name": recipe.cook_name,
                        "created_at_iso": recipe.created_at_iso,
                        "thumbnail_key": first_frame_key,
                        "is_demo_fallback": False,
                    },
                    self._settings,
                )

            # Stage 7: Ready for review
            await self.write_status_and_heartbeat(
                session_id,
                recipe_id,
                req.object_key,
                JobStage.READY_FOR_REVIEW,
                "Recipe is ready for review and clarification.",
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Job failed for session=%s", session_id)
            try:
                await self.write_status_and_heartbeat(
                    session_id,
                    recipe_id,
                    req.object_key,
                    JobStage.FAILED,
                    "Processing failed. You can retry this job.",
                    error=str(exc)[:300],
                )
            except Exception:  # noqa: BLE001
                logger.exception("Failed to persist failure status for session=%s", session_id)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
