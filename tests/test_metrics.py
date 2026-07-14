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

import numpy as np
import pytest
from PIL import Image, ImageFilter

from app.services.metrics import compute_metrics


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
    assert sharp_metrics.sharpness_index > blurred_metrics.sharpness_index


def test_flat_image_has_near_zero_sharpness():
    """A perfectly flat image has no edges at all — its Laplacian variance
    should be (near) zero, the "soft / out of focus" floor case."""
    rgb = _solid_rgb(64, 48, (118, 118, 118))

    metrics = compute_metrics(rgb)

    assert metrics.lap_var == pytest.approx(0.0, abs=1e-6)
    assert metrics.sharpness_index == pytest.approx(0.0, abs=1e-6)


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
        metrics.sharpness_index,
    ):
        assert np.isfinite(value)

    assert 0.0 <= metrics.mean_luma <= 1.0
    assert -6.0 <= metrics.ev_offset <= 6.0
    assert 0.0 <= metrics.clipped_highlights_pct <= 100.0
    assert 0.0 <= metrics.clipped_shadows_pct <= 100.0
    assert 0.0 <= metrics.global_contrast <= 1.0
    assert 0.0 <= metrics.dynamic_range <= 1.0
    # A pure-black fixture legitimately has all channel means at zero, so
    # the gray-world ratios floor at 0.0 rather than being strictly positive.
    assert metrics.r_g_ratio >= 0
    assert metrics.b_g_ratio >= 0
    assert 1000.0 <= metrics.cct_hint_kelvin <= 15000.0
    assert metrics.lap_var >= 0.0
    assert metrics.sharpness_index >= 0.0
