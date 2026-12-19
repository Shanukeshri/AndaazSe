"""Direct Google Gen AI SDK calls for transcription and visual cooking understanding.

Uses inline audio/image payloads (never project-scoped File API handles) so
job-pinned keys remain self-contained. All Gemini calls go through
`GeminiKeyManager.execute_with_pinned_slot`.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from app.config import Settings
from app.models.schemas import (
    FrameMetadata,
    PreRecordingContext,
    TranscriptResult,
    TranscriptSegment,
    TranscriptWord,
    VisualObservation,
    VisualObservationsResult,
)
from app.services.gemini_keys import GeminiKeyManager, KeySlot
from app.services.lambda_broker import LambdaBroker

logger = logging.getLogger("andaaz_se.ai_pipeline")


class _RawTranscriptResponse(BaseModel):
    language_summary: str = "Hinglish / mixed"
    segments: list[TranscriptSegment] = Field(default_factory=list)


class _RawVisionObservation(BaseModel):
    frame_id: str
    visible_ingredients: list[str] = Field(default_factory=list)
    visible_utensils: list[str] = Field(default_factory=list)
    observable_action: str | None = None
    gesture_quantity_cue: str | None = None
    cooking_stage: str | None = None
    appearance_cue: str | None = None
    confidence_note: str | None = None


class _RawVisionBatchResponse(BaseModel):
    observations: list[_RawVisionObservation] = Field(default_factory=list)


def _script_policy_instruction(policy: str) -> str:
    if policy == "romanised_hinglish":
        return (
            "Write Hindi/regional words in natural Romanised Hinglish (e.g. 'thoda sa ghee daal do', "
            "'achhe se bhuno') and keep English words in English. Do NOT translate Hindi phrases to English."
        )
    if policy == "devanagari":
        return "Write Hindi words in Devanagari and English words in Latin script. Do NOT translate."
    return "Preserve the original spoken words and code-switching in the model's natural script without translating."


def _parse_aws_transcribe_json(session_id: str, raw: dict[str, Any], script_policy: str) -> TranscriptResult:
    """Convert Amazon Transcribe output JSON into timestamped TranscriptSegments."""
    results = raw.get("results") or {}
    items = results.get("items") or []

    segments: list[TranscriptSegment] = []
    cur_words: list[TranscriptWord] = []
    cur_tokens: list[str] = []
    seg_start: float | None = None
    seg_end: float = 0.0
    seg_idx = 1

    def _flush() -> None:
        nonlocal cur_words, cur_tokens, seg_start, seg_end, seg_idx
        if not cur_tokens or seg_start is None:
            return
        text = " ".join(cur_tokens).replace(" ,", ",").replace(" .", ".").replace(" ?", "?")
        segments.append(
            TranscriptSegment(
                segment_id=f"seg_{seg_idx:03d}",
                start_sec=round(seg_start, 2),
                end_sec=round(max(seg_start, seg_end), 2),
                text=text.strip(),
                words=cur_words,
            )
        )
        seg_idx += 1
        cur_words = []
        cur_tokens = []
        seg_start = None

    for item in items:
        alts = item.get("alternatives") or []
        content = alts[0].get("content", "") if alts else ""
        if not content:
            continue
        if item.get("type") == "punctuation":
            cur_tokens.append(content)
            if content in (".", "?", "!") and len(cur_tokens) >= 6:
                _flush()
            continue

        start_t = float(item.get("start_time", seg_end))
        end_t = float(item.get("end_time", start_t))
        if seg_start is None:
            seg_start = start_t
        seg_end = end_t
        cur_tokens.append(content)
        cur_words.append(TranscriptWord(word=content, start_sec=start_t, end_sec=end_t))

        if len(cur_words) >= 18 or (seg_end - seg_start >= 8.0):
            _flush()

    _flush()
    return TranscriptResult(
        session_id=session_id,
        model_id="amazon-transcribe",
        script_policy=script_policy,
        language_summary="Amazon Transcribe (multi-language)",
        segments=segments,
    )


async def _try_aws_transcribe(
    session_id: str,
    audio_s3_key: str,
    settings: Settings,
    broker: LambdaBroker,
    timeout_sec: int = 90,
) -> TranscriptResult:
    languages = [x.strip() for x in settings.aws_transcribe_languages.split(",") if x.strip()] or ["hi-IN", "en-IN"]
    started = await broker.transcribe_start(session_id, audio_s3_key, languages)
    job_name = started["job_name"]
    output_key = started["output_key"]

    elapsed = 0
    while elapsed < timeout_sec:
        await asyncio.sleep(3)
        elapsed += 3
        st = await broker.transcribe_status(job_name)
        status = st.get("status")
        if status == "COMPLETED":
            raw = await broker.get_json(output_key)
            if not raw:
                raise RuntimeError("Amazon Transcribe completed but output JSON missing in S3")
            parsed = _parse_aws_transcribe_json(session_id, raw, settings.transcript_script_policy)
            if not parsed.segments:
                raise RuntimeError("Amazon Transcribe returned 0 segments")
            return parsed
        if status == "FAILED":
            raise RuntimeError(f"Amazon Transcribe failed: {st.get('failure_reason')}")

    raise TimeoutError(f"Amazon Transcribe timed out after {timeout_sec}s")


async def transcribe_audio(
    session_id: str,
    audio_path: Path,
    context: PreRecordingContext,
    settings: Settings,
    key_manager: GeminiKeyManager,
    slot: KeySlot,
    broker: LambdaBroker | None = None,
    audio_s3_key: str | None = None,
) -> tuple[TranscriptResult, KeySlot]:
    """Transcribe extracted WAV audio: tries Amazon Transcribe first when configured, with Gemini fallback."""
    if (
        settings.transcribe_provider == "aws_first"
        and broker is not None
        and audio_s3_key is not None
        and settings.lambda_presign_function_url
        and not settings.lambda_presign_function_url.startswith("REPLACE_")
    ):
        try:
            logger.info("Attempting Amazon Transcribe first for session=%s", session_id)
            aws_result = await _try_aws_transcribe(session_id, audio_s3_key, settings, broker)
            return aws_result, slot
        except Exception as exc:  # noqa: BLE001
            logger.warning("Amazon Transcribe unavailable/failed (%s); falling back to Gemini", exc)

    audio_bytes = audio_path.read_bytes()
    vocab_hints = [
        context.dish_name or "",
        context.primary_ingredient or "",
        "thoda sa",
        "jab tak",
        "achhe se bhuno",
        "ghee",
        "kadhai",
        "katori",
        "chammach",
        "gaadha",
    ]
    vocab_str = ", ".join(v for v in vocab_hints if v)

    prompt = (
        "Transcribe this family cooking audio accurately.\n"
        f"Script policy: {_script_policy_instruction(settings.transcript_script_policy)}\n"
        f"Custom cooking vocabulary hints: {vocab_str}.\n"
        "Preserve vague quantity phrases like 'thoda sa', 'ek chutki', 'andaaze se' verbatim.\n"
        "Return JSON matching the schema with segment_id (seg_001, ...), start_sec, end_sec, text, "
        "speaker (if distinguishable), and word timestamps where available."
    )

    async def _call(api_key: str) -> TranscriptResult:
        def _sync_call() -> TranscriptResult:
            client = genai.Client(api_key=api_key)

            # 1. Verbatim transcription with gemini-transcribe-1 (does not support JSON mode)
            t_resp = client.models.generate_content(
                model=settings.gemini_transcribe_model,
                contents=[
                    types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav"),
                    (
                        "Transcribe this family cooking audio verbatim. "
                        f"Custom cooking vocabulary hints: {vocab_str}."
                    ),
                ],
            )
            verbatim_text = t_resp.text or ""
            lang_code = "hi-en"
            if t_resp.candidates and t_resp.candidates[0].content and t_resp.candidates[0].content.parts:
                part0 = t_resp.candidates[0].content.parts[0]
                if getattr(part0, "audio_transcription", None):
                    at = part0.audio_transcription
                    verbatim_text = getattr(at, "text", None) or verbatim_text
                    lang_code = getattr(at, "language_code", None) or lang_code

            # 2. Segment & timestamp the verbatim transcript using gemini-4-hydrogen (supports JSON schema + audio)
            seg_prompt = (
                "Align the following verbatim cooking transcript to the audio and split it into "
                "chronological segments with accurate `start_sec` and `end_sec` timestamps.\n"
                f"Script policy: {_script_policy_instruction(settings.transcript_script_policy)}\n"
                "Preserve vague quantity phrases like 'thoda sa', 'ek chutki', 'andaaze se', "
                "or 'jitna khujli utna' verbatim.\n"
                f"VERBATIM TRANSCRIPT ({lang_code}):\n{verbatim_text}"
            )
            s_resp = client.models.generate_content(
                model=settings.gemini_vision_model,
                contents=[
                    types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav"),
                    seg_prompt,
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_RawTranscriptResponse,
                    temperature=0.1,
                ),
            )
            parsed = _RawTranscriptResponse.model_validate_json(s_resp.text or "{}")
            return TranscriptResult(
                session_id=session_id,
                model_id=f"{settings.gemini_transcribe_model}+{settings.gemini_vision_model}",
                script_policy=settings.transcript_script_policy,
                language_summary=parsed.language_summary or lang_code,
                segments=parsed.segments,
            )

        return await asyncio.to_thread(_sync_call)

    return await key_manager.execute_with_pinned_slot(slot, _call)


async def analyse_visual_frames(
    session_id: str,
    frames: list[tuple[FrameMetadata, Path]],
    context: PreRecordingContext,
    settings: Settings,
    key_manager: GeminiKeyManager,
    slot: KeySlot,
    batch_size: int = 8,
) -> tuple[VisualObservationsResult, KeySlot]:
    """Analyse selected frames in small batches with Gemini 4 Hydrogen.

    The model must cite supplied `frame_id` values; the backend attaches the
    authoritative `timestamp_sec` and `s3_key` from `FrameMetadata`.
    """
    frame_lookup: dict[str, FrameMetadata] = {meta.frame_id: meta for meta, _ in frames}
    all_observations: list[VisualObservation] = []
    current_slot = slot

    for i in range(0, len(frames), batch_size):
        batch = frames[i : i + batch_size]
        parts: list[Any] = [
            (
                f"You are analysing cooking frames for '{context.dish_name or 'a home-cooked dish'}'.\n"
                "For each supplied frame, return an observation citing its exact `frame_id`.\n"
                "Describe ONLY what is visibly supported: visible_ingredients, visible_utensils, "
                "observable_action (pouring, stirring, roasting, etc.), gesture_quantity_cue "
                "(any visible hand/portion gesture or container scale such as a two-finger pinch, "
                "cupped palm, heaped vs. level teaspoon/tablespoon, small prep bowl, or brief pour stream), "
                "cooking_stage, appearance_cue (colour, thickness, texture, foaming, browning — especially "
                "any 'perfect moment' stopping cue), and confidence_note.\n"
                "Rules:\n"
                "- Do NOT invent timestamps or frame_ids.\n"
                "- Do NOT treat a spoon resting in a frame as proof an ingredient was added.\n"
                "- Do NOT guess exact grams, burner temperature, or internal food temperature."
            )
        ]
        for meta, path in batch:
            parts.append(f"Frame ID: {meta.frame_id} (timestamp_sec={meta.timestamp_sec:.2f})")
            parts.append(types.Part.from_bytes(data=path.read_bytes(), mime_type="image/jpeg"))

        async def _call(api_key: str, batch_parts: list[Any] = parts) -> _RawVisionBatchResponse:
            def _sync_call() -> str:
                client = genai.Client(api_key=api_key)
                resp = client.models.generate_content(
                    model=settings.gemini_vision_model,
                    contents=batch_parts,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=_RawVisionBatchResponse,
                        temperature=0.2,
                    ),
                )
                return resp.text or "{}"

            raw_text = await asyncio.to_thread(_sync_call)
            return _RawVisionBatchResponse.model_validate_json(raw_text)

        batch_resp, current_slot = await key_manager.execute_with_pinned_slot(current_slot, _call)
        for obs in batch_resp.observations:
            meta = frame_lookup.get(obs.frame_id)
            if not meta:
                logger.warning("Ignoring vision observation with unknown frame_id=%s", obs.frame_id)
                continue
            all_observations.append(
                VisualObservation(
                    frame_id=meta.frame_id,
                    timestamp_sec=meta.timestamp_sec,
                    s3_key=meta.s3_key,
                    visible_ingredients=obs.visible_ingredients,
                    visible_utensils=obs.visible_utensils,
                    observable_action=obs.observable_action,
                    gesture_quantity_cue=obs.gesture_quantity_cue,
                    cooking_stage=obs.cooking_stage,
                    appearance_cue=obs.appearance_cue,
                    confidence_note=obs.confidence_note,
                )
            )

    all_observations.sort(key=lambda o: o.timestamp_sec)
    return (
        VisualObservationsResult(
            session_id=session_id,
            model_id=settings.gemini_vision_model,
            observations=all_observations,
        ),
        current_slot,
    )
