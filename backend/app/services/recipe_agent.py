"""Single bounded Strands Agent (Google Gemini provider) for recipe reasoning.

Uses Strands Agents SDK with the Google Gemini provider (NEVER Bedrock).
Bounded to structured output with one Pydantic repair attempt on validation failure.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

from pydantic import BaseModel, Field, ValidationError
from strands import Agent
from strands.models.gemini import GeminiModel

from app.config import Settings
from app.models.schemas import (
    ClarificationQuestion,
    CookingEventsResult,
    PreRecordingContext,
    RecipeDocument,
    RecipeIngredient,
    RecipeStep,
    TranscriptResult,
    VisualObservationsResult,
)
from app.services.gemini_keys import GeminiKeyManager, KeySlot

logger = logging.getLogger("andaaz_se.recipe_agent")


class _AgentRecipeOutput(BaseModel):
    dish_name: str
    cook_name: str | None = None
    estimated_servings: int | None = None
    servings_inference_note: str | None = None
    ingredients: list[RecipeIngredient] = Field(default_factory=list)
    steps: list[RecipeStep] = Field(default_factory=list)
    cooking_state_progression: list[str] = Field(default_factory=list)
    dadi_quotes_and_tips: list[str] = Field(default_factory=list)
    clarifications: list[ClarificationQuestion] = Field(default_factory=list)


def _build_agent(api_key: str, model_id: str) -> Agent:
    model = GeminiModel(
        client_args={"api_key": api_key},
        model_id=model_id,
        params={"temperature": 0.2},
    )
    return Agent(
        model=model,
        system_prompt=(
            "You are Andaaz Se's bounded cooking-recipe synthesis agent. "
            "Your job is to turn a family cooking transcript, visual observations, and aligned "
            "cooking events into a beginner-friendly, honest recipe.\n"
            "STRICT GENERAL RULES:\n"
            "1. Never invent exact grams, temperatures, heat levels, or durations not supported by evidence.\n"
            "2. Preserve original Hinglish/family phrases like 'thoda sa' or 'jab tak' in `original_phrase`.\n"
            "3. USE VISUAL STOPPING CUES: Inspect `visual_observations` (`appearance_cue`, `cooking_stage`) "
            "and surface observable stopping cues directly in each step's `visual_cue` (e.g., color turning "
            "lightly golden, ghee foaming, mixture thickening) rather than guessing durations.\n"
            "4. INFER LIKELY UNITS FROM GESTURES & CONTAINER SCALE: When a vague phrase like 'thoda sa', "
            "'bas itna sa', 'ek chammach', or 'spoon' is spoken, use `gesture_quantity_cue` and visible "
            "containers (e.g., pinch, cupped palm, small prep bowl, heaped vs. level tsp/tbsp, brief pour) "
            "to state the likely measure (e.g., 'likely 1 tsp' or 'likely 2-3 tbsp'), set `source` to "
            "'inferred', and explain the visual/gesture basis as 'likely ...' in `uncertainty_note`.\n"
            "5. INTRO HOOK / PREVIEW PLATING: If early frames (around 0-3s) show the finished plated dish "
            "before cooking begins, place plating at the final step and note in `uncertainty_note` that it "
            "was observed in the intro preview/plating shot.\n"
            "6. INFER SERVINGS IF MISSING: If `context.servings` is null, infer `estimated_servings` from "
            "the visible/spoken base ingredient quantities and explain the basis in `servings_inference_note`.\n"
            "7. DO NOT OMIT AMBIGUOUS INGREDIENTS: Generate a `ClarificationQuestion` for EVERY ingredient "
            "whose quantity, spoon size, or count is uncertain or unmeasured.\n"
            "8. Cite `evidence_frame_ids` and `timestamp_sec` from the provided aligned events/observations.\n"
            "9. INFER DISH NAME & COOK NAME: If `context.dish_name` is missing/empty, use the dish name "
            "explicitly spoken in the audio or visible in the video; if not stated, infer the most accurate "
            "popular dish name (e.g., 'Ven Pongal', 'Gajar Ka Halwa', 'Masala Chai') from the ingredients "
            "and technique. Never use generic placeholders like 'Family Recipe'. If the cook or kitchen name "
            "is mentioned in the audio/video, set `cook_name`.\n"
            "10. AUDIO-ONLY INPUTS: If `visual_observations` is empty (audio-only recording), synthesize the "
            "full recipe from spoken cues without inventing visual frame observations or `evidence_frame_ids`."
        ),
        callback_handler=None,
    )


def format_recipe_text(recipe: RecipeDocument) -> str:
    """Format a RecipeDocument into a clean, beginner-friendly plain-text recipe."""
    lines: list[str] = [
        f"=== {recipe.dish_name} ===",
        f"Cook: {recipe.cook_name or 'Family Cook'} | Servings: {recipe.servings or 'Unspecified'}",
    ]
    if recipe.primary_ingredient_note:
        lines.append(f"Context: {recipe.primary_ingredient_note}")
    lines.append("")

    if recipe.cooking_state_progression:
        lines.append("Cooking Progression:")
        lines.append(" -> ".join(recipe.cooking_state_progression))
        lines.append("")

    lines.append("Ingredients:")
    for ing in recipe.ingredients:
        qty = f"{ing.amount} {ing.unit}".strip() if ing.unit else ing.amount
        orig = f' (spoken: "{ing.original_phrase}")' if ing.original_phrase else ""
        note = f" [{ing.source.value}: {ing.uncertainty_note}]" if ing.uncertainty_note else f" [{ing.source.value}]"
        lines.append(f"- {ing.name}: {qty}{orig}{note}")
    lines.append("")

    lines.append("Steps:")
    for step in recipe.steps:
        ts = f" [t={step.timestamp_sec:.1f}s]" if step.timestamp_sec is not None else ""
        lines.append(f"{step.step_number}. {step.instruction}{ts}")
        if step.visual_cue:
            lines.append(f"   Perfect Moment (When to Stop): {step.visual_cue}")
        if step.dadi_tip:
            lines.append(f"   Tip: \"{step.dadi_tip}\"")
        if step.uncertainty_note:
            lines.append(f"   Note: {step.uncertainty_note}")
    lines.append("")

    if recipe.dadi_quotes_and_tips:
        lines.append("Cook's Original Tips & Phrases:")
        for tip in recipe.dadi_quotes_and_tips:
            lines.append(f'- "{tip}"')
        lines.append("")

    if recipe.clarifications:
        lines.append("Open Clarifications (to confirm with cook):")
        for c in recipe.clarifications:
            lines.append(f"- {c.ingredient_or_step}: {c.prompt}")
        lines.append("")

    lines.append(f"Limitations: {recipe.limitations_note}")
    return "\n".join(lines)


async def synthesize_recipe_with_strands(
    session_id: str,
    recipe_id: str,
    recording_object_key: str,
    context: PreRecordingContext,
    transcript: TranscriptResult,
    events: CookingEventsResult,
    settings: Settings,
    key_manager: GeminiKeyManager,
    slot: KeySlot,
    visuals: VisualObservationsResult | None = None,
) -> tuple[RecipeDocument, str | None, KeySlot]:
    """Run the single bounded Strands Agent with one repair attempt on validation failure."""
    evidence_payload = {
        "context": context.model_dump(),
        "transcript_segments": [s.model_dump(exclude={"words"}) for s in transcript.segments],
        "visual_observations": [o.model_dump() for o in visuals.observations] if visuals else [],
        "cooking_events": [e.model_dump() for e in events.events],
    }
    prompt = (
        "Synthesize the structured recipe from this cooking session evidence.\n"
        "Return valid structured output matching the schema.\n"
        f"EVIDENCE:\n{json.dumps(evidence_payload, ensure_ascii=False)}"
    )

    frame_key_map: dict[str, str] = {}
    for evt in events.events:
        for fid, fkey in zip(evt.supporting_frame_ids, evt.supporting_frame_keys):
            frame_key_map[fid] = fkey

    raw_debug_text: str | None = None

    async def _call(api_key: str) -> _AgentRecipeOutput:
        nonlocal raw_debug_text

        def _run_once(call_prompt: str) -> _AgentRecipeOutput:
            agent = _build_agent(api_key, settings.strands_gemini_model)
            return agent.structured_output(_AgentRecipeOutput, call_prompt)

        try:
            return await asyncio.to_thread(_run_once, prompt)
        except (ValidationError, Exception) as first_exc:
            raw_debug_text = str(first_exc)[:2000]
            logger.warning("Strands structured output failed, attempting 1 bounded repair: %s", first_exc)
            repair_prompt = (
                f"{prompt}\n\n"
                f"Previous attempt failed validation with: {str(first_exc)[:400]}. "
                "Fix the structure and return valid JSON matching the schema."
            )
            return await asyncio.to_thread(_run_once, repair_prompt)

    agent_out, updated_slot = await key_manager.execute_with_pinned_slot(slot, _call)
    now_iso = datetime.now(timezone.utc).isoformat()

    # Resolve frame S3 keys for every step
    for step in agent_out.steps:
        step.evidence_frame_keys = [
            frame_key_map[fid] for fid in step.evidence_frame_ids if fid in frame_key_map
        ]

    primary_note = None
    if context.primary_ingredient:
        qty = context.primary_quantity or "unspecified quantity"
        primary_note = f"{context.primary_ingredient}: {qty} ({context.quantity_source.value})"

    is_audio_only = not visuals or not visuals.observations
    limitations_note = (
        "Generated from audio-only recording (no video frames); visual cues and quantities are inferred from speech."
        if is_audio_only
        else (
            "Quantities marked 'inferred' or 'visually_estimated' are approximate and based on spoken cues, "
            "gestures, and visible containers."
        )
    )

    recipe = RecipeDocument(
        recipe_id=recipe_id,
        session_id=session_id,
        version="ai",
        is_demo_fallback=False,
        dish_name=agent_out.dish_name or context.dish_name or "Home-Style Recipe",
        cook_name=context.cook_name or agent_out.cook_name,
        servings=context.servings if context.servings is not None else agent_out.estimated_servings,
        primary_ingredient_note=primary_note or agent_out.servings_inference_note,
        recording_object_key=recording_object_key,
        created_at_iso=now_iso,
        updated_at_iso=now_iso,
        ingredients=agent_out.ingredients,
        steps=agent_out.steps,
        cooking_state_progression=agent_out.cooking_state_progression,
        dadi_quotes_and_tips=agent_out.dadi_quotes_and_tips,
        clarifications=agent_out.clarifications,
        limitations_note=limitations_note,
    )
    return recipe, raw_debug_text, updated_slot
