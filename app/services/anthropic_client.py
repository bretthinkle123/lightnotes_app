"""The sole Anthropic-SDK facade — the only module in this codebase that
imports the `anthropic` package. Every caller that needs a Claude response
goes through `generate_recipe()`; nothing else constructs an
`anthropic.Anthropic` client or touches the SDK directly.
"""

import anthropic

from app.config.secrets import get_secret
from app.schemas import RecipeResponse

MODEL_ID = "claude-opus-4-8"
MAX_OUTPUT_TOKENS = 8000
# Explicit outbound timeout (STRIDE Denial of Service mitigation) — bounds
# how long a single /analyze request can hang waiting on Claude.
REQUEST_TIMEOUT_SECONDS = 60.0


def generate_recipe(system_prompt: str, user_prompt: str) -> RecipeResponse:
    """Send one structured-output request to Claude and return the parsed recipe.

    Uses `client.messages.parse()` with `RecipeResponse` as the output format,
    so the four-vibe letter shape is guaranteed by the API — no post-hoc
    validation of Claude's output is needed. Thinking is intentionally
    omitted (Opus 4.8 runs without thinking when omitted, favoring latency
    for this single-call use case).

    Args:
        system_prompt: The fixed "letter from a patient teacher" voice
            instructions (built in app/services/recipe.py).
        user_prompt: The metrics + allowlisted shot context — the only
            per-request content. Never contains image bytes or the filename.

    Returns:
        The parsed RecipeResponse.
    """
    client = anthropic.Anthropic(api_key=get_secret("ANTHROPIC_API_KEY"))
    response = client.messages.parse(
        model=MODEL_ID,
        max_tokens=MAX_OUTPUT_TOKENS,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
        output_format=RecipeResponse,
        output_config={"effort": "medium"},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    return response.parsed_output
