"""POST /analyze — the core analysis endpoint.

Flow (plan.md "Backend — POST /analyze"): validate cheaply first (unknown
query params, out-of-enum shot context) -> resolve the Anthropic API key up
front, before any decode/metric work -> decode the image -> compute its
metrics once -> one Claude call -> return the AnalysisResult. Every failure
mode terminates through app/errors.py's single error-envelope facade — no
exception, stack trace, or secret ever reaches the client.
"""

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from app.config.secrets import SecretNotConfiguredError, get_secret
from app.errors import AnalysisUnavailable
from app.schemas import AnalysisResult, AnalyzeForm
from app.services.decode import decode_image, read_upload_within_cap, sanitize_filename
from app.services.metrics import compute_metrics
from app.services.recipe import generate_analysis

router = APIRouter()


def _reject_unknown_query_params(request: Request) -> None:
    """`/analyze` declares no query parameters at all — anything present is
    rejected with the same 422 shape FastAPI's own body validation uses
    (plan.md Threat Model validation contract: "unknown query params
    rejected 422"). Checked first since it is the cheapest possible reject.
    """
    if not request.query_params:
        return
    raise RequestValidationError(
        [
            {
                "type": "extra_forbidden",
                "loc": ("query", key),
                "msg": "Extra inputs are not permitted",
                "input": value,
            }
            for key, value in request.query_params.items()
        ]
    )


def _validate_shot_context(focal: str, light: str) -> AnalyzeForm:
    """Constrain the optional `focal`/`light` form fields to their anchored
    allowlists (app/schemas.py's `Literal` enums) before either value can
    reach the Claude prompt — the STRIDE Tampering (prompt-injection)
    mitigation. An out-of-enum value (including an injection-shaped string)
    raises the same 422 envelope FastAPI's own request validation uses.
    """
    try:
        return AnalyzeForm(focal=focal, light=light)
    except ValidationError as error:
        raise RequestValidationError(error.errors()) from error


def _resolve_api_key_or_fail_closed() -> None:
    """Resolve ANTHROPIC_API_KEY via the secrets facade before any decode or
    metric work runs. A missing/blank key raises AnalysisUnavailable (503)
    here, deliberately before the CPU-bound decode/metrics steps — AC5's
    fail-closed contract: no partial work is done when the letter can't be
    written.
    """
    try:
        get_secret("ANTHROPIC_API_KEY")
    except SecretNotConfiguredError as error:
        raise AnalysisUnavailable(
            "ANTHROPIC_API_KEY is not configured; analysis cannot proceed."
        ) from error


@router.post("/analyze", response_model=AnalysisResult)
async def analyze(
    request: Request,
    file: UploadFile = File(...),
    focal: str = Form("auto"),
    light: str = Form("auto"),
) -> AnalysisResult:
    """Decode an uploaded photo, compute its metrics locally, and return a
    single Claude-generated four-vibe recipe.

    Args:
        request: Used only to inspect/reject unknown query params.
        file: The uploaded image (RAW NEF/CR3/ARW/DNG or JPEG/PNG).
        focal: Optional allowlisted focal-length hint, default "auto".
        light: Optional allowlisted lighting-direction hint, default "auto".

    Returns:
        The assembled AnalysisResult (four vibes + server-controlled file/date).
    """
    _reject_unknown_query_params(request)
    shot_context = _validate_shot_context(focal, light)

    image_bytes = await read_upload_within_cap(file)
    display_filename = sanitize_filename(file.filename)

    _resolve_api_key_or_fail_closed()

    decoded = decode_image(image_bytes, file.filename or "")
    metrics = compute_metrics(decoded.rgb)
    return generate_analysis(metrics, shot_context.focal, shot_context.light, display_filename)
