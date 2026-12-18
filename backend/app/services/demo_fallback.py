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
                amount="thoda sa (approx. 2-3 tbsp)",
                original_phrase="Thoda sa ghee daal do",
                source=ValueSource.EXPLICITLY_SPOKEN,
                uncertainty_note="Exact grams not measured in recording; 'thoda sa' preserved.",
            ),
            RecipeIngredient(
                name="Full-cream milk",
                amount="approx. 2 cups",
                original_phrase="Doodh daal ke pakao",
                source=ValueSource.VISUALLY_ESTIMATED,
                uncertainty_note="Amount estimated from pouring clip; confirm before scaling.",
            ),
            RecipeIngredient(
                name="Sugar (chini)",
                amount="andaaze se (to taste)",
                original_phrase="Chini thodi kam rakhna",
                source=ValueSource.UNKNOWN,
                uncertainty_note="Quantity not stated.",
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
        clarifications=[
            ClarificationQuestion(
                question_id="clar_ghee",
                prompt="Dadi said 'Thoda sa ghee daal do'. Would you like to keep 'thoda sa' or add an approximate amount?",
                original_phrase="Thoda sa ghee daal do",
                ingredient_or_step="Ghee",
                allow_keep_original=True,
                suggested_options=["Keep 'thoda sa'", "2 tbsp", "3 tbsp"],
            )
        ],
        limitations_note=(
            "DEMO FALLBACK: This is a pre-saved sample recipe shown because live processing is unavailable. "
            "It is never presented as a live AI result."
        ),
    )
