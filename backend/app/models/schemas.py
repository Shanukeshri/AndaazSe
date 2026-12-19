"""Pydantic models for Andaaz Se jobs, media evidence, events, and recipes."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class ValueSource(str, Enum):
    EXPLICITLY_SPOKEN = "explicitly_spoken"
    USER_ENTERED = "user_entered"
    MEASURED = "measured"
    VISUALLY_ESTIMATED = "visually_estimated"
    INFERRED = "inferred"
    UNKNOWN = "unknown"


class QuantitySource(str, Enum):
    WEIGHED = "weighed"
    CUP_SPOON = "cup_spoon"
    ESTIMATED = "estimated"
    UNKNOWN = "unknown"


class JobStage(str, Enum):
    UPLOAD_COMPLETED = "upload_completed"
    EXTRACTING_MEDIA = "extracting_media"
    TRANSCRIBING = "transcribing"
    ANALYSING_VISUALS = "analysing_visuals"
    ALIGNING_EVENTS = "aligning_events"
    BUILDING_RECIPE = "building_recipe"
    READY_FOR_REVIEW = "ready_for_review"
    INTERRUPTED = "interrupted"
    FAILED = "failed"


class AuthRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=6, max_length=128)


class AuthResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    username: str
    expires_in: int


class ConsentRecord(BaseModel):
    session_id: str
    accepted: bool
    consent_version: str = "2026-12-v1"
    provider_name: str = "Google Gemini API"
    accepted_at: str


class PreRecordingContext(BaseModel):
    dish_name: str | None = Field(default=None, max_length=120)
    cook_name: str | None = Field(default=None, max_length=80)
    servings: int | None = Field(default=None, ge=1, le=50)
    primary_ingredient: str | None = Field(default=None, max_length=80)
    primary_quantity: str | None = Field(default=None, max_length=60)
    quantity_source: QuantitySource = QuantitySource.UNKNOWN
    note: str | None = Field(default=None, max_length=300)


class UploadSessionRequest(BaseModel):
    extension: Literal["mp4", "webm", "mov", "m4v", "mkv", "mp3", "wav", "m4a", "aac", "ogg", "flac"]
    content_type: str = Field(min_length=5, max_length=64)
    context: PreRecordingContext = Field(default_factory=PreRecordingContext)
    consent_accepted: bool = True
    consent_version: str = "2026-12-v1"


class UploadSessionResponse(BaseModel):
    session_id: str
    recipe_id: str
    object_key: str
    upload_url: str
    upload_fields: dict[str, str]
    expires_in: int
    max_upload_mb: int


class InternalProcessRequest(BaseModel):
    session_id: str
    object_key: str
    content_type: str
    size_bytes: int = Field(gt=0)
    get_url: str
    redispatch: bool = False


class HeartbeatRecord(BaseModel):
    session_id: str
    stage: JobStage
    updated_at_epoch: int
    updated_at_iso: str
    message: str


class JobStatus(BaseModel):
    session_id: str
    recipe_id: str
    object_key: str | None = None
    stage: JobStage
    stage_label: str
    message: str
    updated_at_iso: str
    updated_at_epoch: int
    stale: bool = False
    error: str | None = None
    is_demo_fallback: bool = False


class TranscriptWord(BaseModel):
    word: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)


class TranscriptSegment(BaseModel):
    segment_id: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    text: str
    speaker: str | None = None
    words: list[TranscriptWord] = Field(default_factory=list)


class TranscriptResult(BaseModel):
    session_id: str
    model_id: str
    script_policy: str
    language_summary: str = "Hinglish / mixed"
    segments: list[TranscriptSegment] = Field(default_factory=list)


class FrameMetadata(BaseModel):
    frame_id: str
    timestamp_sec: float = Field(ge=0.0)
    reason: str
    s3_key: str | None = None


class VisualObservation(BaseModel):
    frame_id: str
    timestamp_sec: float = Field(ge=0.0)
    s3_key: str | None = None
    visible_ingredients: list[str] = Field(default_factory=list)
    visible_utensils: list[str] = Field(default_factory=list)
    observable_action: str | None = None
    gesture_quantity_cue: str | None = None
    cooking_stage: str | None = None
    appearance_cue: str | None = None
    confidence_note: str | None = None


class VisualObservationsResult(BaseModel):
    session_id: str
    model_id: str
    observations: list[VisualObservation] = Field(default_factory=list)


class CookingEvent(BaseModel):
    event_id: str
    start_sec: float | None = Field(default=None, ge=0.0)
    end_sec: float | None = Field(default=None, ge=0.0)
    spoken_instruction: str | None = None
    visual_action: str | None = None
    gesture_quantity_cue: str | None = None
    ingredients: list[str] = Field(default_factory=list)
    utensils: list[str] = Field(default_factory=list)
    cooking_state_before: str | None = None
    cooking_state_after: str | None = None
    duration_sec: float | None = Field(default=None, ge=0.0)
    supporting_frame_ids: list[str] = Field(default_factory=list)
    supporting_frame_keys: list[str] = Field(default_factory=list)
    match_status: Literal["matched", "unmatched_speech", "unmatched_visual", "ambiguous", "contradiction"]
    uncertainty_note: str | None = None


class CookingEventsResult(BaseModel):
    session_id: str
    events: list[CookingEvent] = Field(default_factory=list)


class ClarificationQuestion(BaseModel):
    question_id: str
    prompt: str
    original_phrase: str | None = None
    ingredient_or_step: str
    allow_keep_original: bool = True
    suggested_options: list[str] = Field(default_factory=list)
    resolved_value: str | None = None
    resolution_note: str | None = None
    kept_original_phrase: bool = False


class RecipeIngredient(BaseModel):
    name: str
    amount: str
    unit: str | None = None
    original_phrase: str | None = None
    source: ValueSource = ValueSource.UNKNOWN
    uncertainty_note: str | None = None


class RecipeStep(BaseModel):
    step_number: int = Field(ge=1)
    instruction: str
    visual_cue: str | None = None
    dadi_tip: str | None = None
    timestamp_sec: float | None = Field(default=None, ge=0.0)
    duration_sec: float | None = Field(default=None, ge=0.0)
    evidence_frame_ids: list[str] = Field(default_factory=list)
    evidence_frame_keys: list[str] = Field(default_factory=list)
    uncertainty_note: str | None = None


class RecipeDocument(BaseModel):
    recipe_id: str
    session_id: str
    version: Literal["ai", "final"] = "ai"
    is_demo_fallback: bool = False
    dish_name: str
    cook_name: str | None = None
    servings: int | None = None
    primary_ingredient_note: str | None = None
    recording_object_key: str | None = None
    created_at_iso: str
    updated_at_iso: str
    ingredients: list[RecipeIngredient] = Field(default_factory=list)
    steps: list[RecipeStep] = Field(default_factory=list)
    cooking_state_progression: list[str] = Field(default_factory=list)
    dadi_quotes_and_tips: list[str] = Field(default_factory=list)
    clarifications: list[ClarificationQuestion] = Field(default_factory=list)
    limitations_note: str = (
        "Quantities, heat levels, and durations not explicitly spoken, entered, or visually confirmed remain marked uncertain."
    )
