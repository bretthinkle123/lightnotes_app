"""Unit tests for the four ported metrics (app/services/metrics.py).

Covers T3 / AC1 + AC10: discriminating inputs per the plan — a uniform-gray
fixture with a known exposure/contrast answer, a sharp-edge-vs-blurred-copy
pair proving the sharpness ordering, a color-cast fixture proving the
white-balance sign, and a bounds check on every metric.

Per the Q1 deviation note (app/services/metrics.py module docstring): these
assertions are deliberately *behavioral* (relative ordering, sign, bounds)
rather than pinned to exact reference-implementation values, because the
photography-editor-guide reference source could not be retrieved in this
environment.
"""

import dataclasses
import gc
import io
import resource
import time

import numpy as np
import pytest
from PIL import Image, ImageFilter

from app.services import metrics
from app.services.decode import _downscale
from app.services.exif import extract_exif
from app.services.metrics import FullResMetrics, ImageMetrics, compute_full_res_metrics, compute_metrics


def _solid_rgb(width: int, height: int, color: tuple[int, int, int]) -> np.ndarray:
    """Build a uniform-color RGB array for exposure/contrast fixtures."""
    return np.full((height, width, 3), color, dtype=np.uint8)


def _sharp_edge_rgb(width: int = 128, height: int = 96) -> np.ndarray:
    """A hard black/white vertical edge — maximal local Laplacian response."""
    array = np.zeros((height, width), dtype=np.uint8)
    array[:, width // 2 :] = 255
    rgb = np.stack([array, array, array], axis=-1)
    return rgb


def _blurred_copy(rgb: np.ndarray, radius: int = 6) -> np.ndarray:
    """A Gaussian-blurred copy of the same edge image — lower Laplacian
    response than the sharp original. Uses Pillow (already a project
    dependency) purely as a test-fixture blur, not part of the metric code."""
    image = Image.fromarray(rgb).filter(ImageFilter.GaussianBlur(radius=radius))
    return np.array(image)


# ---------------------------------------------------------------------------
# Exposure + contrast: uniform-gray fixture with a known answer
# ---------------------------------------------------------------------------


def test_uniform_gray_at_target_has_near_zero_exposure_offset():
    """A flat gray at the mid-gray target (118/255) should read as ~correctly
    exposed: ev_offset near zero, no clipping in either direction."""
    rgb = _solid_rgb(64, 48, (118, 118, 118))

    metrics = compute_metrics(rgb)

    assert metrics.mean_luma == pytest.approx(118 / 255, abs=1e-3)
    assert metrics.ev_offset == pytest.approx(0.0, abs=1e-2)
    assert metrics.clipped_highlights_pct == 0.0
    assert metrics.clipped_shadows_pct == 0.0


def test_uniform_gray_has_zero_contrast():
    """A perfectly flat image has zero standard deviation and zero dynamic
    range — the textbook "flat" case."""
    rgb = _solid_rgb(64, 48, (118, 118, 118))

    metrics = compute_metrics(rgb)

    assert metrics.global_contrast == pytest.approx(0.0, abs=1e-9)
    assert metrics.dynamic_range == pytest.approx(0.0, abs=1e-9)


def test_bright_overexposed_image_reports_negative_ev_offset_and_clipping():
    """A near-white image should read as overexposed: negative ev_offset
    (needs to be pulled down) and a majority of pixels flagged as clipped
    highlights (L >= 250)."""
    rgb = _solid_rgb(64, 48, (255, 255, 255))

    metrics = compute_metrics(rgb)

    assert metrics.ev_offset < 0
    assert metrics.clipped_highlights_pct == pytest.approx(100.0)
    assert metrics.clipped_shadows_pct == 0.0


def test_dark_underexposed_image_reports_positive_ev_offset_and_clipping():
    """A near-black image should read as underexposed: positive ev_offset
    (needs to be pulled up) and a majority of pixels flagged as clipped
    shadows (L <= 5)."""
    rgb = _solid_rgb(64, 48, (0, 0, 0))

    metrics = compute_metrics(rgb)

    assert metrics.ev_offset > 0
    assert metrics.clipped_shadows_pct == pytest.approx(100.0)
    assert metrics.clipped_highlights_pct == 0.0


def test_higher_variance_image_has_higher_contrast_than_flat_image():
    """A half-black/half-white image has much higher global_contrast and
    dynamic_range than a uniform mid-gray image of the same size."""
    flat_rgb = _solid_rgb(64, 48, (118, 118, 118))
    high_contrast_rgb = _sharp_edge_rgb(64, 48)

    flat_metrics = compute_metrics(flat_rgb)
    high_contrast_metrics = compute_metrics(high_contrast_rgb)

    assert high_contrast_metrics.global_contrast > flat_metrics.global_contrast
    assert high_contrast_metrics.dynamic_range > flat_metrics.dynamic_range


# ---------------------------------------------------------------------------
# Luma percentiles (feature-5, plan.md D7). AC5, AC6, AC7 — ev_offset keeps
# its EXACT pre-feature definition and clamp; only the percentiles are new.
# ---------------------------------------------------------------------------


def test_luma_percentiles_are_monotone_and_in_unit_range():
    """AC5: luma_p5 <= luma_p50 <= luma_p95, all on the 0..1 scale (the
    same scale mean_luma already uses), across flat, bright, and
    high-contrast fixtures."""
    for rgb in (
        _solid_rgb(64, 48, (50, 50, 50)),
        _solid_rgb(64, 48, (200, 200, 200)),
        _sharp_edge_rgb(64, 48),
    ):
        result = compute_metrics(rgb)
        assert 0.0 <= result.luma_p5 <= result.luma_p50 <= result.luma_p95 <= 1.0


def test_uniform_frame_has_identical_percentiles_and_mean():
    """A perfectly flat frame has p5 == p50 == p95 == mean_luma — the
    textbook degenerate case, and a cheap correctness check on the
    percentile plumbing itself."""
    rgb = _solid_rgb(64, 48, (80, 80, 80))

    result = compute_metrics(rgb)

    assert result.luma_p5 == pytest.approx(80 / 255)
    assert result.luma_p50 == pytest.approx(80 / 255)
    assert result.luma_p95 == pytest.approx(80 / 255)
    assert result.mean_luma == pytest.approx(80 / 255)


def test_luma_percentiles_come_from_a_single_shared_percentile_call(monkeypatch):
    """AC5 (structural half): the exposure percentiles (p5/p50/p95) and
    contrast's dynamic-range bounds (p1/p99) are threaded from ONE shared
    np.percentile([1,5,50,95,99]) call per compute_metrics invocation
    (plan.md D7) — not the two separate calls a naive addition would
    reintroduce (one sort of the luma array, not two)."""
    rgb = _sharp_edge_rgb(64, 48)
    call_count = 0
    real_percentile = np.percentile

    def _counting_percentile(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        return real_percentile(*args, **kwargs)

    monkeypatch.setattr(np, "percentile", _counting_percentile)

    compute_metrics(rgb)

    assert call_count == 1


def test_low_key_and_underexposed_images_are_distinguishable_by_percentiles():
    """AC6: a deliberately low-key image with clean shadow detail and a
    genuinely underexposed (crushed-blacks) image can share a comparable
    mean_luma yet read very differently once luma_p5/clipped_shadows_pct
    are examined — exactly the discrimination this feature adds percentiles
    to make possible."""
    height, width = 48, 64
    total_pixel_count = height * width

    # Flat low-key gray: nothing crushed, p5 sits right at the frame value.
    low_key_rgb = _solid_rgb(width, height, (50, 50, 50))

    # Bimodal: mostly crushed near-black, with just enough blown-white
    # pixels to land at roughly the SAME mean_luma as the low-key frame —
    # same average brightness, a very different shadow distribution shape.
    bright_fraction = 50 / 255
    bright_pixel_count = round(bright_fraction * total_pixel_count)
    underexposed_rgb = np.zeros((height, width, 3), dtype=np.uint8)
    flat_pixels = underexposed_rgb.reshape(-1, 3)
    flat_pixels[:bright_pixel_count] = (255, 255, 255)

    low_key_metrics = compute_metrics(low_key_rgb)
    underexposed_metrics = compute_metrics(underexposed_rgb)

    assert low_key_metrics.mean_luma == pytest.approx(underexposed_metrics.mean_luma, abs=0.02)
    assert low_key_metrics.luma_p5 > underexposed_metrics.luma_p5
    assert low_key_metrics.clipped_shadows_pct == 0.0
    assert underexposed_metrics.clipped_shadows_pct > 50.0


def test_ev_offset_formula_is_pinned_against_a_hand_computed_value():
    """AC7: ev_offset keeps its EXACT pre-feature definition —
    log2(MID_GRAY_TARGET_255 / mean_luma_255) — unchanged by this feature
    (plan.md D7, requirements.md: "nothing downstream shifts"). Pinned
    against a hand-computed value so a future edit to the formula has to be
    a deliberate, visible diff here."""
    mid_value = 80
    rgb = _solid_rgb(64, 48, (mid_value, mid_value, mid_value))
    expected_ev_offset = float(np.log2(metrics.MID_GRAY_TARGET_255 / mid_value))

    result = compute_metrics(rgb)

    assert result.ev_offset == pytest.approx(expected_ev_offset, abs=1e-6)


def test_ev_offset_clamp_saturates_at_both_bounds():
    """AC7: the +/-EV_OFFSET_BOUND clamp is symmetric and reachable in
    BOTH directions. The negative bound is unreachable through any real
    8-bit RGB frame (mean_luma tops out at 255, giving
    log2(118/255) ~= -1.11, far short of -6.0) — so this calls
    `_compute_exposure_levels` directly with a synthetic luma array to
    exercise the formula/clamp in isolation, the only way to actually pin
    the documented symmetric bound rather than merely asserting a sign."""
    absurdly_bright_luma = np.full((4, 4), 100_000.0)
    absurdly_dark_luma = np.full((4, 4), 1e-9)

    bright_percentiles = metrics._luma_percentiles(absurdly_bright_luma)
    dark_percentiles = metrics._luma_percentiles(absurdly_dark_luma)

    bright_result = metrics._compute_exposure_levels(absurdly_bright_luma, bright_percentiles)
    dark_result = metrics._compute_exposure_levels(absurdly_dark_luma, dark_percentiles)

    assert bright_result["ev_offset"] == pytest.approx(-metrics.EV_OFFSET_BOUND)
    assert dark_result["ev_offset"] == pytest.approx(metrics.EV_OFFSET_BOUND)


# ---------------------------------------------------------------------------
# Sharpness: a sharp edge must score higher than its blurred copy
# ---------------------------------------------------------------------------


def test_sharp_edge_has_higher_laplacian_variance_than_blurred_copy():
    """The classic focus-measure property: blurring an image reduces the
    variance of its Laplacian. This is the discriminating test AC10 names."""
    sharp_rgb = _sharp_edge_rgb()
    blurred_rgb = _blurred_copy(sharp_rgb)

    sharp_metrics = compute_metrics(sharp_rgb)
    blurred_metrics = compute_metrics(blurred_rgb)

    assert sharp_metrics.lap_var > blurred_metrics.lap_var


def test_flat_image_has_near_zero_sharpness():
    """A perfectly flat image has no edges at all — its Laplacian variance
    should be (near) zero, the "soft / out of focus" floor case."""
    rgb = _solid_rgb(64, 48, (118, 118, 118))

    metrics = compute_metrics(rgb)

    assert metrics.lap_var == pytest.approx(0.0, abs=1e-6)


# ---------------------------------------------------------------------------
# White balance: a color-cast fixture must yield the expected sign
# ---------------------------------------------------------------------------


def test_warm_cast_image_yields_positive_warm_cool():
    """A red/orange-leaning image (warm cast) should read as warm: r_g_ratio
    above b_g_ratio, so warm_cool > 0, and a cooler-than-daylight-hint CCT
    reading is not required (the CCT hint is explicitly approximate)."""
    warm_rgb = _solid_rgb(64, 48, (180, 130, 90))

    metrics = compute_metrics(warm_rgb)

    assert metrics.r_g_ratio > metrics.b_g_ratio
    assert metrics.warm_cool > 0


def test_cool_cast_image_yields_negative_warm_cool():
    """A blue-leaning image (cool cast) should read as cool: b_g_ratio above
    r_g_ratio, so warm_cool < 0."""
    cool_rgb = _solid_rgb(64, 48, (90, 130, 180))

    metrics = compute_metrics(cool_rgb)

    assert metrics.b_g_ratio > metrics.r_g_ratio
    assert metrics.warm_cool < 0


def test_neutral_gray_has_near_zero_warm_cool_and_tint():
    """A neutral gray has no color cast: warm_cool and tint_gm both read
    near zero."""
    neutral_rgb = _solid_rgb(64, 48, (128, 128, 128))

    metrics = compute_metrics(neutral_rgb)

    assert metrics.warm_cool == pytest.approx(0.0, abs=1e-6)
    assert metrics.tint_gm == pytest.approx(0.0, abs=1e-6)


def test_green_cast_image_yields_positive_tint_gm():
    """A green-leaning cast (green above the red/blue average) should read
    as a positive tint_gm — the green<->magenta axis the plan names."""
    green_cast_rgb = _solid_rgb(64, 48, (100, 160, 100))

    metrics = compute_metrics(green_cast_rgb)

    assert metrics.tint_gm > 0


def test_magenta_cast_image_yields_negative_tint_gm():
    """A magenta-leaning cast (red/blue above green) should read as a
    negative tint_gm."""
    magenta_cast_rgb = _solid_rgb(64, 48, (160, 100, 160))

    metrics = compute_metrics(magenta_cast_rgb)

    assert metrics.tint_gm < 0


# ---------------------------------------------------------------------------
# White balance: the three-rung sample ladder + wb_confidence (feature-5,
# plan.md D6). AC1-AC4, AC28.
# ---------------------------------------------------------------------------


def _split_frame_rgb(
    width: int,
    height: int,
    top_color: tuple[int, int, int],
    bottom_color: tuple[int, int, int],
) -> np.ndarray:
    """A frame whose top half is one solid color and bottom half another —
    the simplest possible "saturated subject + neutral region" mixed scene."""
    rgb = np.zeros((height, width, 3), dtype=np.uint8)
    midpoint = height // 2
    rgb[:midpoint] = top_color
    rgb[midpoint:] = bottom_color
    return rgb


def _naive_whole_frame_warm_cool(rgb: np.ndarray) -> float:
    """The pre-feature gray-world estimate — every pixel, no saturation
    restriction, no clipping mask — used as the "whole-frame gray-world
    estimate" baseline AC1 compares the restricted rung-1 estimate against."""
    red_mean = float(rgb[..., 0].astype(np.float64).mean())
    green_mean = float(rgb[..., 1].astype(np.float64).mean())
    blue_mean = float(rgb[..., 2].astype(np.float64).mean())
    r_g_ratio = red_mean / max(green_mean, metrics._EPSILON)
    b_g_ratio = blue_mean / max(green_mean, metrics._EPSILON)
    return r_g_ratio - b_g_ratio


def test_mixed_scene_rung_one_fires_and_shrinks_the_warm_cool_estimate():
    """AC1: a mixed scene (a saturated warm subject over a neutral gray
    region) restricts the gray-world sample to the low-saturation pixels —
    rung 1 fires (neutral_pixel_pct > 0) — and the resulting |warm_cool| is
    materially smaller than the naive whole-frame estimate, which the
    saturated subject alone would otherwise skew warm."""
    rgb = _split_frame_rgb(64, 48, top_color=(200, 100, 50), bottom_color=(128, 128, 128))

    result = compute_metrics(rgb)
    naive_warm_cool = _naive_whole_frame_warm_cool(rgb)

    assert result.neutral_pixel_pct > 0, "rung 1 must have fired on the neutral half"
    assert abs(result.warm_cool) < abs(naive_warm_cool)
    # The neutral bottom half is exactly gray, so the restricted estimate
    # should land at (or very near) zero, not merely "somewhat smaller".
    assert result.warm_cool == pytest.approx(0.0, abs=1e-6)


def test_tungsten_gray_chart_falls_to_rung_two_with_the_pre_feature_value():
    """AC2 — the no-false-negative property: a genuine illuminant cast
    RAISES the saturation of a neutral surface (a gray chart under tungsten
    reads roughly S ~= 0.5, plan.md D6), so rung 1 finds nothing, the ladder
    falls to rung 2, and warm_cool comes out numerically IDENTICAL to the
    pre-feature (non-clipped-only, no saturation filter) computation — the
    fix must be a no-op on exactly the case it must not regress."""
    rgb = _solid_rgb(64, 48, (200, 150, 100))  # plan.md's own tungsten example

    result = compute_metrics(rgb)

    assert result.neutral_pixel_pct == 0.0, "S ~= 0.5 must not qualify for rung 1"
    assert result.warm_cool > 0, "a warm tungsten cast must still read warm"
    assert result.warm_cool == pytest.approx(_naive_whole_frame_warm_cool(rgb))


def test_pure_white_frame_resolves_through_rung_three_with_finite_fields():
    """AC3: nothing non-clipped exists, so the ladder falls straight to
    rung 3 (today's full-frame fallback) — every WB field stays finite."""
    rgb = _solid_rgb(64, 48, (255, 255, 255))

    result = compute_metrics(rgb)

    assert result.neutral_pixel_pct == 0.0
    for value in (result.wb_confidence, result.scene_saturation, result.warm_cool):
        assert np.isfinite(value)
    assert 0.0 <= result.wb_confidence <= 1.0


def test_pure_black_frame_resolves_through_rung_three_with_finite_fields():
    """AC3: the pure-black twin of the above."""
    rgb = _solid_rgb(64, 48, (0, 0, 0))

    result = compute_metrics(rgb)

    assert result.neutral_pixel_pct == 0.0
    for value in (result.wb_confidence, result.scene_saturation, result.warm_cool):
        assert np.isfinite(value)
    assert 0.0 <= result.wb_confidence <= 1.0


def test_below_minimum_neutral_pixels_falls_to_rung_two_but_still_reports_true_percentage():
    """AC3: a handful of neutral pixels scattered in an otherwise saturated
    frame — below MIN_NEUTRAL_PIXELS — must not fire rung 1, but
    neutral_pixel_pct still reports the true (small, nonzero) qualifying
    fraction rather than being clamped to 0 once the ladder moves on."""
    height, width = 48, 64
    rgb = np.full((height, width, 3), (210, 60, 60), dtype=np.uint8)  # saturated red, non-clipped
    scattered_neutral_pixel_count = 10
    flat = rgb.reshape(-1, 3)
    flat[:scattered_neutral_pixel_count] = (128, 128, 128)
    total_pixel_count = height * width
    assert scattered_neutral_pixel_count < metrics.MIN_NEUTRAL_PIXELS_FLOOR

    result = compute_metrics(rgb)

    expected_pct = 100.0 * scattered_neutral_pixel_count / total_pixel_count
    assert result.neutral_pixel_pct == pytest.approx(expected_pct)
    # Rung 1 did not fire (too few qualifying pixels), so the estimate must
    # match rung 2's non-clipped-mask formula — the whole frame here, since
    # both the red base and the sprinkled gray dots are non-clipped.
    assert result.warm_cool == pytest.approx(_naive_whole_frame_warm_cool(rgb))


def test_wb_confidence_orders_the_three_canonical_scenes_strictly():
    """AC4: wb_confidence orders saturated-red < tungsten-gray-chart <
    ordinary-mixed-daylight strictly, without pinning magic values — the
    two-term formula is deliberately shaped so this ordering holds
    (plan.md D6 "The confidence signal")."""
    saturated_red_rgb = _solid_rgb(64, 48, (230, 10, 10))
    tungsten_gray_chart_rgb = _solid_rgb(64, 48, (200, 150, 100))
    # A 90/10 neutral-to-tinted split: mostly neutral, with a smaller
    # saturated patch that (per plan.md's framing) exists but does not
    # outvote the neutral majority — the "ordinary mixed daylight scene".
    height, width = 48, 64
    mixed_daylight_rgb = np.zeros((height, width, 3), dtype=np.uint8)
    neutral_row_count = round(height * 0.9)
    mixed_daylight_rgb[:neutral_row_count] = (128, 128, 128)
    mixed_daylight_rgb[neutral_row_count:] = (180, 140, 90)

    red_confidence = compute_metrics(saturated_red_rgb).wb_confidence
    tungsten_confidence = compute_metrics(tungsten_gray_chart_rgb).wb_confidence
    mixed_confidence = compute_metrics(mixed_daylight_rgb).wb_confidence

    assert 0.0 <= red_confidence <= tungsten_confidence <= mixed_confidence <= 1.0
    assert red_confidence < tungsten_confidence < mixed_confidence


def test_wb_confidence_hedge_threshold_is_a_single_sourced_module_constant():
    """AC20's prerequisite: the hedge threshold lives with the metric (D8 —
    "the threshold lives with the metric, and the scale's definition is in
    metrics.py"), so recipe.py can interpolate it rather than duplicate it."""
    assert 0.0 < metrics.WB_CONFIDENCE_HEDGE_THRESHOLD < 1.0


def test_clipping_boundary_exact_counts_at_luma_4_5_6_and_249_250_251():
    """AC28 — closes the inherited feature-4 mutation survivor: no prior
    fixture placed a pixel at exactly the clip threshold, so `>=`->`>` and
    `<=`->`<` mutants on _clipping_percentages survived undetected.
    Grayscale pixels (R=G=B=v) give luma == v exactly, since the Rec. 709
    weights (0.2126+0.7152+0.0722) sum to 1.0 — a direct, unambiguous
    placement at the boundary."""
    height, width = 10, 10
    rgb = np.full((height, width, 3), 128, dtype=np.uint8)
    boundary_values = [4, 5, 6, 249, 250, 251]
    for index, value in enumerate(boundary_values):
        row, col = divmod(index, width)
        rgb[row, col] = (value, value, value)

    clipped_highlights_pct, clipped_shadows_pct = metrics._clipping_percentages(rgb)

    total_pixel_count = height * width
    # SHADOW_CLIP_THRESHOLD = 5, inclusive ("<="): 4 and 5 count, 6 does not.
    assert clipped_shadows_pct == pytest.approx(100.0 * 2 / total_pixel_count)
    # HIGHLIGHT_CLIP_THRESHOLD = 250, inclusive (">="): 250 and 251 count, 249 does not.
    assert clipped_highlights_pct == pytest.approx(100.0 * 2 / total_pixel_count)


# ---------------------------------------------------------------------------
# Bounds: every metric returns a finite, sanely-bounded number
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rgb",
    [
        _solid_rgb(64, 48, (0, 0, 0)),
        _solid_rgb(64, 48, (255, 255, 255)),
        _solid_rgb(64, 48, (118, 118, 118)),
        _sharp_edge_rgb(),
    ],
)
def test_all_metrics_are_finite_and_bounded(rgb):
    """No metric ever returns NaN/inf, and each stays within its documented
    range regardless of how extreme the input image is."""
    metrics = compute_metrics(rgb)

    for value in (
        metrics.mean_luma,
        metrics.ev_offset,
        metrics.clipped_highlights_pct,
        metrics.clipped_shadows_pct,
        metrics.global_contrast,
        metrics.dynamic_range,
        metrics.r_g_ratio,
        metrics.b_g_ratio,
        metrics.warm_cool,
        metrics.tint_gm,
        metrics.cct_hint_kelvin,
        metrics.lap_var,
        metrics.neutral_pixel_pct,
        metrics.scene_saturation,
        metrics.wb_confidence,
        metrics.luma_p5,
        metrics.luma_p50,
        metrics.luma_p95,
    ):
        assert np.isfinite(value)

    assert 0.0 <= metrics.mean_luma <= 1.0
    assert -6.0 <= metrics.ev_offset <= 6.0
    assert 0.0 <= metrics.clipped_highlights_pct <= 100.0
    assert 0.0 <= metrics.clipped_shadows_pct <= 100.0
    assert 0.0 <= metrics.global_contrast <= 1.0
    assert 0.0 <= metrics.dynamic_range <= 1.0
    assert 0.0 <= metrics.luma_p5 <= metrics.luma_p50 <= metrics.luma_p95 <= 1.0
    # A pure-black fixture legitimately has all channel means at zero, so
    # the gray-world ratios floor at 0.0 rather than being strictly positive.
    assert metrics.r_g_ratio >= 0
    assert metrics.b_g_ratio >= 0
    assert 1000.0 <= metrics.cct_hint_kelvin <= 15000.0
    assert metrics.lap_var >= 0.0
    assert 0.0 <= metrics.neutral_pixel_pct <= 100.0
    assert 0.0 <= metrics.scene_saturation <= 1.0
    assert 0.0 <= metrics.wb_confidence <= 1.0


# ---------------------------------------------------------------------------
# Part 3 (T3): the bounded full-resolution sharpness + clipping pass
# (AC16, AC17, AC18, AC20 — plan.md Decision B's sharpness_index retirement
# and the ImageMetrics 12-field shape land in T5, not here.)
# ---------------------------------------------------------------------------


def _noise_rgb(width: int, height: int, seed: int = 0) -> np.ndarray:
    """A deterministic pseudo-random RGB array — cheap stand-in for a
    "real photo" fixture where flat-color shortcuts (e.g. every pixel
    identical) would trivially satisfy a memory-bound assertion."""
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)


def test_tile_grid_geometry_is_bounded_and_deduplicated():
    """AC16: the sharpness tile grid never exceeds SHARPNESS_TILE_GRID**2 (9)
    tiles, every tile is fully in-bounds, and a degenerate (smaller than one
    tile) image collapses to exactly one tile rather than nine duplicates."""
    # A large image: the full 3x3 grid, no dedup collision expected.
    bounds = metrics._tile_bounds(height=3000, width=4000)
    assert 1 <= len(bounds) <= metrics.SHARPNESS_TILE_GRID**2
    assert len(bounds) == len(set(bounds)), "tile_bounds must already be deduplicated"
    for top, left, tile_height, tile_width in bounds:
        assert 0 <= top <= 3000 - tile_height
        assert 0 <= left <= 4000 - tile_width
        assert tile_height == min(metrics.SHARPNESS_TILE_PX, 3000)
        assert tile_width == min(metrics.SHARPNESS_TILE_PX, 4000)

    # A degenerate (sub-tile) image collapses to exactly one whole-image tile.
    degenerate_bounds = metrics._tile_bounds(height=10, width=10)
    assert degenerate_bounds == [(0, 0, 10, 10)]

    # A 1x1 image is the extreme degenerate case — still exactly one tile.
    pixel_bounds = metrics._tile_bounds(height=1, width=1)
    assert pixel_bounds == [(0, 0, 1, 1)]


def test_lap_var_takes_the_max_across_tiles():
    """AC16: one sharp tile amid an otherwise flat frame must dominate the
    combined lap_var — max, not mean, is the combiner (plan.md: focus is a
    property of the subject, not the frame)."""
    height, width = 1200, 1200
    flat_rgb = np.full((height, width, 3), 118, dtype=np.uint8)
    sharp_edge = _sharp_edge_rgb(width=metrics.SHARPNESS_TILE_PX, height=metrics.SHARPNESS_TILE_PX)

    # Stamp one sharp tile into the top-left corner of an otherwise flat frame.
    mixed_rgb = flat_rgb.copy()
    mixed_rgb[: metrics.SHARPNESS_TILE_PX, : metrics.SHARPNESS_TILE_PX] = sharp_edge

    flat_full_res = compute_full_res_metrics(flat_rgb)
    mixed_full_res = compute_full_res_metrics(mixed_rgb)

    assert flat_full_res.lap_var == pytest.approx(0.0, abs=1e-6)
    assert mixed_full_res.lap_var > flat_full_res.lap_var


def test_clipping_census_is_exact_across_chunk_boundaries():
    """AC17: clipped_highlights_pct/clipped_shadows_pct are an EXACT
    whole-frame census, accumulated over CLIP_CHUNK_PIXELS-bounded row bands
    — not a spatial sample. A frame whose blown patch straddles a chunk
    boundary must still report the true percentage."""
    width = 4000
    # Small enough rows_per_chunk that a deliberately placed patch straddles
    # the boundary between the first and second row band.
    rows_per_chunk = max(1, metrics.CLIP_CHUNK_PIXELS // width)
    height = rows_per_chunk * 3  # several full chunks
    rgb = np.full((height, width, 3), 118, dtype=np.uint8)

    # A patch of blown highlight pixels straddling the row-band boundary.
    boundary_row = rows_per_chunk
    patch_rows = slice(boundary_row - 5, boundary_row + 5)
    patch_cols = slice(0, 50)
    rgb[patch_rows, patch_cols] = 255
    expected_highlight_pixels = 10 * 50

    full_res = compute_full_res_metrics(rgb)

    total_pixels = height * width
    expected_pct = 100.0 * expected_highlight_pixels / total_pixels
    assert full_res.clipped_highlights_pct == pytest.approx(expected_pct, abs=1e-9)
    assert full_res.clipped_shadows_pct == 0.0


def test_full_res_pass_never_exceeds_the_bounded_buffer(monkeypatch):
    """AC18 — the CI-gated (non-perf) DoS invariant: the full-res pass never
    materializes a pixel buffer larger than max(SHARPNESS_TILE_PX**2,
    CLIP_CHUNK_PIXELS), and strictly smaller than the frame. Deliberately NOT
    perf-marked — the merge gate runs `-m "not perf"`, so this is the only
    automated guard against the High-severity DoS threat (D1)."""
    height, width = 3000, 4000
    rgb = _noise_rgb(width=width, height=height, seed=1)

    observed_pixel_counts: list[int] = []
    original_compute_luma = metrics._compute_luma

    def _instrumented_compute_luma(rgb_array: np.ndarray) -> np.ndarray:
        observed_pixel_counts.append(rgb_array.shape[0] * rgb_array.shape[1])
        return original_compute_luma(rgb_array)

    monkeypatch.setattr(metrics, "_compute_luma", _instrumented_compute_luma)

    metrics.compute_full_res_metrics(rgb)

    assert observed_pixel_counts, "expected the full-res pass to call _compute_luma"
    frame_pixels = height * width
    bounded_buffer_ceiling = max(metrics.SHARPNESS_TILE_PX**2, metrics.CLIP_CHUNK_PIXELS)
    max_observed = max(observed_pixel_counts)
    assert max_observed <= bounded_buffer_ceiling
    assert max_observed < frame_pixels


@pytest.mark.parametrize(
    ("height", "width"),
    [
        (2, 2_000_000),  # width > CLIP_CHUNK_PIXELS — one row already busts a row-only bound
        (1, 4_000_000),  # single-row extreme: the whole frame is one row
        (2_000_000, 2),  # the transposed case, which a row-only walk handles
    ],
)
def test_bounded_buffer_holds_for_extreme_aspect_ratios(monkeypatch, height, width):
    """AC18, adversarial: the D1 memory bound must hold for EVERY legal shape,
    not just the ~4:3 frames the 3000x4000 case covers.

    A row-count-only chunk bound floors at one row, so on a frame wider than
    CLIP_CHUNK_PIXELS a single band is the whole frame — a legal ~57 KB
    1x100,000,000 px PNG passes both the 50 MB byte cap and the 100 M pixel
    cap and would drive a multi-GB float64 allocation in a single-process app
    on a route any signed-in user can reach. The census block is therefore
    bounded on both axes; this pins that.
    """
    rgb = np.zeros((height, width, 3), dtype=np.uint8)

    observed_pixel_counts: list[int] = []
    original_compute_luma = metrics._compute_luma

    def _instrumented_compute_luma(rgb_array: np.ndarray) -> np.ndarray:
        observed_pixel_counts.append(rgb_array.shape[0] * rgb_array.shape[1])
        return original_compute_luma(rgb_array)

    monkeypatch.setattr(metrics, "_compute_luma", _instrumented_compute_luma)

    metrics.compute_full_res_metrics(rgb)

    bounded_buffer_ceiling = max(metrics.SHARPNESS_TILE_PX**2, metrics.CLIP_CHUNK_PIXELS)
    max_observed = max(observed_pixel_counts)
    assert max_observed <= bounded_buffer_ceiling, (
        f"{height}x{width}: built a {max_observed:,}px buffer, "
        f"ceiling is {bounded_buffer_ceiling:,}px"
    )


def test_clipping_census_is_exact_on_an_extreme_aspect_ratio():
    """The both-axes chunk walk must still visit every pixel exactly once —
    bounding memory must not cost census accuracy (AC17)."""
    height, width = 3, 2_500_000
    rgb = np.zeros((height, width, 3), dtype=np.uint8)
    # Blown pixels deliberately spread across several column blocks, including
    # the far edge, so a walk that dropped a block would under-report.
    rgb[0, :1000] = 255
    rgb[1, 1_200_000:1_201_000] = 255
    rgb[2, -1000:] = 255

    full_res = compute_full_res_metrics(rgb)

    total_pixels = height * width
    assert full_res.clipped_highlights_pct == pytest.approx(
        100.0 * 3000 / total_pixels, abs=1e-9
    )
    assert full_res.clipped_shadows_pct == pytest.approx(
        100.0 * (total_pixels - 3000) / total_pixels, abs=1e-9
    )


def test_fifteen_aggregate_fields_are_unaffected_by_full_res_values():
    """AC20 (extended by feature-5 D6/D7): mean_luma, ev_offset,
    global_contrast, dynamic_range, all eight white-balance fields (the
    original five plus neutral_pixel_pct/scene_saturation/wb_confidence),
    and the three luma percentiles (luma_p5/p50/p95 — computed from the
    SAME shared percentile call over the downscaled luma array) come from
    the downscaled array regardless of what full_res carries — passing a
    deliberately absurd FullResMetrics changes only the full-res-sourced
    fields (clipped_highlights_pct, clipped_shadows_pct, lap_var), never
    these fifteen aggregate fields."""
    rgb = _solid_rgb(64, 48, (180, 130, 90))

    default_metrics = compute_metrics(rgb)
    absurd_full_res = FullResMetrics(
        lap_var=999_999.0, clipped_highlights_pct=42.0, clipped_shadows_pct=17.0
    )
    overridden_metrics = compute_metrics(rgb, full_res=absurd_full_res)

    aggregate_field_names = (
        "mean_luma",
        "ev_offset",
        "global_contrast",
        "dynamic_range",
        "r_g_ratio",
        "b_g_ratio",
        "warm_cool",
        "tint_gm",
        "cct_hint_kelvin",
        "neutral_pixel_pct",
        "scene_saturation",
        "wb_confidence",
        "luma_p5",
        "luma_p50",
        "luma_p95",
    )
    for field_name in aggregate_field_names:
        assert getattr(default_metrics, field_name) == getattr(overridden_metrics, field_name), (
            f"{field_name} must be unaffected by full_res"
        )

    assert overridden_metrics.clipped_highlights_pct == 42.0
    assert overridden_metrics.clipped_shadows_pct == 17.0
    assert overridden_metrics.lap_var == 999_999.0


def test_clipping_percentages_guards_a_zero_pixel_frame():
    """Edge case: a zero-height (or zero-width) frame must return 0.0/0.0
    rather than dividing by zero — defensive, since decode.py never actually
    produces a zero-dimension array, but the guard exists and must be
    exercised (AC27: every new branch covered)."""
    empty_rgb = np.zeros((0, 10, 3), dtype=np.uint8)

    highlights_pct, shadows_pct = metrics._clipping_percentages(empty_rgb)

    assert highlights_pct == 0.0
    assert shadows_pct == 0.0


def test_compute_full_res_metrics_returns_finite_values_for_a_degenerate_image():
    """Edge case (plan.md "Edge cases (handled by construction)"): a 1x1
    image must never produce NaN — zero-variance/single-element arrays
    return 0.0."""
    rgb = np.zeros((1, 1, 3), dtype=np.uint8)

    full_res = compute_full_res_metrics(rgb)

    assert np.isfinite(full_res.lap_var)
    assert np.isfinite(full_res.clipped_highlights_pct)
    assert np.isfinite(full_res.clipped_shadows_pct)


# ---------------------------------------------------------------------------
# Part 3 (T5): Decision B — sharpness_index is retired, not redefined.
# With the sharpness pass tile-sourced, its size-normalization divisor became
# functionally constant, so the field was a pure rescale of lap_var presented
# to Claude as if it were independent evidence — the exact defect class Part 3
# exists to fix (AC23).
# ---------------------------------------------------------------------------


def test_image_metrics_field_set_pins_the_current_shape():
    """AC23 (feature-4) pinned ImageMetrics at exactly the 12 fields sent to
    Claude at the time. Feature-5 (plan.md D6/D7) adds six more fields
    across two tasks — three white-balance fields (T3: neutral_pixel_pct,
    scene_saturation, wb_confidence) and three luma percentiles (T4:
    luma_p5/p50/p95) — before recipe.py is wired to render them (T5). This
    test tracks ImageMetrics's actual current shape at each step so a field
    can never silently drift from what this pin says exists, even
    mid-feature; the "sent to Claude" parity claim itself is restored once
    T5 wires every new field into the prompt."""
    field_names = {field.name for field in dataclasses.fields(ImageMetrics)}

    assert len(field_names) == 18
    assert field_names == {
        "mean_luma",
        "ev_offset",
        "clipped_highlights_pct",
        "clipped_shadows_pct",
        "global_contrast",
        "dynamic_range",
        "r_g_ratio",
        "b_g_ratio",
        "warm_cool",
        "tint_gm",
        "cct_hint_kelvin",
        "lap_var",
        "neutral_pixel_pct",
        "scene_saturation",
        "wb_confidence",
        "luma_p5",
        "luma_p50",
        "luma_p95",
    }
    assert "sharpness_index" not in field_names


# ---------------------------------------------------------------------------
# Part 3 (T6): the Q1/Part-3 deviation-note honesty record (AC25), and the
# perf-marked envelope tests (AC19, AC26) — both deselected by the CI merge
# gate's `-m "not perf"` filter (see tests/README.md's marker-convention
# section for why AC18, not these, is the CI-gated DoS guard).
# ---------------------------------------------------------------------------


def test_q1_deviation_note_documents_the_new_sampling():
    """AC25: the module docstring's Part 3 deviation note records all five
    required items — the tile grid is a SAMPLE (not exhaustive), the max
    combiner and its outlier sensitivity, the clipping census is EXACT (not
    sampled), sharpness_index's retirement and why, and the %.1f prompt
    precision floor. A source-text check rather than a behavioral one,
    because this is a documentation/honesty requirement, not a code path."""
    module_doc = metrics.__doc__

    # (a) sharpness is sampled, not exhaustive — the tile grid.
    assert "SAMPLED, not exhaustive" in module_doc
    assert "3x3" in module_doc
    assert "512" in module_doc

    # (b) max combiner, disclosed outlier sensitivity.
    assert "combine by MAX" in module_doc
    assert "outlier-sensitive" in module_doc

    # (c) clipping is an exact whole-frame census, not sampled.
    assert "EXACT whole-frame census, not sampled" in module_doc

    # (d) sharpness_index retired, and why the normalization became meaningless.
    assert "sharpness_index" in module_doc
    assert "RETIRED, not redefined" in module_doc
    assert "functionally constant" in module_doc

    # (e) the %.1f prompt precision floor.
    assert "%.1f" in module_doc
    assert "0.05%" in module_doc


def test_feature5_deviation_note_documents_saturation_threshold_and_confidence():
    """AC30 (docs-match-code): the module docstring's FEATURE-5 DEVIATION
    NOTE block (plan.md D6/D7) records the tuned saturation threshold, the
    wb_confidence definition and its accepted hedging tradeoff, and the
    explicit ev_offset-unchanged statement — a structural check so this
    documentation requirement can't silently drift from the code it
    describes, mirroring the existing Part-3/Q1 precedent above."""
    module_doc = metrics.__doc__

    assert "FEATURE-5 DEVIATION NOTE" in module_doc
    assert "NEUTRAL_SATURATION_MAX = 0.25" in module_doc
    assert "TUNED constant, not a derived" in module_doc
    assert "wb_confidence`` measures how well a scene supports gray-world's" in module_doc
    assert "not whether a color cast is present" in module_doc
    assert "ev_offset` is UNCHANGED, on purpose" in module_doc


@pytest.mark.perf
def test_peak_rss_at_the_pixel_cap_stays_within_budget():
    """AC19: peak RSS growth during the full-res pass on an image at
    MAX_IMAGE_PIXELS stays within a stated 256 MB budget (5x the ~50MB
    design target, roughly 12x below the multi-GB naive-full-frame failure
    a pre-Part-3-shaped implementation would hit at this pixel count).

    perf-marked: this is the wall-clock/RSS-measurement half of the DoS
    guard, deliberately excluded from the CI merge gate (`-m "not perf"`,
    see tests/README.md) because coverage tracing + shared CI runners
    inflate both timing AND RSS unpredictably. AC18 (non-perf, CI-gated,
    tests/test_metrics.py::test_full_res_pass_never_exceeds_the_bounded_buffer)
    is what keeps the underlying DoS threat guarded when this lane doesn't run.

    Measures the DELTA after the source array already exists (not the cost
    of materializing the array itself) — the claim under test is that
    `compute_full_res_metrics`'s OWN additional allocation is bounded,
    independent of how large the array it was handed already is.
    """
    from app.services.decode import MAX_IMAGE_PIXELS

    long_edge_px = int(MAX_IMAGE_PIXELS**0.5)
    rgb = _noise_rgb(width=long_edge_px, height=long_edge_px, seed=2)

    gc.collect()
    baseline_rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

    metrics.compute_full_res_metrics(rgb)

    peak_rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # ru_maxrss is reported in KILOBYTES on Linux (this project's only
    # supported platform — CLAUDE.md's Packaging/runtime line); it never
    # decreases within a process, so this delta is a safe upper bound on
    # what the call itself added.
    rss_delta_mb = max(0, peak_rss_kb - baseline_rss_kb) / 1024.0

    assert rss_delta_mb <= 256.0, (
        f"full-res pass RSS delta {rss_delta_mb:.1f} MB exceeded the 256 MB budget "
        f"at {MAX_IMAGE_PIXELS:,} pixels"
    )


@pytest.mark.perf
def test_full_res_pass_under_3s_at_24mp():
    """AC26: the full-res metric pass adds <= 3s wall time for a 24MP
    (6000x4000) image on the local dev machine — the path that must still
    fit inside the browser's 30s /api/* abort on the re-run route (AC20's
    RERUN_TIMEOUT_SECONDS budget sits inside that same 30s window).

    perf-marked for the same reason as the RSS test above: deselected by
    CI's `-m "not perf"` filter; AC18 is the CI-gated counterpart that keeps
    the underlying DoS threat guarded regardless.
    """
    rgb = _noise_rgb(width=6000, height=4000, seed=3)

    start = time.perf_counter()
    metrics.compute_full_res_metrics(rgb)
    elapsed_seconds = time.perf_counter() - start

    assert elapsed_seconds <= 3.0, (
        f"full-res pass took {elapsed_seconds:.2f}s at 24MP, exceeding the 3s budget"
    )


# ---------------------------------------------------------------------------
# T8 (feature-5, AC25) — the whole local pass, all four legs, at 45 MP.
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def _local_pass_45mp_fixture() -> tuple[np.ndarray, bytes]:
    """A fixed 5500x8200 (45 MP) synthetic frame, built once per session:
    the raw RGB pixel array (fed directly to the three pixel-processing
    legs below) and a real JPEG encoding of the SAME array (fed to
    `extract_exif`, which needs bytes, not an array). Encoding to JPEG
    costs real seconds — plan.md's Test strategy is explicit that this
    belongs in a session-scoped fixture OUTSIDE the timed region, not
    charged against the 1500 ms budget."""
    rng = np.random.default_rng(seed=45)
    rgb = rng.integers(0, 256, size=(5500, 8200, 3), dtype=np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(rgb).save(buffer, format="JPEG", quality=90)
    return rgb, buffer.getvalue()


@pytest.mark.perf
def test_local_pass_under_ceiling_at_45mp(_local_pass_45mp_fixture):
    """AC25: the whole local pass — `compute_full_res_metrics` ->
    `_downscale` -> `compute_metrics` -> `extract_exif` — completes in
    under 1500 ms on a fixed 45 MP synthetic frame. Calibrated against the
    operator's own measurement on this machine, current `main`, BEFORE this
    feature's changes: 45 MP = 764 ms total (303 ms full-res + 441 ms
    downscale + 20 ms aggregates), so 1500 ms is roughly 2x headroom over
    that baseline plus this feature's new EXIF-extraction leg.

    Deliberately NOT routed through `decode_image`: that would fold in
    JPEG-decode time the 764 ms calibration figure does not contain, making
    this measurement incomparable to the one it was derived from (plan.md's
    Test strategy section, verbatim on this point).
    """
    rgb, jpeg_bytes = _local_pass_45mp_fixture

    full_res_start = time.perf_counter()
    full_res = compute_full_res_metrics(rgb)
    full_res_ms = (time.perf_counter() - full_res_start) * 1000

    downscale_start = time.perf_counter()
    downscaled_rgb = _downscale(rgb)
    downscale_ms = (time.perf_counter() - downscale_start) * 1000

    aggregate_start = time.perf_counter()
    compute_metrics(downscaled_rgb, full_res=full_res)
    aggregate_ms = (time.perf_counter() - aggregate_start) * 1000

    exif_start = time.perf_counter()
    extract_exif(jpeg_bytes, "jpg")
    exif_ms = (time.perf_counter() - exif_start) * 1000

    total_ms = full_res_ms + downscale_ms + aggregate_ms + exif_ms

    # Informational, not part of the pass/fail contract: testing.md's
    # per-leg figures (perf_measured.full_res_ms/downscale_ms/aggregate_ms/
    # exif_ms) are read off pytest's captured stdout for this test, printed
    # unconditionally (not only on failure) so a passing run still records
    # them.
    print(
        f"\nlocal pass @ 45MP: total={total_ms:.1f}ms "
        f"(full_res={full_res_ms:.1f}ms, downscale={downscale_ms:.1f}ms, "
        f"aggregate={aggregate_ms:.1f}ms, exif={exif_ms:.1f}ms)"
    )

    assert total_ms < 1500.0, (
        f"local pass at 45MP took {total_ms:.1f}ms, exceeding the 1500ms budget "
        f"(full_res={full_res_ms:.1f}ms, downscale={downscale_ms:.1f}ms, "
        f"aggregate={aggregate_ms:.1f}ms, exif={exif_ms:.1f}ms)"
    )
