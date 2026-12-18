"""Mandatory compatibility smoke test for Strands Agents + Google Gemini provider.

Run this before enabling the Strands agent stage in production:
    python scripts/smoke_test_strands_gemini.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from pydantic import BaseModel
from strands import Agent
from strands.models.gemini import GeminiModel

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import get_settings  # noqa: E402


class SmokeTestRecipe(BaseModel):
    dish_name: str
    preserved_phrase: str
    is_uncertain: bool


def main() -> int:
    settings = get_settings()
    keys = [k.strip() for k in settings.gemini_api_keys.split(",") if k.strip()]
    if not keys or keys[0].startswith("replace_with"):
        print("FAIL: Set a real GEMINI_API_KEYS value in .env before running the smoke test.")
        return 1

    model_id = os.environ.get("STRANDS_GEMINI_MODEL", settings.strands_gemini_model)
    print(f"Testing Strands GeminiModel with model_id={model_id!r}...")

    model = GeminiModel(
        client_args={"api_key": keys[0]},
        model_id=model_id,
        params={"temperature": 0.1},
    )
    agent = Agent(
        model=model,
        system_prompt="Return concise structured output without inventing exact weights.",
        callback_handler=None,
    )
    result = agent.structured_output(
        SmokeTestRecipe,
        "Dish: Gajar ka Halwa. Cook said: 'Thoda sa ghee daal do'. Exact grams are unknown.",
    )
    print("PASS:", result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
