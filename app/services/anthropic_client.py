"""The sole Anthropic-SDK facade — the only module in this codebase that
imports the `anthropic` package. Every caller that needs a Claude response
goes through `generate_recipe()`; nothing else constructs an
`anthropic.Anthropic` client or touches the SDK directly.

`generate_recipe()` is also the single chokepoint for the daily call-budget
reservation (plan.md "Spend control", Layer 3) — every paid call in the
tree passes through this one function, so the reservation here covers every
current AND future caller by construction. `tests/test_budget.py`'s AST
tree-scan (AC37) enforces both halves of that claim in CI: this file is the
only importer of the `anthropic` package anywhere under `app/`, and every
SDK construction/call site lives lexically inside this function's body —
there is no sibling function in this module that could skip the
reservation.
"""

import anthropic

from app.config.secrets import get_secret
from app.schemas import RecipeResponse
from app.services import budget

MODEL_ID = "claude-opus-4-8"
MAX_OUTPUT_TOKENS = 8000
# Explicit outbound timeout (STRIDE Denial of Service mitigation) — bounds
# how long a single /analyze request can hang waiting on Claude. The re-run
# path (a later task) passes a tighter 30s bound via the `timeout` param.
DEFAULT_REQUEST_TIMEOUT_SECONDS = 60.0


def generate_recipe(
    system_prompt: str,
    user_prompt: str,
    timeout: float = DEFAULT_REQUEST_TIMEOUT_SECONDS,
) -> RecipeResponse:
    """Reserve budget, then send one structured-output request to Claude
    and return the parsed recipe.

    The API key is resolved first (cheap, local, no network) so a missing
    key fails before any daily-cap budget is spent on a call that could
    never happen. The budget reservation then runs before the SDK client is
    even constructed, so a cap-exceeded or budget-store-error condition
    never reaches the paid call (AC8/AC9/AC10). The reservation counts this
    as an attempt regardless of whether the call below succeeds — it is
    never refunded on failure (AC11).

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
        timeout: Per-call outbound timeout in seconds (default 60s; the
            re-run path passes a tighter 30s bound).

    Returns:
        The parsed RecipeResponse.

    Raises:
        SecretNotConfiguredError: `ANTHROPIC_API_KEY` is unset or blank.
        budget.ClaudeBudgetExceeded: today's UTC daily cap has been reached.
        budget.BudgetUnavailable: the local budget store could not be reached.
    """
    api_key = get_secret("ANTHROPIC_API_KEY")
    budget.reserve_daily_call()

    client = anthropic.Anthropic(api_key=api_key)
    response = client.messages.parse(
        model=MODEL_ID,
        max_tokens=MAX_OUTPUT_TOKENS,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
        output_format=RecipeResponse,
        output_config={"effort": "medium"},
        timeout=timeout,
    )
    return response.parsed_output
