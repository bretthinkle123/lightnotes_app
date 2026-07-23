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

from datetime import date

from app.schemas import AnalysisResult
from app.services import anthropic_client
from app.services.metrics import ImageMetrics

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
)


def generate_analysis(
    metrics: ImageMetrics,
    focal: str,
    light: str,
    filename: str,
    photo_type: str = "auto",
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
        timeout: Per-call outbound timeout in seconds, threaded straight
            through to `anthropic_client.generate_recipe`. `/analyze` uses
            the default (60s); the re-run path
            (`app/services/rerun.py`) passes a tighter 30s bound (AC20) —
            this parameter is what lets both share the same orchestration
            function rather than duplicating prompt-building logic.

    Returns:
        The assembled AnalysisResult (Claude's recipe + file/date).
    """
    user_prompt = _build_user_prompt(metrics, focal, light, photo_type)
    recipe = anthropic_client.generate_recipe(SYSTEM_PROMPT, user_prompt, timeout=timeout)
    return AnalysisResult(
        file=filename,
        date=_today_display(),
        headerNote=recipe.headerNote,
        opener=recipe.opener,
        vibes=recipe.vibes,
    )


def _build_user_prompt(metrics: ImageMetrics, focal: str, light: str, photo_type: str = "auto") -> str:
    """Render the metrics + shot context into the Claude user-turn prompt.

    Every value here is a server-computed number or an allowlisted enum —
    there is no free-form user input in this prompt (near-zero
    prompt-injection surface, per the plan's stated privacy property).
    """
    return (
        "Here are the objective measurements computed locally from the photo (no image "
        "bytes were sent — these numbers are everything you know about the photo):\n"
        f"- Exposure: mean_luma={metrics.mean_luma:.3f} (0-1 scale), "
        f"ev_offset={metrics.ev_offset:+.2f} stops, "
        f"clipped_highlights={metrics.clipped_highlights_pct:.1f}%, "
        f"clipped_shadows={metrics.clipped_shadows_pct:.1f}%\n"
        f"- Contrast: global_contrast={metrics.global_contrast:.3f}, "
        f"dynamic_range={metrics.dynamic_range:.3f}\n"
        f"- White balance: r_g_ratio={metrics.r_g_ratio:.3f}, "
        f"b_g_ratio={metrics.b_g_ratio:.3f}, warm_cool={metrics.warm_cool:+.3f}, "
        f"tint_gm={metrics.tint_gm:+.2f}, "
        f"approximate_cct_kelvin={metrics.cct_hint_kelvin:.0f}\n"
        f"- Sharpness: lap_var={metrics.lap_var:.1f}, "
        f"sharpness_index={metrics.sharpness_index:.2f}\n\n"
        f"Shot context: {_describe_shot_context(focal, light, photo_type)}.\n\n"
        "Write the letter now, following the system instructions exactly."
    )


def _describe_shot_context(focal: str, light: str, photo_type: str = "auto") -> str:
    """Render the allowlisted focal/light/photo_type hints as a short phrase,
    or say so plainly when the caller left all of them at the default
    "auto"."""
    hints = []
    if photo_type != "auto":
        hints.append(f"photo type: {photo_type}")
    if focal != "auto":
        hints.append(f"focal length hint {focal}mm")
    if light != "auto":
        hints.append(f"lighting direction hint {light}")
    return "; ".join(hints) if hints else "no shot context provided"


def _today_display() -> str:
    """Return today's date as a short human-readable string (e.g. "13 Jul
    2026"), matching the design's mock date format."""
    today = date.today()
    return f"{today.day} {today.strftime('%b %Y')}"
