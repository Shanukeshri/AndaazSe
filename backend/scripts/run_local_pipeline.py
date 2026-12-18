"""Run the full Andaaz Se AI pipeline locally on a video file (without S3/Lambda).

Usage:
    .venv/bin/python scripts/run_local_pipeline.py "/path/to/video.mp4" "Ven Pongal"
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402
from app.models.schemas import PreRecordingContext, QuantitySource  # noqa: E402
from app.services.ai_pipeline import analyse_visual_frames, transcribe_audio  # noqa: E402
from app.services.alignment import align_speech_and_visuals  # noqa: E402
from app.services.gemini_keys import GeminiKeyManager  # noqa: E402
from app.services.media import extract_transcript_anchored_frames, run_ffmpeg_extract_audio  # noqa: E402
from app.services.recipe_agent import format_recipe_text, synthesize_recipe_with_strands  # noqa: E402


async def run_local(video_path: Path, dish_name: str) -> None:
    settings = get_settings()
    key_manager = GeminiKeyManager(settings)
    slot = key_manager.assign_job_slot()

    session_id = str(uuid.uuid4())
    recipe_id = str(uuid.uuid4())
    out_dir = Path(__file__).resolve().parents[1] / "local_test_output"
    frames_dir = out_dir / "frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    frames_dir.mkdir(parents=True, exist_ok=True)

    context = PreRecordingContext(
        dish_name=dish_name,
        cook_name="Sagar's Kitchen",
        quantity_source=QuantitySource.UNKNOWN,
    )

    print(f"1. Extracting audio from {video_path.name}...")
    audio_path = out_dir / "audio-track.wav"
    run_ffmpeg_extract_audio(video_path, audio_path)
    print(f"   Saved audio: {audio_path} ({audio_path.stat().st_size // 1024} KB)")

    print(f"2. Transcribing audio with {settings.gemini_transcribe_model} (policy={settings.transcript_script_policy})...")
    transcript, slot = await transcribe_audio(session_id, audio_path, context, settings, key_manager, slot)
    (out_dir / "transcript.json").write_text(transcript.model_dump_json(indent=2))
    print(f"   Segments transcribed: {len(transcript.segments)}")

    print("3. Extracting transcript-anchored frames with FFmpeg + OpenCV...")
    selected_frames = extract_transcript_anchored_frames(
        video_path=video_path,
        transcript=transcript,
        frames_dir=frames_dir,
        max_frames=settings.max_frames_per_job,
        baseline_interval_sec=settings.frame_sample_seconds,
    )
    for meta, _ in selected_frames:
        meta.s3_key = f"local_test_output/frames/{meta.frame_id}.jpg"
    print(f"   Selected deduplicated frames: {len(selected_frames)}")

    print(f"4. Analysing frames with {settings.gemini_vision_model}...")
    visuals, slot = await analyse_visual_frames(
        session_id, selected_frames, context, settings, key_manager, slot
    )
    (out_dir / "visual-observations.json").write_text(visuals.model_dump_json(indent=2))
    print(f"   Visual observations: {len(visuals.observations)}")

    print("5. Aligning speech & visual actions deterministically...")
    events = align_speech_and_visuals(session_id, transcript, visuals)
    (out_dir / "cooking-events.json").write_text(events.model_dump_json(indent=2))
    matched = sum(1 for e in events.events if e.match_status == "matched")
    print(f"   Total events: {len(events.events)} (matched: {matched})")

    print(f"6. Synthesizing recipe with Strands Agent ({settings.strands_gemini_model})...")
    recipe, raw_debug, slot = await synthesize_recipe_with_strands(
        session_id=session_id,
        recipe_id=recipe_id,
        recording_object_key=str(video_path),
        context=context,
        transcript=transcript,
        events=events,
        settings=settings,
        key_manager=key_manager,
        slot=slot,
        visuals=visuals,
    )
    (out_dir / "recipe.ai.json").write_text(recipe.model_dump_json(indent=2))
    (out_dir / "recipe.txt").write_text(format_recipe_text(recipe))
    if raw_debug:
        (out_dir / "raw-debug.txt").write_text(raw_debug)

    print("DONE! Outputs saved to:", out_dir)
    print(json.dumps({
        "dish_name": recipe.dish_name,
        "ingredients_count": len(recipe.ingredients),
        "steps_count": len(recipe.steps),
        "clarifications_count": len(recipe.clarifications),
    }, indent=2))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/run_local_pipeline.py <video_path> [dish_name]")
        raise SystemExit(1)
    vpath = Path(sys.argv[1]).expanduser().resolve()
    dname = sys.argv[2] if len(sys.argv) > 2 else "Family Recipe"
    asyncio.run(run_local(vpath, dname))
