"""The four ported metric computations — exposure, contrast, white balance,
sharpness — over a decoded/downscaled RGB array (app/services/decode.py's
output). This is the only module in the request path that inspects pixel
values; its output (plain numbers) is the only thing that ever leaves the
device toward Claude (app/services/recipe.py).

Q1 DEVIATION NOTE (plan.md Open Questions — required by AC10): the reference
implementation this feature ports from (photography-editor-guide) could not
be retrieved in this environment (no WebFetch/clone access; not surfaced by
search). The formulas below are the standard, well-known proxy measures the
reference is understood to implement, not reconciled against its exact
source. Specifically **not verified against the reference**:

- The mid-gray exposure target (``MID_GRAY_TARGET_255 = 118``, ~18% gray,
  sRGB-encoded) — a conventional photographic default, not a value read from
  the reference.
- The highlight/shadow clip thresholds (``L >= 250`` / ``L <= 5``) — a
  conventional near-saturation band, not a value read from the reference.
- The sharpness normalization (Laplacian variance divided by the image's
  long edge in pixels) — a reasonable size-normalization choice so the same
  physical detail doesn't score differently across different downscaled
  aspect ratios, not a formula read from the reference.
- The white-balance CCT hint is explicitly labeled **approximate**: without
  true CIE xy chromaticity coordinates (which this pipeline never computes —
  only gray-world RGB channel ratios), an exact correlated-color-temperature
  calculation (e.g. McCamy's formula) is not possible. The hint below is a
  simple linear heuristic over the red/blue-vs-green ratios, not a
  colorimetric CCT.

``tests/test_metrics.py`` therefore asserts **behavioral** properties
(relative ordering — sharp beats blurred; sign — warm casts read positive,
cool casts negative; bounds — every value stays finite and in its documented
range) rather than pinning to exact reference-implementation output. Any
future reconciliation against the real reference source should update this
note with what changed.
"""

from dataclasses import dataclass

import numpy as np

# --- Exposure -----------------------------------------------------------
# ~18% gray, sRGB-encoded (see Q1 deviation note above).
MID_GRAY_TARGET_255 = 118.0
HIGHLIGHT_CLIP_THRESHOLD = 250
SHADOW_CLIP_THRESHOLD = 5
# ev_offset is a *suggested* stops adjustment; clamp it to a photographically
# sane range so a near-zero mean_luma never produces an unbounded log2 blowup.
EV_OFFSET_BOUND = 6.0

# --- White balance --------------------------------------------------------
# A simple linear heuristic around daylight (6500K) — approximate by design;
# see the Q1 deviation note above. Clamped to a plausible photographic range.
CCT_DAYLIGHT_BASELINE_KELVIN = 6500.0
CCT_HEURISTIC_SCALE = 4000.0
CCT_MIN_KELVIN = 1000.0
CCT_MAX_KELVIN = 15000.0

# --- Sharpness --------------------------------------------------------
# Discrete 4-neighbor Laplacian kernel weights, applied via array slicing
# (no scipy/cv2 dependency — numpy is the only pinned math dependency).
_LAPLACIAN_CENTER_WEIGHT = 4

_EPSILON = 1e-6  # guards every division below against a true zero denominator


@dataclass(frozen=True)
class ImageMetrics:
    """The four objective, locally-computed metrics for one analyzed photo.

    Every field is a plain finite number — this is the exact shape that
    crosses the outbound boundary to Claude (app/services/recipe.py); no
    pixel data is ever included.
    """

    # Exposure
    mean_luma: float
    ev_offset: float
    clipped_highlights_pct: float
    clipped_shadows_pct: float
    # Contrast
    global_contrast: float
    dynamic_range: float
    # White balance
    r_g_ratio: float
    b_g_ratio: float
    warm_cool: float
    tint_gm: float
    cct_hint_kelvin: float
    # Sharpness
    lap_var: float
    sharpness_index: float


def compute_metrics(rgb: np.ndarray) -> ImageMetrics:
    """Compute all four metrics from a decoded RGB array in a single pass.

    The luma array is computed once here and threaded into each metric
    group — the plan's "computed once" mandate (metrics are never re-run
    per vibe; each vibe re-voices this one computation).
    """
    luma = _compute_luma(rgb)
    exposure = _compute_exposure(luma)
    contrast = _compute_contrast(luma)
    white_balance = _compute_white_balance(rgb, luma)
    sharpness = _compute_sharpness(luma)
    return ImageMetrics(**exposure, **contrast, **white_balance, **sharpness)


def _compute_luma(rgb: np.ndarray) -> np.ndarray:
    """Rec. 709 luma L = 0.2126R + 0.7152G + 0.0722B, as float64 in 0..255."""
    red, green, blue = (rgb[..., channel].astype(np.float64) for channel in range(3))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _compute_exposure(luma: np.ndarray) -> dict:
    """Mean brightness, a suggested exposure-stops offset toward mid-gray,
    and the highlight/shadow clipping percentages."""
    mean_luma_255 = float(luma.mean())
    ev_offset = np.log2(MID_GRAY_TARGET_255 / max(mean_luma_255, _EPSILON))
    ev_offset = float(np.clip(ev_offset, -EV_OFFSET_BOUND, EV_OFFSET_BOUND))
    total_pixels = luma.size
    clipped_highlights_pct = float(
        100.0 * np.count_nonzero(luma >= HIGHLIGHT_CLIP_THRESHOLD) / total_pixels
    )
    clipped_shadows_pct = float(
        100.0 * np.count_nonzero(luma <= SHADOW_CLIP_THRESHOLD) / total_pixels
    )
    return {
        "mean_luma": mean_luma_255 / 255.0,
        "ev_offset": ev_offset,
        "clipped_highlights_pct": clipped_highlights_pct,
        "clipped_shadows_pct": clipped_shadows_pct,
    }


def _compute_contrast(luma: np.ndarray) -> dict:
    """Global (std-based) contrast and outlier-robust dynamic range (p1..p99)."""
    global_contrast = float(luma.std() / 255.0)
    low_percentile, high_percentile = np.percentile(luma, [1, 99])
    dynamic_range = float((high_percentile - low_percentile) / 255.0)
    return {"global_contrast": global_contrast, "dynamic_range": dynamic_range}


def _compute_white_balance(rgb: np.ndarray, luma: np.ndarray) -> dict:
    """Gray-world channel ratios over non-clipped pixels, the warm/cool and
    green/magenta tint axes, and an approximate CCT hint (see the Q1
    deviation note above — this is a heuristic, not a colorimetric CCT)."""
    non_clipped_mask = (luma > SHADOW_CLIP_THRESHOLD) & (luma < HIGHLIGHT_CLIP_THRESHOLD)
    # Gray-world assumes a representative pixel population; fall back to the
    # full frame if clipping left nothing usable (e.g. a pure white/black fixture).
    sample_mask = non_clipped_mask if non_clipped_mask.any() else np.ones_like(luma, dtype=bool)

    red_mean = float(rgb[..., 0][sample_mask].astype(np.float64).mean())
    green_mean = float(rgb[..., 1][sample_mask].astype(np.float64).mean())
    blue_mean = float(rgb[..., 2][sample_mask].astype(np.float64).mean())

    r_g_ratio = red_mean / max(green_mean, _EPSILON)
    b_g_ratio = blue_mean / max(green_mean, _EPSILON)
    warm_cool = r_g_ratio - b_g_ratio
    tint_gm = green_mean - (red_mean + blue_mean) / 2.0

    cct_hint_kelvin = CCT_DAYLIGHT_BASELINE_KELVIN + (b_g_ratio - r_g_ratio) * CCT_HEURISTIC_SCALE
    cct_hint_kelvin = float(np.clip(cct_hint_kelvin, CCT_MIN_KELVIN, CCT_MAX_KELVIN))

    return {
        "r_g_ratio": r_g_ratio,
        "b_g_ratio": b_g_ratio,
        "warm_cool": warm_cool,
        "tint_gm": tint_gm,
        "cct_hint_kelvin": cct_hint_kelvin,
    }


def _compute_sharpness(luma: np.ndarray) -> dict:
    """Variance of the Laplacian of luma (the classic focus measure) plus a
    size-normalized index so the same physical detail reads consistently
    across different downscaled aspect ratios."""
    laplacian = _laplacian(luma)
    lap_var = float(laplacian.var())
    long_edge_px = max(luma.shape[0], luma.shape[1])
    sharpness_index = lap_var / max(long_edge_px, 1)
    return {"lap_var": lap_var, "sharpness_index": sharpness_index}


def _laplacian(luma: np.ndarray) -> np.ndarray:
    """Discrete 4-neighbor Laplacian via edge-replicated padding + slicing —
    equivalent to convolving with [[0,1,0],[1,-4,1],[0,1,0]], with no
    scipy/cv2 dependency (numpy is the only pinned math dependency)."""
    padded = np.pad(luma, pad_width=1, mode="edge")
    return (
        padded[:-2, 1:-1]
        + padded[2:, 1:-1]
        + padded[1:-1, :-2]
        + padded[1:-1, 2:]
        - _LAPLACIAN_CENTER_WEIGHT * padded[1:-1, 1:-1]
    )
