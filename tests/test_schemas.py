"""Unit tests for app/schemas.py.

Covers T4 / AC2, AC3, AC6: focal/light Literal allowlists reject out-of-enum
values, and the AnalysisResult/RecipeResponse shape enforces the plan's
{t}|{c} segment union and the four-vibe structure.
"""

import pytest
from pydantic import ValidationError

from app.schemas import (
    AnalysisResult,
    AnalyzeForm,
    ChipSegment,
    RecipeResponse,
    Section,
    TextSegment,
    VibeContent,
    VibesBlock,
)


# ---------------------------------------------------------------------------
# AnalyzeForm — focal/light allowlists
# ---------------------------------------------------------------------------


def test_analyze_form_defaults_to_auto():
    """Both shot-context fields are optional and default to 'auto'."""
    form = AnalyzeForm()

    assert form.focal == "auto"
    assert form.light == "auto"


@pytest.mark.parametrize("focal", ["16", "24", "35", "50", "85", "135", "200", "auto"])
def test_analyze_form_accepts_allowlisted_focal(focal):
    """Every allowlisted focal value is accepted."""
    assert AnalyzeForm(focal=focal).focal == focal


@pytest.mark.parametrize("light", ["front", "side", "back", "shade", "auto"])
def test_analyze_form_accepts_allowlisted_light(light):
    """Every allowlisted light value is accepted."""
    assert AnalyzeForm(light=light).light == light


def test_analyze_form_rejects_out_of_enum_focal():
    """A focal value outside the allowlist is rejected, not silently coerced."""
    with pytest.raises(ValidationError):
        AnalyzeForm(focal="1000")


def test_analyze_form_rejects_injection_attempt_in_focal():
    """An adversarial value that would reach the Claude prompt if unvalidated
    is rejected at the schema boundary — the anchored-allowlist defense."""
    with pytest.raises(ValidationError):
        AnalyzeForm(focal="'; DROP TABLE users; --")


def test_analyze_form_rejects_out_of_enum_light():
    """A light value outside the allowlist is rejected."""
    with pytest.raises(ValidationError):
        AnalyzeForm(light="overhead")


def test_analyze_form_rejects_unknown_fields():
    """extra='forbid' — an unexpected field is rejected, not silently dropped."""
    with pytest.raises(ValidationError):
        AnalyzeForm(focal="auto", light="auto", extra_field="nope")


# ---------------------------------------------------------------------------
# Segment union — {t}|{c}
# ---------------------------------------------------------------------------


def test_text_segment_shape():
    """A text segment is {"t": "..."}."""
    assert TextSegment(t="Bring up the shadows a touch").t == "Bring up the shadows a touch"


def test_chip_segment_shape():
    """A chip segment is {"c": "..."}."""
    assert ChipSegment(c="+0.3 EV").c == "+0.3 EV"


def test_text_segment_rejects_chip_field():
    """A segment cannot mix 't' and 'c' — each model forbids the other's field."""
    with pytest.raises(ValidationError):
        TextSegment(t="hello", c="not allowed here")


def _sample_segs():
    return [TextSegment(t="Try pulling"), ChipSegment(c="Shadows +15")]


def _sample_section(label="Exposure"):
    return Section(label=label, segs=_sample_segs())


def _sample_vibe_content():
    return VibeContent(
        intro="A lovely soft morning shot.",
        sections=[_sample_section("Exposure"), _sample_section("Color"), _sample_section("Detail")],
    )


def _sample_vibes_block():
    return VibesBlock(
        natural=_sample_vibe_content(),
        contrast=_sample_vibe_content(),
        cinematic=_sample_vibe_content(),
        film=_sample_vibe_content(),
    )


# ---------------------------------------------------------------------------
# Section / VibeContent — exactly three sections
# ---------------------------------------------------------------------------


def test_vibe_content_requires_exactly_three_sections():
    """A vibe with only two sections is rejected (plan mandates exactly three)."""
    with pytest.raises(ValidationError):
        VibeContent(intro="x", sections=[_sample_section(), _sample_section()])


def test_vibe_content_accepts_exactly_three_sections():
    """A vibe with exactly three sections is accepted."""
    vibe = _sample_vibe_content()
    assert len(vibe.sections) == 3


# ---------------------------------------------------------------------------
# VibesBlock — all four vibe keys required
# ---------------------------------------------------------------------------


def test_vibes_block_requires_all_four_keys():
    """Omitting a vibe key (e.g. 'film') is rejected."""
    with pytest.raises(ValidationError):
        VibesBlock(
            natural=_sample_vibe_content(),
            contrast=_sample_vibe_content(),
            cinematic=_sample_vibe_content(),
        )


def test_vibes_block_has_all_four_vibe_keys():
    """A fully-populated VibesBlock exposes all four vibe keys."""
    block = _sample_vibes_block()

    assert block.natural.intro
    assert block.contrast.intro
    assert block.cinematic.intro
    assert block.film.intro


# ---------------------------------------------------------------------------
# RecipeResponse / AnalysisResult — the SAMPLES-shaped output
# ---------------------------------------------------------------------------


def test_recipe_response_has_no_file_or_date_fields():
    """RecipeResponse (Claude's structured-output contract) never includes
    file/date — those are server-controlled, added only in AnalysisResult."""
    assert "file" not in RecipeResponse.model_fields
    assert "date" not in RecipeResponse.model_fields


def test_analysis_result_adds_server_controlled_file_and_date():
    """AnalysisResult carries everything RecipeResponse does, plus the
    server-controlled file/date fields."""
    result = AnalysisResult(
        file="sunset.jpg",
        date="13 Jul 2026",
        headerNote="Portrait, soft light",
        opener="What a lovely, quiet frame.",
        vibes=_sample_vibes_block(),
    )

    assert result.file == "sunset.jpg"
    assert result.date == "13 Jul 2026"
    assert result.vibes.natural.sections[0].segs[0].t == "Try pulling"
