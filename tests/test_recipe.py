"""Unit tests for app/services/recipe.py (the Anthropic facade mocked).

Covers T4 / AC2, AC3, AC6: the prompt is built from metrics + allowlisted
shot context only; the Anthropic facade is invoked exactly once; the result
has all four vibe keys; and — the privacy invariant — the prompt contains
the metric numbers but never the image bytes or the filename.
"""

from unittest.mock import MagicMock

import numpy as np
import pytest

from app.services import recipe
from app.services.metrics import compute_metrics


@pytest.fixture
def sample_metrics():
    """Real, computed metrics from a small synthetic image — exercises the
    actual metrics->prompt path rather than a hand-built ImageMetrics."""
    rgb = np.full((48, 64, 3), (150, 130, 110), dtype=np.uint8)
    return compute_metrics(rgb)


def test_generate_analysis_calls_anthropic_facade_exactly_once(
    monkeypatch, sample_metrics, sample_recipe_response
):
    """Metrics are computed once upstream (by the caller) and the Claude
    facade is invoked exactly once per analysis — no per-vibe re-calls."""
    fake_generate_recipe = MagicMock(return_value=sample_recipe_response)
    monkeypatch.setattr(recipe.anthropic_client, "generate_recipe", fake_generate_recipe)

    recipe.generate_analysis(sample_metrics, focal="auto", light="auto", filename="photo.jpg")

    assert fake_generate_recipe.call_count == 1


def test_generate_analysis_returns_all_four_vibe_keys(
    monkeypatch, sample_metrics, sample_recipe_response
):
    """The assembled AnalysisResult carries all four vibes from the one
    Claude response, each with an intro and three sections."""
    monkeypatch.setattr(
        recipe.anthropic_client, "generate_recipe", MagicMock(return_value=sample_recipe_response)
    )

    result = recipe.generate_analysis(
        sample_metrics, focal="auto", light="auto", filename="photo.jpg"
    )

    for vibe_key in ("natural", "contrast", "cinematic", "film"):
        vibe = getattr(result.vibes, vibe_key)
        assert vibe.intro
        assert len(vibe.sections) == 3


def test_generate_analysis_sets_file_and_date_from_server_not_claude(
    monkeypatch, sample_metrics, sample_recipe_response
):
    """file/date on the result come from the caller-supplied filename and the
    server clock — never from the (file/date-less) RecipeResponse."""
    monkeypatch.setattr(
        recipe.anthropic_client, "generate_recipe", MagicMock(return_value=sample_recipe_response)
    )

    result = recipe.generate_analysis(
        sample_metrics, focal="auto", light="auto", filename="sunset_beach.jpg"
    )

    assert result.file == "sunset_beach.jpg"
    assert result.date  # non-empty; exact format covered by _today_display


def test_prompt_contains_metric_numbers(monkeypatch, sample_metrics, sample_recipe_response):
    """The user prompt reflects the actual computed metric values."""
    captured_prompts = {}

    def _capture(system_prompt, user_prompt, timeout=None):
        captured_prompts["system"] = system_prompt
        captured_prompts["user"] = user_prompt
        return sample_recipe_response

    monkeypatch.setattr(recipe.anthropic_client, "generate_recipe", _capture)

    recipe.generate_analysis(sample_metrics, focal="85", light="side", filename="photo.jpg")

    user_prompt = captured_prompts["user"]
    assert f"mean_luma={sample_metrics.mean_luma:.3f}" in user_prompt
    assert f"lap_var={sample_metrics.lap_var:.1f}" in user_prompt
    assert "focal length hint 85mm" in user_prompt
    assert "lighting direction hint side" in user_prompt


def test_prompt_never_contains_the_filename(monkeypatch, sample_metrics, sample_recipe_response):
    """Privacy invariant: the filename is threaded through only to populate
    AnalysisResult.file after the call — it must never appear in either
    prompt sent to Claude."""
    captured_prompts = {}

    def _capture(system_prompt, user_prompt, timeout=None):
        captured_prompts["system"] = system_prompt
        captured_prompts["user"] = user_prompt
        return sample_recipe_response

    monkeypatch.setattr(recipe.anthropic_client, "generate_recipe", _capture)

    distinctive_filename = "DSC_0042_unmistakable_marker.NEF"
    recipe.generate_analysis(
        sample_metrics, focal="auto", light="auto", filename=distinctive_filename
    )

    assert distinctive_filename not in captured_prompts["system"]
    assert distinctive_filename not in captured_prompts["user"]


def test_prompt_never_contains_raw_pixel_data(monkeypatch, sample_metrics, sample_recipe_response):
    """Privacy invariant: only derived numbers reach the prompt — there is no
    code path in generate_analysis that could place an image array or its
    bytes into prompt text, since it only ever receives the already-computed
    ImageMetrics dataclass (plain floats), never the RGB array itself."""
    fake_generate_recipe = MagicMock(return_value=sample_recipe_response)
    monkeypatch.setattr(recipe.anthropic_client, "generate_recipe", fake_generate_recipe)

    recipe.generate_analysis(sample_metrics, focal="auto", light="auto", filename="photo.jpg")

    system_prompt, user_prompt = fake_generate_recipe.call_args[0]
    for prompt_text in (system_prompt, user_prompt):
        assert "ndarray" not in prompt_text
        assert "array(" not in prompt_text
