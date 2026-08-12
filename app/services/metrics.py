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
- The white-balance CCT hint is explicitly labeled **approximate**: without
  true CIE xy chromaticity coordinates (which this pipeline never computes —
  only gray-world RGB channel ratios), an exact correlated-color-temperature
  calculation (e.g. McCamy's formula) is not possible. The hint below is a
  simple linear heuristic over the red/blue-vs-green ratios, not a
  colorimetric CCT — unchanged by Part 3, and just as approximate as it
  always was; the full-resolution work below does not touch it.

PART 3 DEVIATION NOTE (plan.md Decision B — required by AC25): the
full-resolution sharpness/clipping pass this feature adds (below) is its own
set of deliberate, disclosed sampling choices — a bounded approximation
scheme, not a reconciliation against the reference implementation either:

- **Sharpness is SAMPLED, not exhaustive.** ``compute_full_res_metrics``
  examines a deduplicated grid of at most 3x3 = 9 full-resolution
  ``SHARPNESS_TILE_PX = 512`` px tiles (corners, edge midpoints, centre via
  ``_tile_bounds``) — never the whole frame. This is a deliberate,
  constant-memory tradeoff (AC18's DoS mitigation), not a claim that every
  pixel was inspected.
- **The tiles combine by MAX, not mean.** ``max`` answers "is anything in
  this frame sharp" — a photographer's "did I hit focus" is a property of
  the subject, not the frame average; a tack-sharp eye against a soft
  background should not read as soft. Accepted tradeoff, disclosed rather
  than hidden: ``max`` is the most outlier-sensitive combiner available —
  one tile containing a specular edge or high-ISO noise can read sharp on a
  genuinely missed-focus shot. A percentile combiner (p90) is the documented
  refinement path, not attempted here.
- **Clipping is an EXACT whole-frame census, not sampled** — unlike
  sharpness. ``_clipping_percentages`` accumulates over
  ``CLIP_CHUNK_PIXELS``-bounded row bands purely to keep memory bounded;
  every pixel is still counted, so no spatial sampling trades one
  systematic undercount (downscale averaging) for another (missed regions).
- **``sharpness_index`` is RETIRED, not redefined** (plan.md Decision B,
  AC23): once the sharpness pass moved to fixed 512 px tiles, the
  size-normalization divisor that field used to apply became functionally constant
  across nearly every real upload, so the field had become a pure rescale of
  ``lap_var`` presented to Claude as if it were a second, independent
  measurement — the exact "confident prose that doesn't mean what its name
  says" defect this feature exists to fix elsewhere. Retiring it removes a
  claim; inventing a new normalization would only add one.
- **The prompt's clipping precision has a disclosed floor.**
  ``app/services/recipe.py``'s ``%.1f`` formatting means any true clipping
  percentage below 0.05% (about 12,000 pixels on a 24 MP frame) renders as
  ``0.0%`` regardless of how precisely the full-resolution census measured
  it. Left unchanged this run — widening that precision is its own
  prompt-shape change with no evidence yet that it matters — but named here
  rather than silently inherited.

FEATURE-5 DEVIATION NOTE (plan.md D6/D7): the white-balance sample ladder and
the luma percentiles are, like Part 3 above, disclosed engineering choices —
not values reconciled against any reference implementation, because this
feature's whole thesis is that the app should say what it does and doesn't
know rather than guess more precisely:

- **``NEUTRAL_SATURATION_MAX = 0.25`` is a TUNED constant, not a derived
  one.** It has to sit between two populations that both exist in real
  photos: genuinely-neutral surfaces under a mild real color cast (a white
  wall at ~4000K reads chroma ``S`` in roughly 0.15-0.25) and the vividly
  colored subjects this feature exists to exclude from the gray-world sample
  (foliage, brick, sky, sunset — typically ``S`` well above 0.4). 0.25 was
  chosen to sit between them; it was not fit to a labeled dataset, and a
  future revisit with real product feedback is the documented path if it
  proves wrong in either direction.
- **``wb_confidence`` measures how well a scene supports gray-world's
  assumption, not whether a color cast is present.** This is easy to misread
  and worth stating precisely: a strongly-cast but otherwise genuinely
  neutral scene (a gray chart under tungsten) gets a LOWISH confidence even
  though its reported ``warm_cool`` value is correct, because the cast
  itself is what pushed the scene's pixels past the neutrality threshold —
  the metric cannot distinguish "the light is doing this" from "nothing
  neutral survived to check against". The accepted tradeoff: the letter
  hedges on an image where it technically need not, rather than speaking
  confidently on an image where — from pixel data alone — it cannot actually
  tell whether the color came from the subject or the light. Hedging when
  right costs a little warmth in the letter's voice; not hedging when wrong
  costs the user a wrong instruction on their own photo.
- **The two confidence terms are a deliberate design, not an
  approximation of one "true" formula.** A single population-based term
  (`how much of the frame qualified as neutral`) collapses two different
  situations to the same near-zero score: a uniformly saturated scene (where
  gray-world's assumption is genuinely violated) and a strongly-cast neutral
  scene (where the assumption holds, but the cast itself hid the evidence).
  The second, saturation-based term is what separates them, and the two are
  combined with equal weight (``0.5``/``0.5``) — not tuned per se, but a
  reasoned starting point standing in for the reference this feature has no
  access to, same as MID_GRAY_TARGET_255 above always was.
- **`ev_offset` is UNCHANGED, on purpose — this is the one place this
  feature explicitly did NOT touch a formula.** The luma percentiles
  (`luma_p5`/`p50`/`p95`) are added alongside it as more information, not a
  replacement or a recalibration; requirements.md is explicit that nothing
  about `ev_offset`'s meaning shifts. The reframing (weigh `ev_offset`
  against the percentiles and the clipping percentages before writing a
  brightness instruction) lives entirely in `app/services/recipe.py`'s
  `SYSTEM_PROMPT`, never as a change to this module's math.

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

# --- White balance: sample ladder + confidence (feature-5, plan.md D6) ----
# Rung 1 restricts the gray-world sample to pixels that are BOTH non-clipped
# and low-saturation ("neutral-ish"), so a strongly-colored SUBJECT (not the
# light) can no longer skew the estimate. A genuine illuminant cast RAISES
# the saturation of neutral surfaces (a gray chart under tungsten reads
# S ~= 0.5, well above this threshold), so on a genuinely cast scene nothing
# qualifies here and the ladder falls through to rung 2 — the SAME formula
# this module used before this feature — which is what keeps "no false
# negatives" true: the restriction is a no-op precisely where the old
# behavior was already right. 0.25 is a TUNED constant (not derived from a
# colorimetric model — see the feature-5 deviation note below), chosen to
# sit between genuinely-neutral surfaces under a mild real cast (S ~= 0.15
# -0.25) and the vivid subjects this feature exists to exclude (S >~ 0.4).
NEUTRAL_SATURATION_MAX = 0.25
# A gray-world estimate from a dozen surviving pixels is noise, not signal —
# this floor pushes that case down to rung 2, where the estimate is at
# least statistically stable even if biased (a known bias beats an unknown
# variance). "0.1% of the frame" scales the floor up for large images
# without ever letting it drop below a fixed minimum sample size.
MIN_NEUTRAL_PIXELS_FLOOR = 64
MIN_NEUTRAL_PIXELS_FRACTION = 0.001  # 0.1% of the frame

# wb_confidence's two terms (plan.md D6 "The confidence signal"). Both
# constants are FRACTIONS on the same 0..1 scale `neutral_fraction`/
# `scene_saturation` already use internally —
# NEUTRAL_FRACTION_FULL_CONFIDENCE = 0.10 means "10% of the frame read as
# near-neutral", never the bare number 10 (plan.md's revision-notes scale
# convention, added after an audit flag on exactly this ambiguity).
NEUTRAL_FRACTION_FULL_CONFIDENCE = 0.10
SCENE_SATURATION_CEILING = 0.60

# Single-sourced here, not duplicated as a literal in recipe.py's
# SYSTEM_PROMPT text (plan.md D8): the threshold is a property of THIS
# confidence scale, so it lives with the scale's own definition — recipe.py
# interpolates this constant into the prompt rather than repeating the
# number, so the two can never silently drift apart.
WB_CONFIDENCE_HEDGE_THRESHOLD = 0.4

# --- Sharpness --------------------------------------------------------
# Discrete 4-neighbor Laplacian kernel weights, applied via array slicing
# (no scipy/cv2 dependency — numpy is the only pinned math dependency).
_LAPLACIAN_CENTER_WEIGHT = 4

# --- Full-resolution pass (plan.md Part 3) ---------------------------------
# Peak memory for the full-res sharpness/clipping pass must be a CONSTANT,
# independent of source image size — the naive alternative (a full-frame
# Laplacian at MAX_IMAGE_PIXELS) is a multi-GB single-process allocation on a
# route any signed-in user can reach (STRIDE Denial of Service, threat D1).
# A 3x3 grid of 512px tiles bounds the sharpness pass; CLIP_CHUNK_PIXELS-sized
# blocks (bounded on BOTH axes, so an extreme aspect ratio cannot defeat it)
# bound the clipping census. See compute_full_res_metrics below.
SHARPNESS_TILE_PX = 512
SHARPNESS_TILE_GRID = 3  # 3x3: fractions 0 / 0.5 / 1.0 along each axis
CLIP_CHUNK_PIXELS = 1_000_000

_EPSILON = 1e-6  # guards every division below against a true zero denominator


@dataclass(frozen=True)
class ImageMetrics:
    """The four objective, locally-computed metrics for one analyzed photo —
    exactly the 12 fields sent to Claude (plan.md Decision B: `sharpness_index`
    retired — see `compute_full_res_metrics`'s docstring for why).

    Every field is a plain finite number — this is the exact shape that
    crosses the outbound boundary to Claude (app/services/recipe.py); no
    pixel data is ever included.
    """

    # Exposure
    mean_luma: float
    ev_offset: float
    clipped_highlights_pct: float
    clipped_shadows_pct: float
    # Exposure — luma distribution (feature-5, plan.md D7)
    luma_p5: float
    luma_p50: float
    luma_p95: float
    # Contrast
    global_contrast: float
    dynamic_range: float
    # White balance
    r_g_ratio: float
    b_g_ratio: float
    warm_cool: float
    tint_gm: float
    cct_hint_kelvin: float
    # White balance — the sample-ladder confidence signal (feature-5, D6)
    neutral_pixel_pct: float
    scene_saturation: float
    wb_confidence: float
    # Sharpness
    lap_var: float


@dataclass(frozen=True)
class FullResMetrics:
    """The three measurements that MUST run on full-resolution pixels rather
    than the downscaled array (plan.md Part 3 / Decision B) — downscaling
    destroys exactly the signal both depend on: high-frequency detail for
    ``lap_var``, and small blown speculars for the clipping percentages.

    Produced by ``compute_full_res_metrics`` under a constant, source-size
    -independent memory bound (AC18) — never a full-frame Laplacian.
    """

    lap_var: float
    clipped_highlights_pct: float
    clipped_shadows_pct: float


def compute_metrics(rgb: np.ndarray, full_res: FullResMetrics | None = None) -> ImageMetrics:
    """Compute all metrics from a decoded RGB array in a single pass.

    The luma array is computed once here and threaded into each metric
    group — the plan's "computed once" mandate (metrics are never re-run
    per vibe; each vibe re-voices this one computation).

    ``full_res`` carries the sharpness/clipping figures measured on
    full-resolution pixels before any downscale (plan.md Part 3). When
    omitted, it is derived from `rgb` itself via ``compute_full_res_metrics``
    — there is exactly one formula, never a second fallback definition — which
    is also what keeps every pre-Part-3 test fixture (passed directly, never
    downscaled) behaviorally identical to today's output.
    """
    luma = _compute_luma(rgb)
    if full_res is None:
        full_res = compute_full_res_metrics(rgb)
    percentiles = _luma_percentiles(luma)
    exposure_levels = _compute_exposure_levels(luma, percentiles)
    contrast = _compute_contrast(luma, percentiles)
    white_balance = _compute_white_balance(rgb, luma)
    return ImageMetrics(
        **exposure_levels,
        clipped_highlights_pct=full_res.clipped_highlights_pct,
        clipped_shadows_pct=full_res.clipped_shadows_pct,
        **contrast,
        **white_balance,
        lap_var=full_res.lap_var,
    )


def _compute_luma(rgb: np.ndarray) -> np.ndarray:
    """Rec. 709 luma L = 0.2126R + 0.7152G + 0.0722B, as float64 in 0..255."""
    red, green, blue = (rgb[..., channel].astype(np.float64) for channel in range(3))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _luma_percentiles(luma: np.ndarray) -> dict:
    """The five luma percentiles exposure and contrast both need, from ONE
    shared ``np.percentile`` call (plan.md D7) — one sort of the luma array
    instead of two. p1/p99 back ``dynamic_range``'s outlier-robust bound
    (unchanged); p5/p50/p95 are new (feature-5): three numbers that answer
    "is there clean shadow/highlight detail, or is it crushed/blown" —
    deliberately not the p1/p99 pair, which is an outlier-robustness bound,
    not a distribution description (plan.md D7's "Why p5/p50/p95
    specifically")."""
    p1, p5, p50, p95, p99 = np.percentile(luma, [1, 5, 50, 95, 99])
    return {
        "p1": float(p1),
        "p5": float(p5),
        "p50": float(p50),
        "p95": float(p95),
        "p99": float(p99),
    }


def _compute_exposure_levels(luma: np.ndarray, percentiles: dict) -> dict:
    """Mean brightness, a suggested exposure-stops offset toward mid-gray,
    and the luma distribution's p5/p50/p95 (feature-5, plan.md D7).

    ``ev_offset`` keeps its EXACT pre-feature definition and clamp —
    requirements.md is explicit that nothing downstream shifts on this
    point. The percentiles are added ALONGSIDE it, not as a replacement:
    they let a deliberately low-key frame with clean shadow detail (p5 well
    above the floor) read differently from a genuinely crushed one (p5 at
    the floor), a distinction `ev_offset` alone cannot make. The
    reframing — teaching the model to weigh `ev_offset` against these
    percentiles — happens in the SYSTEM_PROMPT (plan.md D8), never here.

    The clipping percentages used to live here too, computed from the same
    (downscaled) luma array. Part 3 moves them to ``compute_full_res_metrics``
    — downscaling systematically undercounts small blown speculars, so they
    now come from full-resolution pixels instead (plan.md Part 3 / AC17).
    """
    mean_luma_255 = float(luma.mean())
    ev_offset = np.log2(MID_GRAY_TARGET_255 / max(mean_luma_255, _EPSILON))
    ev_offset = float(np.clip(ev_offset, -EV_OFFSET_BOUND, EV_OFFSET_BOUND))
    return {
        "mean_luma": mean_luma_255 / 255.0,
        "ev_offset": ev_offset,
        "luma_p5": percentiles["p5"] / 255.0,
        "luma_p50": percentiles["p50"] / 255.0,
        "luma_p95": percentiles["p95"] / 255.0,
    }


def _compute_contrast(luma: np.ndarray, percentiles: dict) -> dict:
    """Global (std-based) contrast and outlier-robust dynamic range (p1..p99),
    the p1/p99 bound now threaded from the shared `_luma_percentiles` call
    (feature-5, plan.md D7) rather than a second `np.percentile` call."""
    global_contrast = float(luma.std() / 255.0)
    dynamic_range = float((percentiles["p99"] - percentiles["p1"]) / 255.0)
    return {"global_contrast": global_contrast, "dynamic_range": dynamic_range}


def _pixel_saturation(rgb: np.ndarray) -> np.ndarray:
    """Per-pixel HSV-style chroma ratio S = (max-min) / max(max, eps) — the
    cheapest per-pixel "how far from gray, brightness-normalized" measure
    (plan.md D6): two numpy reductions over channels already in hand, no
    colorspace conversion and no new memory regime. S is always in [0, 1]:
    max-min can never exceed max, and a true-black pixel (max == 0) reads
    S == 0 via the epsilon-guarded denominator rather than dividing by zero.
    """
    channel_max = rgb.astype(np.float64).max(axis=-1)
    channel_min = rgb.astype(np.float64).min(axis=-1)
    return (channel_max - channel_min) / np.maximum(channel_max, _EPSILON)


def _compute_white_balance(rgb: np.ndarray, luma: np.ndarray) -> dict:
    """Gray-world channel ratios over a three-rung sample ladder (plan.md
    D6), the warm/cool and green/magenta tint axes, an approximate CCT hint
    (see the Q1 deviation note above — a heuristic, not a colorimetric
    CCT), and `wb_confidence` — a signal for how well THIS scene supports
    gray-world's assumption, not whether a cast exists.

    The ladder: (1) non-clipped AND low-saturation ("neutral-ish"), used
    only if the qualifying population clears MIN_NEUTRAL_PIXELS; else
    (2) non-clipped — the SAME mask and formula this module used before
    this feature, so a genuine cast on a neutral scene (nothing in it
    qualifies as low-saturation — see NEUTRAL_SATURATION_MAX's docstring)
    lands here with today's unchanged sign and magnitude, never a false
    negative; else (3) the full frame — today's pre-existing fallback for a
    pure white/black fixture where nothing is non-clipped at all.
    """
    non_clipped_mask = (luma > SHADOW_CLIP_THRESHOLD) & (luma < HIGHLIGHT_CLIP_THRESHOLD)
    saturation = _pixel_saturation(rgb)

    total_pixel_count = luma.size
    minimum_neutral_pixel_count = max(
        MIN_NEUTRAL_PIXELS_FLOOR, round(MIN_NEUTRAL_PIXELS_FRACTION * total_pixel_count)
    )
    neutral_mask = non_clipped_mask & (saturation <= NEUTRAL_SATURATION_MAX)
    qualifying_pixel_count = int(np.count_nonzero(neutral_mask))

    if qualifying_pixel_count >= minimum_neutral_pixel_count:
        sample_mask = neutral_mask  # rung 1
    elif non_clipped_mask.any():
        sample_mask = non_clipped_mask  # rung 2 — unchanged pre-feature formula
    else:
        sample_mask = np.ones_like(luma, dtype=bool)  # rung 3 — unchanged pre-feature fallback

    red_mean = float(rgb[..., 0][sample_mask].astype(np.float64).mean())
    green_mean = float(rgb[..., 1][sample_mask].astype(np.float64).mean())
    blue_mean = float(rgb[..., 2][sample_mask].astype(np.float64).mean())

    r_g_ratio = red_mean / max(green_mean, _EPSILON)
    b_g_ratio = blue_mean / max(green_mean, _EPSILON)
    warm_cool = r_g_ratio - b_g_ratio
    tint_gm = green_mean - (red_mean + blue_mean) / 2.0

    cct_hint_kelvin = CCT_DAYLIGHT_BASELINE_KELVIN + (b_g_ratio - r_g_ratio) * CCT_HEURISTIC_SCALE
    cct_hint_kelvin = float(np.clip(cct_hint_kelvin, CCT_MIN_KELVIN, CCT_MAX_KELVIN))

    # neutral_fraction (0..1, internal) vs. neutral_pixel_pct (0..100,
    # emitted) — the plan's explicit scale convention. neutral_pixel_pct
    # reports the TRUE qualifying fraction regardless of which rung the
    # ladder ultimately took (AC3's "still reports the true (small)
    # percentage" degenerate case).
    neutral_fraction = qualifying_pixel_count / max(total_pixel_count, 1)
    neutral_pixel_pct = 100.0 * neutral_fraction

    # scene_saturation is the mean S over the SAME population non_clipped
    # gray-world sampling already trusts (falling back to the full frame
    # only when nothing is non-clipped at all) — not the rung-1 population,
    # which would trivially read near zero by construction.
    saturation_population_mask = (
        non_clipped_mask if non_clipped_mask.any() else np.ones_like(luma, dtype=bool)
    )
    scene_saturation = float(saturation[saturation_population_mask].mean())

    population_term = float(
        np.clip(neutral_fraction / NEUTRAL_FRACTION_FULL_CONFIDENCE, 0.0, 1.0)
    )
    saturation_term = float(
        np.clip(
            (SCENE_SATURATION_CEILING - scene_saturation) / SCENE_SATURATION_CEILING, 0.0, 1.0
        )
    )
    wb_confidence = float(np.clip(0.5 * population_term + 0.5 * saturation_term, 0.0, 1.0))

    return {
        "r_g_ratio": r_g_ratio,
        "b_g_ratio": b_g_ratio,
        "warm_cool": warm_cool,
        "tint_gm": tint_gm,
        "cct_hint_kelvin": cct_hint_kelvin,
        "neutral_pixel_pct": neutral_pixel_pct,
        "scene_saturation": scene_saturation,
        "wb_confidence": wb_confidence,
    }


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


# --- Full-resolution pass (plan.md Part 3) ---------------------------------


def compute_full_res_metrics(rgb: np.ndarray) -> FullResMetrics:
    """Measure sharpness and highlight/shadow clipping on full-resolution
    pixels, under a memory bound that is a CONSTANT independent of source
    image size (AC18) — never a full-frame Laplacian or a single materialized
    full-frame luma array.

    Two deliberately different sampling schemes, because the two metrics are
    different kinds of measurement (plan.md Part 3):

    - Sharpness is a frequency-band property: any full-res region preserves
      it, so a fixed grid of tiles is sound — see ``_max_tile_lap_var``.
    - Clipping is a whole-frame census, not a frequency property: sampling it
      spatially would trade one systematic undercount (downscale averaging)
      for another (missed regions) — see ``_clipping_percentages``, which is
      exact, just chunked to bound memory.
    """
    lap_var = _max_tile_lap_var(rgb)
    clipped_highlights_pct, clipped_shadows_pct = _clipping_percentages(rgb)
    return FullResMetrics(
        lap_var=lap_var,
        clipped_highlights_pct=clipped_highlights_pct,
        clipped_shadows_pct=clipped_shadows_pct,
    )


def _tile_bounds(
    height: int, width: int, tile_px: int = SHARPNESS_TILE_PX, grid: int = SHARPNESS_TILE_GRID
) -> list[tuple[int, int, int, int]]:
    """Return a deduplicated grid of ``(top, left, tile_height, tile_width)``
    crops at fractions 0 / 0.5 / 1.0 along each axis (corners, edges, centre),
    each tile clamped to ``min(tile_px, dim)`` so an image smaller than one
    tile collapses to a single whole-image tile instead of nine duplicates.
    """
    tile_height = min(tile_px, height)
    tile_width = min(tile_px, width)
    row_starts = _axis_tile_starts(height, tile_height, grid)
    col_starts = _axis_tile_starts(width, tile_width, grid)
    unique_positions = {(top, left) for top in row_starts for left in col_starts}
    return sorted((top, left, tile_height, tile_width) for top, left in unique_positions)


def _axis_tile_starts(dimension: int, tile_dimension: int, grid: int) -> list[int]:
    """The set of tile start offsets along one axis: fractions 0/0.5/.../1.0
    of the available slack, deduplicated so a degenerate axis (where the
    tile already fills the dimension) yields exactly one start."""
    available_slack = max(dimension - tile_dimension, 0)
    fractions = [step / (grid - 1) for step in range(grid)] if grid > 1 else [0.0]
    return sorted({round(fraction * available_slack) for fraction in fractions})


def _max_tile_lap_var(rgb: np.ndarray) -> float:
    """Laplacian variance of luma, maxed across a bounded grid of
    full-resolution tiles.

    ``max`` (not ``mean``) is the deliberate combiner: it answers "is
    anything in this frame sharp", which is what a photographer means by
    "did I hit focus" — focus is a property of the subject, not the frame.
    Accepted tradeoff (Q1 note): this is the most outlier-sensitive combiner,
    disclosed as a deliberate, unverified choice.
    """
    height, width = rgb.shape[:2]
    tile_variances = []
    for top, left, tile_height, tile_width in _tile_bounds(height, width):
        tile_rgb = rgb[top : top + tile_height, left : left + tile_width]
        tile_luma = _compute_luma(tile_rgb)
        tile_variances.append(float(_laplacian(tile_luma).var()))
    return max(tile_variances) if tile_variances else 0.0


def _clipping_percentages(rgb: np.ndarray) -> tuple[float, float]:
    """Exact whole-frame highlight/shadow clipping census, accumulated over
    ``CLIP_CHUNK_PIXELS``-bounded blocks so peak allocation never grows
    with source size (AC17/AC18) — the count is exact, only the memory used
    to compute it is bounded. The block is bounded on **both** axes, so the
    bound holds for extreme aspect ratios too (a single row of a very wide
    frame can itself exceed the chunk budget — see below).

    Reuses ``_compute_luma`` (the same Rec. 709 definition the rest of the
    module uses) rather than a cheaper approximation: the clip thresholds are
    defined against that specific luma, and a second definition in this
    module would be a correctness hazard for a two-decimal-percent metric.
    """
    height, width = rgb.shape[:2]
    total_pixels = height * width
    if total_pixels == 0:
        return 0.0, 0.0

    # BOTH axes must be bounded, not just the row count. `rows_per_chunk`
    # floors at 1, so on an extreme-aspect frame (width > CLIP_CHUNK_PIXELS —
    # e.g. a legal 1 x 100,000,000 px upload, a ~57 KB PNG that passes both the
    # 50 MB byte cap and the 100 M pixel cap) a SINGLE row is already larger
    # than the whole chunk budget, and the band's float64 luma copies would
    # scale with the frame — reopening threat D1 the chunking exists to close.
    # Chunking the column axis too makes the block area <= CLIP_CHUNK_PIXELS
    # for every shape: when width <= CLIP_CHUNK_PIXELS, `cols_per_chunk` is
    # >= width, so normal frames take exactly one column band and behave
    # identically to a row-only walk (same buffers, same iteration count).
    rows_per_chunk = max(1, CLIP_CHUNK_PIXELS // max(width, 1))
    cols_per_chunk = max(1, CLIP_CHUNK_PIXELS // rows_per_chunk)
    highlight_pixel_count = 0
    shadow_pixel_count = 0
    for row_start in range(0, height, rows_per_chunk):
        row_end = min(row_start + rows_per_chunk, height)
        for col_start in range(0, width, cols_per_chunk):
            col_end = min(col_start + cols_per_chunk, width)
            band_luma = _compute_luma(rgb[row_start:row_end, col_start:col_end])
            highlight_pixel_count += int(np.count_nonzero(band_luma >= HIGHLIGHT_CLIP_THRESHOLD))
            shadow_pixel_count += int(np.count_nonzero(band_luma <= SHADOW_CLIP_THRESHOLD))

    clipped_highlights_pct = 100.0 * highlight_pixel_count / total_pixels
    clipped_shadows_pct = 100.0 * shadow_pixel_count / total_pixels
    return clipped_highlights_pct, clipped_shadows_pct
