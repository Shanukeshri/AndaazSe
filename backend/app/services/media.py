"""Media extraction and transcript-first frame selection using FFmpeg + OpenCV.

Key design rules:
- Extract audio first (`audio-track.wav`, 16kHz mono).
- Identify transcript anchors (ingredients, action verbs, quantities, transitions).
- Extract 3-4 frame bursts around each anchor (-2s to +6s) using FFmpeg timestamp
  seeking (`-ss` before `-i`), never frame-number/fps assumptions.
- Add sparse uniform baseline (`FRAME_SAMPLE_SECONDS`) and scene-change candidates.
- Resize and deduplicate near-identical frames with `opencv-python-headless`.
- Enforce `MAX_FRAMES_PER_JOB` (default 32) and assign stable `frame_id`s.
"""

from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from app.models.schemas import FrameMetadata, TranscriptResult

logger = logging.getLogger("andaaz_se.media")

ANCHOR_KEYWORDS_RE = re.compile(
    r"\b("
    r"daal|daalo|dal|dalo|bhuno|bhun|paka|pakao|chalao|hila|mix|stir|pour|add|chop|cut|grate|"
    r"thoda|thodi|zyada|kam|chammach|spoon|cup|katori|ghee|tel|oil|doodh|milk|chini|sugar|"
    r"namak|salt|haldi|mirch|masala|pani|water|gajar|carrot|paneer|atta|pyaz|onion|tamatar|"
    r"jab\s*tak|gaadha|thick|colour|color|rang|brown|golden|boil|ubal|simmer|ready|ho\s*gaya"
    r")\b",
    re.IGNORECASE,
)


@dataclass
class CandidateTimestamp:
    timestamp_sec: float
    reason: str


def run_ffmpeg_extract_audio(video_path: Path, audio_out_path: Path) -> Path:
    """Extract 16kHz mono WAV audio from the uploaded video."""
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(audio_out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not audio_out_path.exists():
        raise RuntimeError(f"FFmpeg audio extraction failed: {proc.stderr[-400:]}")
    return audio_out_path


def has_video_stream(media_path: Path) -> bool:
    """Return True if the media file contains at least one video stream."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=codec_type",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return proc.returncode == 0 and "video" in proc.stdout.lower()


def probe_duration_seconds(video_path: Path) -> float:
    """Return video duration in seconds via ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        return max(0.0, float(proc.stdout.strip()))
    except ValueError:
        return 0.0


def find_transcript_anchors(transcript: TranscriptResult, duration_sec: float) -> list[CandidateTimestamp]:
    """Select 3-4 frame burst timestamps (-2s to +6s) around key transcript anchors."""
    candidates: list[CandidateTimestamp] = []
    for seg in transcript.segments:
        if ANCHOR_KEYWORDS_RE.search(seg.text):
            anchor = seg.start_sec
            for offset in (-2.0, 0.5, 3.0, 6.0):
                ts = max(0.0, anchor + offset)
                if duration_sec <= 0 or ts <= duration_sec:
                    candidates.append(
                        CandidateTimestamp(
                            timestamp_sec=round(ts, 2),
                            reason=f"transcript_anchor:{seg.segment_id}",
                        )
                    )
    return candidates


def build_candidate_timestamps(
    transcript: TranscriptResult,
    duration_sec: float,
    baseline_interval_sec: int = 15,
) -> list[CandidateTimestamp]:
    """Combine transcript-anchored bursts with sparse uniform baseline timestamps."""
    candidates = find_transcript_anchors(transcript, duration_sec)

    # Sparse uniform baseline so silent actions are not missed
    if duration_sec > 0:
        t = 1.0
        while t < duration_sec:
            candidates.append(CandidateTimestamp(timestamp_sec=round(t, 2), reason="sparse_baseline"))
            t += max(5, baseline_interval_sec)

    # Sort and merge timestamps within 0.8s of each other
    candidates.sort(key=lambda c: c.timestamp_sec)
    merged: list[CandidateTimestamp] = []
    for c in candidates:
        if not merged or abs(c.timestamp_sec - merged[-1].timestamp_sec) >= 0.8:
            merged.append(c)
    return merged


def _extract_single_frame(video_path: Path, timestamp_sec: float, out_path: Path) -> bool:
    """Use FFmpeg timestamp seeking (-ss before -i) to extract a single frame."""
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{timestamp_sec:.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "3",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0


def _resize_and_dedup(
    raw_frames: list[tuple[Path, CandidateTimestamp]],
    out_dir: Path,
    max_frames: int,
    max_width: int = 768,
    diff_threshold: float = 4.5,
) -> list[tuple[FrameMetadata, Path]]:
    """Resize frames with OpenCV and drop near-identical consecutive frames."""
    selected: list[tuple[FrameMetadata, Path]] = []
    prev_small_gray: np.ndarray | None = None
    frame_counter = 1

    for raw_path, cand in raw_frames:
        img = cv2.imread(str(raw_path))
        if img is None:
            continue

        h, w = img.shape[:2]
        if w > max_width:
            scale = max_width / float(w)
            img = cv2.resize(img, (max_width, int(h * scale)), interpolation=cv2.INTER_AREA)

        small_gray = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (64, 64))
        if prev_small_gray is not None:
            mad = float(np.mean(np.abs(small_gray.astype(np.float32) - prev_small_gray.astype(np.float32))))
            if mad < diff_threshold:
                continue

        prev_small_gray = small_gray
        frame_id = f"frame_{frame_counter:04d}"
        final_path = out_dir / f"{frame_id}.jpg"
        cv2.imwrite(str(final_path), img, [int(cv2.IMWRITE_JPEG_QUALITY), 85])

        selected.append(
            (
                FrameMetadata(
                    frame_id=frame_id,
                    timestamp_sec=cand.timestamp_sec,
                    reason=cand.reason,
                ),
                final_path,
            )
        )
        frame_counter += 1
        if len(selected) >= max_frames:
            break

    return selected


def extract_transcript_anchored_frames(
    video_path: Path,
    transcript: TranscriptResult,
    frames_dir: Path,
    max_frames: int = 32,
    baseline_interval_sec: int = 15,
) -> list[tuple[FrameMetadata, Path]]:
    """Extract, resize, and deduplicate transcript-anchored + baseline frames (or [] for audio-only)."""
    if not has_video_stream(video_path):
        logger.info("No video stream detected in %s (audio-only upload); skipping frame extraction.", video_path.name)
        return []

    frames_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = frames_dir / "_raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    duration_sec = probe_duration_seconds(video_path)
    candidates = build_candidate_timestamps(transcript, duration_sec, baseline_interval_sec)

    # Cap raw extraction to avoid excessive disk/CPU on Render Free
    raw_cap = max(max_frames * 2, 48)
    raw_frames: list[tuple[Path, CandidateTimestamp]] = []
    for idx, cand in enumerate(candidates[:raw_cap]):
        raw_path = raw_dir / f"raw_{idx:04d}.jpg"
        if _extract_single_frame(video_path, cand.timestamp_sec, raw_path):
            raw_frames.append((raw_path, cand))

    selected = _resize_and_dedup(raw_frames, frames_dir, max_frames=max_frames)

    # Clean up raw temporary frames immediately
    for p, _ in raw_frames:
        p.unlink(missing_ok=True)
    raw_dir.rmdir() if raw_dir.exists() and not any(raw_dir.iterdir()) else None

    logger.info("Extracted %d/%d deduplicated frames (max=%d)", len(selected), len(raw_frames), max_frames)
    return selected
