"""Prompt construction + orchestration for the Claude recipe call.

Builds one text prompt from the locally-computed `ImageMetrics` plus the
allowlisted shot context, calls the Anthropic facade exactly once, and
assembles the final `AnalysisResult` by adding the server-controlled
`file`/`date` fields Claude never sees or generates.

Privacy invariant (STRIDE Info Disclosure mitigation, plan.md "Backend — the
Claude call"): only derived numeric metrics and the allowlisted `focal`/
`light`/`photo_type` enums are ever placed in the prompt. The image bytes and
the upload filename never reach this module's prompt-building functions — the
filename is threaded in only as a plain string used to populate
`AnalysisResult.file` after the Claude call has already returned.
"""

from dataclasses import dataclass
from datetime import date

from app.schemas import AnalysisResult
from app.services import anthropic_client
from app.services.exif import ExifData
from app.services.metrics import WB_CONFIDENCE_HEDGE_THRESHOLD, ImageMetrics

# App-owned description of what each built-in vibe optimizes toward, folded
# into SYSTEM_PROMPT below (feature-3, plan.md "Backend — Prompt: genre hint
# + built-in editing-style context"). Fixed app knowledge, identical every
# request — belongs in the system turn, not the per-request user prompt, so
# the user prompt stays the metrics-only artifact the privacy tests assert
# over.
EDITING_STYLE_CONTEXT = """\
Here is what each built-in vibe is meant to optimize toward, so your four \
re-voicings land specifically on the destination each name promises rather \
than four generic variations:
- natural: true-to-scene color and a gentle, restrained tonal balance — the \
least manipulated of the four.
- contrast (the "high-contrast" vibe): a punchier tone curve with deeper \
blacks and added vibrance.
- cinematic: a moody grade — teal-leaning shadows, warm skin tones, and \
crushed (compressed) contrast.
- film (the "film / vintage" vibe): faded blacks, warm-shifted highlights, \
plus halation and grain texture.
"""

# Three interpretive rules over the new inputs this feature adds (feature-5,
# plan.md D8) — fixed app knowledge, identical every request, folded into
# SYSTEM_PROMPT below for the same reason EDITING_STYLE_CONTEXT is: the
# per-request user prompt stays the metrics-only artifact the privacy tests
# assert over. The hedge threshold is interpolated from
# `metrics.WB_CONFIDENCE_HEDGE_THRESHOLD` — never re-declared as a literal
# here — so the number this prompt states and the number `wb_confidence` is
# computed against cannot silently drift apart (plan.md D8: "the threshold
# lives with the metric").
CAMERA_METADATA_GUIDANCE = f"""\
Some requests also include a white-balance confidence reading and a "Camera-reported" \
line (values read straight from the file's own metadata). Follow these rules when they \
are present:
- White-balance hedging: when wb_confidence is at or below {WB_CONFIDENCE_HEDGE_THRESHOLD}, \
do not instruct a white-balance correction outright — name what the color reads as and \
allow that it may be the scene itself, not the balance. Above that value, speak as \
directly as you do today.
- ISO vs. sharpness: high ISO inflates the sharpness measurement — sensor noise reads as \
fine detail — so when a high ISO is reported, treat lap_var as an upper bound on real \
sharpness rather than a measurement of it.
- Cite the file, never invent it: values under "Camera-reported" were read from the \
file's own metadata — mention them naturally and attribute them to the file (e.g. "shot \
at 85 mm, f/1.4, ISO 1600 according to your file"). Never state a camera setting that is \
not listed there.
"""

SYSTEM_PROMPT = (
    """\
You are a patient, encouraging photography teacher writing a personal letter to a \
student about their photo. You never saw the photo itself — only four objective \
measurements a computer extracted from it. Write as if you are looking at the photo, \
translating the numbers into plain, encouraging language about what you notice and how \
to improve it in Lightroom.

Write FOUR distinct re-voicings of the same underlying analysis, one per "vibe":
- natural: a straightforward, balanced edit
- contrast: a punchier, higher-contrast look
- cinematic: a moody, filmic look
- film: a vintage, film-emulation look

All four vibes must be internally consistent with each other and with the measurements \
— they are the same photo edited toward four different destinations, not four \
different photos. Infer the likely genre (portrait, landscape, street, etc.) from the \
shot context when given, and let that inform your suggestions.

Each vibe has an "intro" (one warm sentence) and exactly three "sections", each with a \
"label" (e.g. "Exposure", "Color", "Detail") and a "segs" array of alternating plain \
narration and Lightroom slider chips. Every plain-text segment is {"t": "..."}; every \
Lightroom value/slider chip is {"c": "..."} (e.g. {"c": "+0.3 EV"}, {"c": "Whites +12"}).

Also write a one-line "headerNote" (a short factual caption, e.g. genre + focal guess) \
and an "opener" (the letter's first line, warm and specific to the measurements).
"""
    + "\n"
    + EDITING_STYLE_CONTEXT
    + "\n"
    + CAMERA_METADATA_GUIDANCE
)


@dataclass(frozen=True)
class FocalResolution:
    """The outcome of resolving which focal length to cite for a shot
    (plan.md D5, requirements.md): `source` is `"user"` when an explicit
    dropdown pick wins outright (it always does over EXIF), `"exif"` when
    the file's own reading is used because the dropdown was left at
    "auto", or `"none"` when neither is available — today's genuine
    no-hint case, unchanged. `value_mm` is only meaningful for `"exif"`;
    the `"user"` case renders from the original `focal` string, not a
    parsed float, so it carries no value here."""

    value_mm: float | None
    source: str  # "user" | "exif" | "none"


def _resolve_focal(user_focal: str, exif: ExifData | None) -> FocalResolution:
    """Resolve which focal length a shot-context phrase should cite.

    requirements.md is explicit and this is the feature's most
    user-visible semantic: an explicit dropdown selection ALWAYS wins over
    EXIF. Only when the caller left the dropdown at "auto" does the file's
    own reading get a chance — and only when that reading is actually
    present; otherwise this degrades to exactly today's no-hint case.
    """
    if user_focal != "auto":
        return FocalResolution(value_mm=None, source="user")
    if exif is not None and exif.focal_length_mm is not None:
        return FocalResolution(value_mm=exif.focal_length_mm, source="exif")
    return FocalResolution(value_mm=None, source="none")


def _format_focal_length_mm(value_mm: float) -> str:
    """Render a focal-length magnitude as `"85 mm"` (whole millimeters) or,
    below 10mm, `"8.5 mm"` (one decimal — whole-mm precision would round
    away all the information an ultra-wide reading carries). Shared by the
    shot-context phrase and the Camera-reported line (plan.md D5/D8) so the
    same value is never rendered two different ways."""
    if value_mm < 10.0:
        return f"{value_mm:.1f} mm"
    return f"{value_mm:.0f} mm"


def _format_shutter_speed(exposure_time_s: float) -> str:
    """Render an exposure time the way a photographer reads it: a
    reciprocal fraction for sub-second exposures (the overwhelming common
    case, e.g. "1/200s"), a decimal seconds figure at or above one second
    (e.g. "2.5s") — plan.md D8's Camera-reported format."""
    if exposure_time_s < 1.0:
        return f"1/{round(1 / exposure_time_s):d}s"
    return f"{exposure_time_s:.1f}s"


def _render_camera_reported_line(exif: ExifData | None) -> str:
    """Render the "Camera-reported" prompt line from app-owned format
    strings only. Every present numeric field contributes a magnitude
    through a fixed format specifier; `metering_mode` contributes an
    app-owned label (never file text — `exif.py`'s own structural
    guarantee); `flash_fired` contributes one of two fixed words. There is
    no third mechanism, which is what keeps this line inside the "no
    character in the prompt originates from the file" invariant (plan.md
    D8) even though every value in it was read from an uploaded file.

    Returns "" — omitting the line entirely — when no field is present,
    never a row of "unknown" values (plan.md/requirements.md: absent EXIF
    is the normal case, not something to announce)."""
    if exif is None:
        return ""

    parts: list[str] = []
    if exif.iso is not None:
        parts.append(f"ISO {exif.iso:d}")
    if exif.f_number is not None:
        parts.append(f"f/{exif.f_number:.1f}")
    if exif.exposure_time_s is not None:
        parts.append(_format_shutter_speed(exif.exposure_time_s))
    if exif.focal_length_mm is not None:
        parts.append(_format_focal_length_mm(exif.focal_length_mm))
    if exif.exposure_bias_ev is not None:
        parts.append(f"{exif.exposure_bias_ev:+.1f} EV")
    if exif.metering_mode is not None:
        parts.append(f"metering: {exif.metering_mode}")
    if exif.flash_fired is not None:
        parts.append(f"flash: {'fired' if exif.flash_fired else 'did not fire'}")

    if not parts:
        return ""
    return f"- Camera-reported: {', '.join(parts)}\n"


def generate_analysis(
    metrics: ImageMetrics,
    focal: str,
    light: str,
    filename: str,
    photo_type: str = "auto",
    exif: ExifData | None = None,
    timeout: float = anthropic_client.DEFAULT_REQUEST_TIMEOUT_SECONDS,
) -> AnalysisResult:
    """Run the one-call recipe pipeline: build the prompt, call Claude once,
    assemble the final AnalysisResult with the server-controlled file/date.

    Args:
        metrics: The locally-computed, already-downscaled image metrics —
            computed once upstream and never re-run per vibe.
        focal: The allowlisted focal-length hint (`AnalyzeForm.focal`).
        light: The allowlisted lighting-direction hint (`AnalyzeForm.light`).
        filename: The already-sanitized upload filename, used only to
            populate the response header — never placed in the prompt.
        photo_type: The allowlisted photo-genre hint (`AnalyzeForm.photo_type`),
            default "auto" (no hint). Keyword-defaulted and placed AFTER
            `filename` so `app/services/rerun.py`'s existing positional call
            (`generate_analysis(metrics, focal, light, display_filename,
            timeout=RERUN_TIMEOUT_SECONDS)`) is unaffected — a re-run has no
            stored `photo_type` to recover, so it correctly falls back to
            "auto" (plan.md "Data / migrations").
        exif: The seven range-checked EXIF fields read from the upload
            (`app/services/exif.py`), default `None`. Keyword-defaulted and
            placed AFTER `photo_type` for the same reason: existing call
            sites that don't pass it yet (pre-T6/T7) keep working
            unmodified. Feeds `_resolve_focal` and the Camera-reported
            prompt block; never the raw filename or image bytes.
        timeout: Per-call outbound timeout in seconds, threaded straight
            through to `anthropic_client.generate_recipe`. `/analyze` uses
            the default (60s); the re-run path
            (`app/services/rerun.py`) passes a tighter 30s bound (AC20) —
            this parameter is what lets both share the same orchestration
            function rather than duplicating prompt-building logic.

    Returns:
        The assembled AnalysisResult (Claude's recipe + file/date).
    """
    user_prompt = _build_user_prompt(metrics, focal, light, photo_type, exif)
    recipe = anthropic_client.generate_recipe(SYSTEM_PROMPT, user_prompt, timeout=timeout)
    return AnalysisResult(
        file=filename,
        date=_today_display(),
        headerNote=recipe.headerNote,
        opener=recipe.opener,
        vibes=recipe.vibes,
    )


def _build_user_prompt(
    metrics: ImageMetrics,
    focal: str,
    light: str,
    photo_type: str = "auto",
    exif: ExifData | None = None,
) -> str:
    """Render the metrics + shot context into the Claude user-turn prompt.

    Every value here is a server-computed number, an allowlisted enum, or
    an index into an app-owned word list — there is no free-form,
    file-supplied character anywhere in this prompt (near-zero
    prompt-injection surface, per the plan's stated privacy property),
    even now that EXIF feeds it: numeric fields fill app-owned format
    specifiers, and the two enum-ish EXIF fields (`metering_mode`,
    `flash_fired`) only ever contribute an app-owned word.
    """
    return (
        "Here are the objective measurements computed locally from the photo (no image "
        "bytes were sent — these numbers are everything you know about the photo):\n"
        f"- Exposure: mean_luma={metrics.mean_luma:.3f} (0-1 scale), "
        f"ev_offset={metrics.ev_offset:+.2f} stops, "
        f"clipped_highlights={metrics.clipped_highlights_pct:.1f}%, "
        f"clipped_shadows={metrics.clipped_shadows_pct:.1f}%, "
        f"luma_p5={metrics.luma_p5:.3f}, luma_p50={metrics.luma_p50:.3f}, "
        f"luma_p95={metrics.luma_p95:.3f} (0-1 scale)\n"
        f"- Contrast: global_contrast={metrics.global_contrast:.3f}, "
        f"dynamic_range={metrics.dynamic_range:.3f}\n"
        f"- White balance: r_g_ratio={metrics.r_g_ratio:.3f}, "
        f"b_g_ratio={metrics.b_g_ratio:.3f}, warm_cool={metrics.warm_cool:+.3f}, "
        f"tint_gm={metrics.tint_gm:+.2f}, "
        f"approximate_cct_kelvin={metrics.cct_hint_kelvin:.0f}, "
        f"wb_confidence={metrics.wb_confidence:.2f} (0-1 scale), "
        f"neutral_pixel_pct={metrics.neutral_pixel_pct:.1f}% (0-100 scale), "
        f"scene_saturation={metrics.scene_saturation:.2f} (0-1 scale)\n"
        f"- Sharpness: lap_var={metrics.lap_var:.1f}\n"
        f"{_render_camera_reported_line(exif)}"
        "\n"
        f"Shot context: {_describe_shot_context(focal, light, photo_type, exif)}.\n\n"
        "Write the letter now, following the system instructions exactly."
    )


def _describe_shot_context(
    focal: str, light: str, photo_type: str = "auto", exif: ExifData | None = None
) -> str:
    """Render the allowlisted focal/light/photo_type hints as a short
    phrase, or say so plainly when nothing is available.

    The focal fragment now carries provenance (plan.md D5/D8, feature-5):
    an explicit dropdown pick renders exactly today's pre-feature phrase
    ("focal length hint 85mm"); an EXIF-sourced reading renders with file
    attribution ("focal length 85 mm (read from the file)"); the absent
    case — no pick and no EXIF reading — renders exactly today's silence
    (no focal fragment at all, unchanged).
    """
    hints = []
    if photo_type != "auto":
        hints.append(f"photo type: {photo_type}")
    focal_resolution = _resolve_focal(focal, exif)
    if focal_resolution.source == "user":
        hints.append(f"focal length hint {focal}mm")
    elif focal_resolution.source == "exif":
        formatted_focal_length = _format_focal_length_mm(focal_resolution.value_mm)
        hints.append(f"focal length {formatted_focal_length} (read from the file)")
    if light != "auto":
        hints.append(f"lighting direction hint {light}")
    return "; ".join(hints) if hints else "no shot context provided"


def _today_display() -> str:
    """Return today's date as a short human-readable string (e.g. "13 Jul
    2026"), matching the design's mock date format."""
    today = date.today()
    return f"{today.day} {today.strftime('%b %Y')}"
