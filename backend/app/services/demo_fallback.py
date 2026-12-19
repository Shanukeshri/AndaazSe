"""Clearly labelled saved demo fallback recipe.

Used ONLY when live AI processing is unavailable, and never represented as a
live AI result (`is_demo_fallback=True`).
"""

from __future__ import annotations

from datetime import datetime, timezone

from app.models.schemas import (
    ClarificationQuestion,
    RecipeDocument,
    RecipeIngredient,
    RecipeStep,
    ValueSource,
)


def get_demo_fallback_recipe() -> RecipeDocument:
    now_iso = datetime.now(timezone.utc).isoformat()
    return RecipeDocument(
        recipe_id="00000000-0000-4000-8000-00000000d3a0",
        session_id="00000000-0000-4000-8000-00000000d3a1",
        version="final",
        is_demo_fallback=True,
        dish_name="Dadi's Gajar ka Halwa (Saved Demo Fallback)",
        cook_name="Dadi",
        servings=4,
        primary_ingredient_note="Grated red carrots: 500 g (weighed)",
        recording_object_key=None,
        created_at_iso=now_iso,
        updated_at_iso=now_iso,
        ingredients=[
            RecipeIngredient(
                name="Grated red carrots (gajar)",
                amount="500",
                unit="g",
                source=ValueSource.USER_ENTERED,
            ),
            RecipeIngredient(
                name="Ghee",
                amount="approx. 2.5",
                unit="tbsp",
                original_phrase="Thoda sa ghee daal do",
                source=ValueSource.EXPLICITLY_SPOKEN,
                uncertainty_note="Estimated from spoken cue and standard gajar ka halwa proportions.",
            ),
            RecipeIngredient(
                name="Full-cream milk",
                amount="approx. 2",
                unit="cups",
                original_phrase="Doodh daal ke pakao",
                source=ValueSource.VISUALLY_ESTIMATED,
                uncertainty_note="Estimated from pouring clip and 500 g carrot ratio.",
            ),
            RecipeIngredient(
                name="Sugar (chini)",
                amount="approx. 0.5",
                unit="cup",
                original_phrase="Chini thodi kam rakhna",
                source=ValueSource.INFERRED,
                uncertainty_note="Inferred from typical gajar ka halwa proportions (slightly reduced per cook's note).",
            ),
        ],
        steps=[
            RecipeStep(
                step_number=1,
                instruction="Heat ghee in a heavy kadhai and add the grated carrots.",
                visual_cue="Ghee melts cleanly and coats the bright red grated carrots.",
                dadi_tip="Thoda sa ghee daal do, kadhai mein chipkega nahi.",
                timestamp_sec=35.0,
                uncertainty_note="Stove heat level not visible; appears medium.",
            ),
            RecipeStep(
                step_number=2,
                instruction="Roast and stir the carrots until they soften and release their aroma.",
                visual_cue="Carrots shrink slightly and turn deeper glossy orange-red.",
                dadi_tip="Achhe se bhuno jab tak kachcha-pan na jaaye.",
                timestamp_sec=82.0,
                duration_sec=240.0,
            ),
            RecipeStep(
                step_number=3,
                instruction="Pour in the milk and simmer while stirring periodically until the mixture thickens.",
                visual_cue="Milk reduces and clings to the carrots with glossy sheen.",
                dadi_tip="Jab tak doodh gaadha na ho jaaye, beech-beech mein chalate raho.",
                timestamp_sec=145.0,
            ),
        ],
        cooking_state_progression=[
            "Raw grated carrots",
            "Carrots roasting in ghee",
            "Milk added & simmering",
            "Milk reducing / absorbing",
            "Thick glossy halwa consistency",
        ],
        dadi_quotes_and_tips=[
            "Thoda sa ghee daal do, kadhai mein chipkega nahi.",
            "Achhe se bhuno jab tak kachcha-pan na jaaye.",
            "Chini thodi kam rakhna, gajar khud meethi hoti hai.",
        ],
        clarifications=[],
        limitations_note=(
            "DEMO FALLBACK: This is a pre-saved sample recipe shown because live processing is unavailable. "
            "It is never presented as a live AI result."
        ),
    )
