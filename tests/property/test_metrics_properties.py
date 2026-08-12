"""Property-based tests for app/services/metrics.py's Part 3 geometry
(feature-4-sonnet-panel-sharpness).

Why this file exists — the lesson from the security stage's F1 finding:
plan.md's AC18 asserted the D1 memory-bound invariant ("the full-res pass
never materializes a pixel buffer larger than a constant ceiling") at
exactly ONE frame shape (3000x4000). That held; a 1x100,000,000-class shape
did not, because `_clipping_percentages`'s chunk bound floored the row count
at 1 but never bounded the column count. Security fixed the code and added
three more hand-picked parametrized shapes.

A hand-picked list — even one deliberately chosen to include the previously-
broken shape class — is still a finite set of points, not the swept
property. This file asserts the SAME invariant Hypothesis-generates over
the input space, so a future regression that breaks it for some shape
nobody happened to write down still turns the suite red.
"""

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.extra.numpy import arrays

from app.services import metrics


# ---------------------------------------------------------------------------
# _tile_bounds — AC16's grid geometry: every shape must produce 1..9
# in-bounds, deduplicated tiles, each clamped to min(SHARPNESS_TILE_PX, dim).
# ---------------------------------------------------------------------------


@given(
    height=st.integers(min_value=1, max_value=20_000),
    width=st.integers(min_value=1, max_value=20_000),
)
@settings(max_examples=200, deadline=None)
def test_tile_bounds_always_in_range_deduplicated_and_clamped(height, width):
    bounds = metrics._tile_bounds(height=height, width=width)

    assert 1 <= len(bounds) <= metrics.SHARPNESS_TILE_GRID**2
    assert len(bounds) == len(set(bounds)), "tile_bounds produced a duplicate tile"

    expected_tile_height = min(metrics.SHARPNESS_TILE_PX, height)
    expected_tile_width = min(metrics.SHARPNESS_TILE_PX, width)

    for top, left, tile_height, tile_width in bounds:
        # In-bounds on both axes, for every generated shape (not just the
        # 3000x4000 / 10x10 / 1x1 examples in tests/test_metrics.py).
        assert 0 <= top
        assert top + tile_height <= height
        assert 0 <= left
        assert left + tile_width <= width
        assert tile_height == expected_tile_height
        assert tile_width == expected_tile_width


# ---------------------------------------------------------------------------
# The D1 memory bound — the exact property F1 broke. Swept over height AND
# width independently, including extreme aspect ratios in BOTH directions,
# with the pixel-area kept small enough to stay fast (the invariant is about
# the SHAPE of the bound, not about needing cap-sized arrays to observe it —
# security's own instrumentation approach, applied here as a property rather
# than a fixed example list).
# ---------------------------------------------------------------------------


def _observed_pixel_counts_for_clipping_pass(height, width):
    """Instruments `_compute_luma` for the duration of one call, without a
    pytest fixture — `@given`-decorated tests reuse the same test-function
    invocation across many generated examples, and a function-scoped
    `monkeypatch` fixture is not reset between them (Hypothesis's own
    health check catches this). A manual save/restore avoids the pitfall."""
    import numpy as np

    rgb = np.zeros((height, width, 3), dtype=np.uint8)
    observed: list[int] = []
    original_compute_luma = metrics._compute_luma

    def _instrumented(rgb_array):
        observed.append(rgb_array.shape[0] * rgb_array.shape[1])
        return original_compute_luma(rgb_array)

    metrics._compute_luma = _instrumented
    try:
        metrics._clipping_percentages(rgb)
    finally:
        metrics._compute_luma = original_compute_luma
    return observed


@given(
    # Extreme aspect ratios on both axes: one dimension can range up to a
    # multiple of CLIP_CHUNK_PIXELS (the exact shape class F1 broke), the
    # other is kept tiny so total allocated memory stays small in CI while
    # the aspect ratio itself stays extreme.
    height=st.integers(min_value=1, max_value=5),
    width=st.integers(min_value=1, max_value=3_000_000),
)
@settings(max_examples=40, deadline=None)
def test_clipping_pass_never_exceeds_the_bounded_buffer_wide(height, width):
    observed = _observed_pixel_counts_for_clipping_pass(height, width)
    assert observed, "expected the clipping pass to call _compute_luma at least once"
    assert max(observed) <= metrics.CLIP_CHUNK_PIXELS


@given(
    # The transposed extreme: tall and narrow, the case a row-only bound
    # would already have handled correctly (security's report: "the
    # transposed case is fine") — swept anyway so a future refactor that
    # accidentally couples the two axes cannot regress this direction either.
    height=st.integers(min_value=1, max_value=3_000_000),
    width=st.integers(min_value=1, max_value=5),
)
@settings(max_examples=40, deadline=None)
def test_clipping_pass_never_exceeds_the_bounded_buffer_tall(height, width):
    observed = _observed_pixel_counts_for_clipping_pass(height, width)
    assert observed
    assert max(observed) <= metrics.CLIP_CHUNK_PIXELS


# ---------------------------------------------------------------------------
# Clipping census exactness — bounding memory must never cost accuracy, for
# ANY shape, not just the two hand-picked boundary-straddle fixtures.
# ---------------------------------------------------------------------------


@given(
    height=st.integers(min_value=1, max_value=50),
    width=st.integers(min_value=1, max_value=50),
    blown_count=st.integers(min_value=0, max_value=50),
)
@settings(max_examples=100, deadline=None)
def test_clipping_census_is_exact_for_arbitrary_small_frames(height, width, blown_count):
    import numpy as np

    rgb = np.full((height, width, 3), 118, dtype=np.uint8)
    total = height * width
    n = min(blown_count, total)
    # Scatter n fully-blown pixels across the frame (row-major), so the
    # count is independent of _clipping_percentages' internal chunk walk.
    flat = rgb.reshape(-1, 3)
    flat[:n] = 255

    result = metrics._clipping_percentages(rgb)
    expected_pct = 100.0 * n / total if total else 0.0
    assert result[0] == pytest_approx(expected_pct)


def pytest_approx(value, abs_tol=1e-9):
    import pytest

    return pytest.approx(value, abs=abs_tol)


# ---------------------------------------------------------------------------
# wb_confidence bounds (feature-5, plan.md D6 / AC4) — swept over generated
# frames rather than the hand-picked canonical-scene examples in
# tests/test_metrics.py, so a shape nobody thought to hand-pick (a 1x1
# frame, an all-identical-channel frame, an extreme aspect ratio) can't
# silently produce a value outside [0, 1].
# ---------------------------------------------------------------------------


@given(
    rgb=arrays(
        dtype=np.uint8,
        shape=st.tuples(
            st.integers(min_value=1, max_value=24),
            st.integers(min_value=1, max_value=24),
            st.just(3),
        ),
    )
)
@settings(max_examples=150, deadline=None)
def test_wb_confidence_always_in_unit_range(rgb):
    """AC4 (property half): wb_confidence, neutral_pixel_pct, and
    scene_saturation stay finite and within their documented ranges for ANY
    legal RGB frame — including every degenerate all-black/all-white/
    single-pixel/uniform shape the three-rung ladder must resolve through
    cleanly without ever dividing by a true zero."""
    luma = metrics._compute_luma(rgb)
    white_balance = metrics._compute_white_balance(rgb, luma)

    assert np.isfinite(white_balance["wb_confidence"])
    assert 0.0 <= white_balance["wb_confidence"] <= 1.0
    assert np.isfinite(white_balance["neutral_pixel_pct"])
    assert 0.0 <= white_balance["neutral_pixel_pct"] <= 100.0
    assert np.isfinite(white_balance["scene_saturation"])
    assert 0.0 <= white_balance["scene_saturation"] <= 1.0


# ---------------------------------------------------------------------------
# Luma percentile monotonicity (feature-5, plan.md D7 / AC5) — swept over
# generated frames rather than the hand-picked fixtures in
# tests/test_metrics.py, so an off-by-one in the shared percentile call's
# index order can't hide behind a small set of examples that happen to pass.
# ---------------------------------------------------------------------------


@given(
    rgb=arrays(
        dtype=np.uint8,
        shape=st.tuples(
            st.integers(min_value=1, max_value=24),
            st.integers(min_value=1, max_value=24),
            st.just(3),
        ),
    )
)
@settings(max_examples=150, deadline=None)
def test_luma_percentiles_always_monotone_and_in_unit_range(rgb):
    """AC5 (property half): luma_p5 <= luma_p50 <= luma_p95, all finite and
    on the 0..1 scale, for ANY legal RGB frame — including 1x1 frames and
    every all-identical-channel degenerate shape."""
    result = metrics.compute_metrics(rgb)

    assert np.isfinite(result.luma_p5)
    assert np.isfinite(result.luma_p50)
    assert np.isfinite(result.luma_p95)
    assert 0.0 <= result.luma_p5 <= result.luma_p50 <= result.luma_p95 <= 1.0
