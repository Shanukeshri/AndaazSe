"""Deterministic Python speech + visual action alignment.

Uses an asymmetric time window (-3.0s to +8.0s around spoken segment) because
a cook may speak before, during, or after performing the visible action.
Preserves matched events, unmatched speech, unmatched visual actions, and
uncertainty notes without inventing precision.
"""

from __future__ import annotations

import re

from app.models.schemas import (
    CookingEvent,
    CookingEventsResult,
    TranscriptResult,
    TranscriptSegment,
    VisualObservation,
    VisualObservationsResult,
)

# Synonym / Hinglish token groups for deterministic overlap scoring
TOKEN_GROUPS: list[set[str]] = [
    {"ghee", "butter", "clarified"},
    {"tel", "oil"},
    {"doodh", "milk"},
    {"chini", "sugar", "shakkar"},
    {"gajar", "carrot", "carrots"},
    {"namak", "salt"},
    {"haldi", "turmeric"},
    {"mirch", "chilli", "chili"},
    {"pani", "water"},
    {"daal", "daalo", "dal", "dalo", "add", "pour", "pouring", "adding"},
    {"bhuno", "bhun", "roast", "roasting", "saute", "fry"},
    {"chalao", "hila", "stir", "stirring", "mix", "mixing"},
    {"gaadha", "thick", "thickening", "reduce", "reducing"},
]


def _expand_tokens(text: str) -> set[str]:
    words = set(re.findall(r"[a-zA-Z0-9]+", text.lower()))
    expanded = set(words)
    for grp in TOKEN_GROUPS:
        if words & grp:
            expanded |= grp
    return expanded


def _obs_text(obs: VisualObservation) -> str:
    parts = [
        *obs.visible_ingredients,
        *obs.visible_utensils,
        obs.observable_action or "",
        obs.gesture_quantity_cue or "",
        obs.cooking_stage or "",
        obs.appearance_cue or "",
    ]
    return " ".join(parts)


def align_speech_and_visuals(
    session_id: str,
    transcript: TranscriptResult,
    visuals: VisualObservationsResult,
    window_before_sec: float = 3.0,
    window_after_sec: float = 8.0,
) -> CookingEventsResult:
    """Deterministically align timestamped transcript segments with visual observations."""
    events: list[CookingEvent] = []
    used_frame_ids: set[str] = set()
    event_idx = 1

    sorted_segments: list[TranscriptSegment] = sorted(transcript.segments, key=lambda s: s.start_sec)
    sorted_obs: list[VisualObservation] = sorted(visuals.observations, key=lambda o: o.timestamp_sec)

    for seg in sorted_segments:
        seg_tokens = _expand_tokens(seg.text)
        w_start = max(0.0, seg.start_sec - window_before_sec)
        w_end = seg.end_sec + window_after_sec

        nearby = [o for o in sorted_obs if w_start <= o.timestamp_sec <= w_end]
        scored: list[tuple[int, VisualObservation]] = []
        for obs in nearby:
            overlap = len(seg_tokens & _expand_tokens(_obs_text(obs)))
            if overlap > 0 or obs.observable_action:
                scored.append((overlap, obs))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        matched_obs = [obs for score, obs in scored if score > 0][:3]

        if not matched_obs and nearby:
            # Visuals exist in window, but no clear lexical match -> mark ambiguous
            top_obs = nearby[0]
            used_frame_ids.add(top_obs.frame_id)
            events.append(
                CookingEvent(
                    event_id=f"evt_{event_idx:03d}",
                    start_sec=seg.start_sec,
                    end_sec=max(seg.end_sec, top_obs.timestamp_sec),
                    spoken_instruction=seg.text,
                    visual_action=top_obs.observable_action or top_obs.appearance_cue,
                    gesture_quantity_cue=top_obs.gesture_quantity_cue,
                    ingredients=top_obs.visible_ingredients,
                    utensils=top_obs.visible_utensils,
                    cooking_state_after=top_obs.cooking_stage,
                    supporting_frame_ids=[top_obs.frame_id],
                    supporting_frame_keys=[top_obs.s3_key] if top_obs.s3_key else [],
                    match_status="ambiguous",
                    uncertainty_note="Spoken instruction and nearby frame overlap in time, but action/ingredient match is uncertain.",
                )
            )
            event_idx += 1
            continue

        if matched_obs:
            for obs in matched_obs:
                used_frame_ids.add(obs.frame_id)
            ingredients = sorted({ing for obs in matched_obs for ing in obs.visible_ingredients})
            utensils = sorted({ut for obs in matched_obs for ut in obs.visible_utensils})
            actions = [obs.observable_action for obs in matched_obs if obs.observable_action]
            gestures = [obs.gesture_quantity_cue for obs in matched_obs if obs.gesture_quantity_cue]
            stages = [obs.cooking_stage for obs in matched_obs if obs.cooking_stage]
            events.append(
                CookingEvent(
                    event_id=f"evt_{event_idx:03d}",
                    start_sec=min(seg.start_sec, *(o.timestamp_sec for o in matched_obs)),
                    end_sec=max(seg.end_sec, *(o.timestamp_sec for o in matched_obs)),
                    spoken_instruction=seg.text,
                    visual_action="; ".join(dict.fromkeys(actions)) if actions else None,
                    gesture_quantity_cue="; ".join(dict.fromkeys(gestures)) if gestures else None,
                    ingredients=ingredients,
                    utensils=utensils,
                    cooking_state_after=stages[-1] if stages else None,
                    supporting_frame_ids=[o.frame_id for o in matched_obs],
                    supporting_frame_keys=[o.s3_key for o in matched_obs if o.s3_key],
                    match_status="matched",
                )
            )
            event_idx += 1
        else:
            events.append(
                CookingEvent(
                    event_id=f"evt_{event_idx:03d}",
                    start_sec=seg.start_sec,
                    end_sec=seg.end_sec,
                    spoken_instruction=seg.text,
                    match_status="unmatched_speech",
                    uncertainty_note="Spoken instruction has no visual confirmation in selected frames.",
                )
            )
            event_idx += 1

    # Record unmatched visual observations that may represent silent cooking actions
    for obs in sorted_obs:
        if obs.frame_id in used_frame_ids:
            continue
        if obs.observable_action or obs.appearance_cue:
            events.append(
                CookingEvent(
                    event_id=f"evt_{event_idx:03d}",
                    start_sec=obs.timestamp_sec,
                    end_sec=obs.timestamp_sec,
                    visual_action=obs.observable_action or obs.appearance_cue,
                    gesture_quantity_cue=obs.gesture_quantity_cue,
                    ingredients=obs.visible_ingredients,
                    utensils=obs.visible_utensils,
                    cooking_state_after=obs.cooking_stage,
                    supporting_frame_ids=[obs.frame_id],
                    supporting_frame_keys=[obs.s3_key] if obs.s3_key else [],
                    match_status="unmatched_visual",
                    uncertainty_note="Visible cooking action/change without a matching spoken instruction.",
                )
            )
            event_idx += 1

    events.sort(key=lambda e: e.start_sec if e.start_sec is not None else 0.0)
    return CookingEventsResult(session_id=session_id, events=events)
