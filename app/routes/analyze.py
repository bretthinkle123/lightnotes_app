"""POST /analyze — the core analysis endpoint.

Flow (plan.md "Backend — POST /analyze"): validate cheaply first (unknown
query params, out-of-enum shot context) -> authenticate + Tier-2 throttle ->
resolve the Anthropic API key up front, before any decode/metric work ->
the per-user photo-count cap -> decode the image -> compute its metrics
once -> one Claude call -> persist (blob, then DB rows) -> return the
AnalysisResult. Every failure mode terminates through app/errors.py's
single error-envelope facade — no exception, stack trace, or secret ever
reaches the client.

**Persist order + fail-closed (plan.md, same section):** the blob is
written first (temp file -> os.replace, atomic), then the `photos` +
`results` rows commit in one transaction. If the Claude call fails,
persistence never runs at all — no orphan blob, no half photo (AC16). If
the row-commit fails AFTER the blob write, the just-written blob is
unlinked in the exception path before the error propagates.
"""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from app.auth import Claims, require_auth
from app.config.secrets import SecretNotConfiguredError, get_secret
from app.errors import AnalysisUnavailable
from app.middleware import require_user_quota
from app.schemas import AnalysisResult, AnalyzeForm
from app.services import blobs, photos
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


def _validate_shot_context(focal: str, light: str, photo_type: str) -> AnalyzeForm:
    """Constrain the optional `focal`/`light`/`photo_type` form fields to
    their anchored allowlists (app/schemas.py's `Literal` enums) before any
    value can reach the Claude prompt — the STRIDE Tampering (prompt-injection)
    mitigation. An out-of-enum value (including an injection-shaped string)
    raises the same 422 envelope FastAPI's own request validation uses.
    """
    try:
        return AnalyzeForm(focal=focal, light=light, photo_type=photo_type)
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


def _persist_or_rollback(
    owner_uid: str,
    image_bytes: bytes,
    extension: str,
    display_filename: str,
    shot_focal: str,
    shot_light: str,
    result: AnalysisResult,
) -> None:
    """Write the blob, then commit the `photos` + `results` rows — and if
    the row commit fails, unlink the just-written blob before re-raising.

    Only ever called AFTER a successful Claude call (AC16's "a failed call
    stores nothing" is therefore true by call-order, not by a try/except
    here). The row-commit failure path is deliberately narrow: it cleans up
    the one thing this function itself wrote (the blob) and otherwise lets
    the original exception propagate to app/errors.py's generic handler —
    no new domain error is introduced for what should be a rare storage
    fault, matching the existing "let sqlite3.Error surface as a safe 500"
    posture elsewhere in this codebase.
    """
    photo_id = blobs.new_photo_id()
    path = blobs.blob_path(owner_uid, photo_id, extension)
    blobs.write_blob(path, image_bytes)

    created_at = datetime.now(timezone.utc).isoformat()
    try:
        photos.persist_analysis(
            owner_uid,
            photo_id=photo_id,
            display_filename=display_filename,
            extension=extension,
            byte_size=len(image_bytes),
            created_at=created_at,
            result_id=str(uuid.uuid4()),
            focal=shot_focal,
            light=shot_light,
            result_json=result.model_dump_json(),
        )
    except Exception:
        blobs.delete_blob(path)
        raise


@router.post("/analyze", response_model=AnalysisResult)
async def analyze(
    request: Request,
    claims: Claims = Depends(require_auth),
    _quota: Claims = Depends(require_user_quota),
    file: UploadFile = File(...),
    focal: str = Form("auto"),
    light: str = Form("auto"),
    photo_type: str = Form("auto"),
) -> AnalysisResult:
    """Decode an uploaded photo, compute its metrics locally, get a single
    Claude-generated four-vibe recipe, persist it, and return it.

    Args:
        request: Used only to inspect/reject unknown query params.
        claims: The caller's verified identity (require_auth) — every
            stored row is owned by `claims.uid`.
        _quota: The Tier-2 per-uid throttle gate (require_user_quota);
            unused beyond the gate itself — it returns the same Claims
            `claims` already holds (FastAPI caches `require_auth`'s result
            per request, so the token is verified exactly once).
        file: The uploaded image (RAW NEF/CR3/ARW/DNG or JPEG/PNG).
        focal: Optional allowlisted focal-length hint, default "auto".
        light: Optional allowlisted lighting-direction hint, default "auto".
        photo_type: Optional allowlisted photo-genre hint, default "auto"
            (feature-3's pre-upload `[Type ▾]` pill).

    Returns:
        The assembled AnalysisResult (four vibes + server-controlled file/date).
    """
    _reject_unknown_query_params(request)
    shot_context = _validate_shot_context(focal, light, photo_type)

    image_bytes = await read_upload_within_cap(file)
    display_filename = sanitize_filename(file.filename)

    _resolve_api_key_or_fail_closed()
    photos.ensure_owner_has_capacity(claims.uid)

    decoded = decode_image(image_bytes, file.filename or "")
    metrics = compute_metrics(decoded.rgb, full_res=decoded.full_res)
    result = generate_analysis(
        metrics,
        shot_context.focal,
        shot_context.light,
        display_filename,
        photo_type=shot_context.photo_type,
        exif=decoded.exif,
    )

    _persist_or_rollback(
        claims.uid,
        image_bytes,
        decoded.source_extension,
        display_filename,
        shot_context.focal,
        shot_context.light,
        result,
    )
    return result
