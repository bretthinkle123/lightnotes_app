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


def test_prompt_carries_the_genre_phrase_for_a_non_auto_photo_type(
    monkeypatch, sample_metrics, sample_recipe_response
):
    """A non-"auto" `photo_type` appears as a genre phrase in the user
    prompt (AC3) — the value that reached `generate_analysis` from the
    validated `AnalyzeForm.photo_type` field."""
    captured_prompts = {}

    def _capture(system_prompt, user_prompt, timeout=None):
        captured_prompts["user"] = user_prompt
        return sample_recipe_response

    monkeypatch.setattr(recipe.anthropic_client, "generate_recipe", _capture)

    recipe.generate_analysis(
        sample_metrics, focal="auto", light="auto", filename="photo.jpg", photo_type="portrait"
    )

    assert "photo type: portrait" in captured_prompts["user"]


@pytest.mark.parametrize("photo_type", ["scenic", "landscape"])
def test_prompt_carries_the_genre_phrase_for_every_non_auto_photo_type(
    monkeypatch, sample_metrics, sample_recipe_response, photo_type
):
    """Every non-"auto" allowlisted value (not just "portrait") reaches the
    prompt as its own genre phrase."""
    captured_prompts = {}

    def _capture(system_prompt, user_prompt, timeout=None):
        captured_prompts["user"] = user_prompt
        return sample_recipe_response

    monkeypatch.setattr(recipe.anthropic_client, "generate_recipe", _capture)

    recipe.generate_analysis(
        sample_metrics, focal="auto", light="auto", filename="photo.jpg", photo_type=photo_type
    )

    assert f"photo type: {photo_type}" in captured_prompts["user"]


def test_prompt_omits_the_genre_phrase_for_auto_photo_type(
    monkeypatch, sample_metrics, sample_recipe_response
):
    """`photo_type="auto"` (the default — no hint given) omits the genre
    phrase entirely, exactly like the existing focal/light "auto" omission."""
    captured_prompts = {}

    def _capture(system_prompt, user_prompt, timeout=None):
        captured_prompts["user"] = user_prompt
        return sample_recipe_response

    monkeypatch.setattr(recipe.anthropic_client, "generate_recipe", _capture)

    recipe.generate_analysis(
        sample_metrics, focal="auto", light="auto", filename="photo.jpg", photo_type="auto"
    )

    assert "photo type:" not in captured_prompts["user"]


def test_describe_shot_context_all_auto_says_no_context_provided():
    """When focal/light/photo_type are all "auto", the phrase is the
    explicit "no shot context provided" fallback — not an empty string, and
    not a phrase built from any of the three fields."""
    assert recipe._describe_shot_context("auto", "auto", "auto") == "no shot context provided"


def test_describe_shot_context_each_field_is_independently_gated_on_auto():
    """Each of photo_type/focal/light contributes its own hint phrase
    ONLY when that specific field is non-"auto" — setting one field must
    not leak the others' hint phrases in, and must not suppress its own
    hint when the OTHER two are still "auto". Pins the exact per-field
    boundary the mutmut run flagged as under-tested (feature-3 testing
    session)."""
    only_photo_type = recipe._describe_shot_context("auto", "auto", "portrait")
    assert "photo type: portrait" in only_photo_type
    assert "focal length hint" not in only_photo_type
    assert "lighting direction hint" not in only_photo_type

    only_focal = recipe._describe_shot_context("50", "auto", "auto")
    assert "focal length hint 50mm" in only_focal
    assert "photo type:" not in only_focal
    assert "lighting direction hint" not in only_focal

    only_light = recipe._describe_shot_context("auto", "side", "auto")
    assert "lighting direction hint side" in only_light
    assert "photo type:" not in only_light
    assert "focal length hint" not in only_light

    all_three = recipe._describe_shot_context("85", "back", "landscape")
    assert "photo type: landscape" in all_three
    assert "focal length hint 85mm" in all_three
    assert "lighting direction hint back" in all_three
    # Joined with the exact "; " separator, in focal/light/photo_type-then-
    # join order as the function builds `hints` — pins the join literal.
    assert all_three == "photo type: landscape; focal length hint 85mm; lighting direction hint back"


def test_generate_analysis_defaults_photo_type_to_auto_when_omitted(
    monkeypatch, sample_metrics, sample_recipe_response
):
    """Callers that don't pass `photo_type` at all (e.g. the re-run path,
    which has no stored value to recover) get the same "no hint" behavior as
    an explicit "auto" — and the existing positional call shape
    (`generate_analysis(metrics, focal, light, filename, timeout=...)`) still
    works unmodified."""
    captured_prompts = {}

    def _capture(system_prompt, user_prompt, timeout=None):
        captured_prompts["user"] = user_prompt
        return sample_recipe_response

    monkeypatch.setattr(recipe.anthropic_client, "generate_recipe", _capture)

    recipe.generate_analysis(
        sample_metrics, "auto", "auto", "photo.jpg", timeout=30.0
    )

    assert "photo type:" not in captured_prompts["user"]


def test_system_prompt_contains_the_four_editing_style_markers():
    """The built-in editing-style context (AC4) is present in the fixed
    system prompt, naming each of the four vibes and what it optimizes
    toward — independent of any particular request."""
    assert "natural" in recipe.SYSTEM_PROMPT
    assert "high-contrast" in recipe.SYSTEM_PROMPT
    assert "cinematic" in recipe.SYSTEM_PROMPT
    assert "film" in recipe.SYSTEM_PROMPT
    # A couple of the concrete style markers named in plan.md, proving this
    # is genuine editing intent and not just the four bare vibe names.
    assert "teal" in recipe.SYSTEM_PROMPT
    assert "grain" in recipe.SYSTEM_PROMPT


def test_editing_style_context_is_a_module_constant_folded_into_system_prompt():
    """`EDITING_STYLE_CONTEXT` is its own named constant (so it's directly
    testable and documented as app-owned knowledge) and is actually part of
    the fixed `SYSTEM_PROMPT` sent to Claude, not a dead, unused string."""
    assert recipe.EDITING_STYLE_CONTEXT
    assert recipe.EDITING_STYLE_CONTEXT in recipe.SYSTEM_PROMPT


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


def test_prompt_never_contains_the_filename_even_with_a_photo_type_hint(
    monkeypatch, sample_metrics, sample_recipe_response
):
    """The privacy invariant holds even when the new `photo_type` genre hint
    is present — the editing-style enrichment adds only static app text, it
    does not open a path for the filename to reach either prompt."""
    captured_prompts = {}

    def _capture(system_prompt, user_prompt, timeout=None):
        captured_prompts["system"] = system_prompt
        captured_prompts["user"] = user_prompt
        return sample_recipe_response

    monkeypatch.setattr(recipe.anthropic_client, "generate_recipe", _capture)

    distinctive_filename = "DSC_0042_unmistakable_marker.NEF"
    recipe.generate_analysis(
        sample_metrics,
        focal="auto",
        light="auto",
        filename=distinctive_filename,
        photo_type="landscape",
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


def test_prompt_no_longer_contains_sharpness_index(
    monkeypatch, sample_metrics, sample_recipe_response
):
    """AC23 (Decision B): a POSITIVE assertion, not merely an absent one —
    `sharpness_index` is retired (ImageMetrics dropped the field, the prompt
    builder dropped the line), so the token must appear in NEITHER prompt
    sent to Claude. A test that simply stopped mentioning the field would
    prove nothing; this pins the retirement against silent reintroduction."""
    captured_prompts = {}

    def _capture(system_prompt, user_prompt, timeout=None):
        captured_prompts["system"] = system_prompt
        captured_prompts["user"] = user_prompt
        return sample_recipe_response

    monkeypatch.setattr(recipe.anthropic_client, "generate_recipe", _capture)

    recipe.generate_analysis(sample_metrics, focal="auto", light="auto", filename="photo.jpg")

    assert "sharpness_index" not in captured_prompts["system"]
    assert "sharpness_index" not in captured_prompts["user"]
    # The sharpness FAMILY is still present — only the retired sub-field is
    # gone — so this isn't accidentally proving the whole line vanished.
    assert f"lap_var={sample_metrics.lap_var:.1f}" in captured_prompts["user"]
