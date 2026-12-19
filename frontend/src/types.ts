export type ValueSource =
  | "explicitly_spoken"
  | "user_entered"
  | "measured"
  | "visually_estimated"
  | "inferred"
  | "unknown";

export type QuantitySource = "weighed" | "cup_spoon" | "estimated" | "unknown";

export type JobStage =
  | "upload_completed"
  | "extracting_media"
  | "transcribing"
  | "analysing_visuals"
  | "aligning_events"
  | "building_recipe"
  | "ready_for_review"
  | "interrupted"
  | "failed";

export type MediaExtension =
  | "mp4"
  | "webm"
  | "mov"
  | "m4v"
  | "mkv"
  | "mp3"
  | "wav"
  | "m4a"
  | "aac"
  | "ogg"
  | "flac";

export interface PreRecordingContext {
  dish_name?: string;
  cook_name?: string;
  servings?: number;
  primary_ingredient?: string;
  primary_quantity?: string;
  quantity_source: QuantitySource;
  note?: string;
}

export interface UploadSessionResponse {
  session_id: string;
  recipe_id: string;
  object_key: string;
  upload_url: string;
  upload_fields: Record<string, string>;
  expires_in: number;
  max_upload_mb: number;
}

export interface JobStatus {
  session_id: string;
  recipe_id: string;
  object_key?: string;
  stage: JobStage;
  stage_label: string;
  message: string;
  updated_at_iso: string;
  updated_at_epoch: number;
  stale: boolean;
  error?: string;
  is_demo_fallback: boolean;
}

export interface ClarificationQuestion {
  question_id: string;
  prompt: string;
  original_phrase?: string;
  ingredient_or_step: string;
  allow_keep_original: boolean;
  suggested_options: string[];
  resolved_value?: string;
  resolution_note?: string;
  kept_original_phrase?: boolean;
}

export interface RecipeIngredient {
  name: string;
  amount: string;
  unit?: string;
  original_phrase?: string;
  source: ValueSource;
  uncertainty_note?: string;
}

export interface RecipeStep {
  step_number: number;
  instruction: string;
  visual_cue?: string;
  dadi_tip?: string;
  timestamp_sec?: number;
  duration_sec?: number;
  evidence_frame_ids: string[];
  evidence_frame_keys: string[];
  uncertainty_note?: string;
}

export interface RecipeDocument {
  recipe_id: string;
  session_id: string;
  version: "ai" | "final";
  is_demo_fallback: boolean;
  dish_name: string;
  cook_name?: string;
  servings?: number;
  primary_ingredient_note?: string;
  recording_object_key?: string;
  created_at_iso: string;
  updated_at_iso: string;
  ingredients: RecipeIngredient[];
  steps: RecipeStep[];
  cooking_state_progression: string[];
  dadi_quotes_and_tips: string[];
  clarifications: ClarificationQuestion[];
  limitations_note: string;
}

export interface CookbookEntry {
  recipe_id: string;
  session_id: string;
  dish_name: string;
  cook_name?: string;
  created_at_iso: string;
  thumbnail_key?: string;
  is_demo_fallback?: boolean;
}

export interface RecordedClip {
  id: string;
  blob: Blob;
  mimeType: string;
  extension: MediaExtension;
  durationSec: number;
  context: PreRecordingContext;
  consentAccepted: boolean;
  createdAtIso: string;
  fileName?: string;
}
