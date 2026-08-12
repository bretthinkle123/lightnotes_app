"""`GET /api/photos`, `GET /api/photos/{photo_id}`, `GET /api/photos/{photo_id}/image`,
`POST /api/photos/{photo_id}/rerun`, `DELETE /api/photos/{photo_id}` — the
caller's own photo history. Every route depends on `require_auth` and is
owner-scoped through `app/services/photos.py`; a cross-owner request
returns 404, never 403 (a 403 would confirm the id exists — AC14).

`DELETE /api/account` (the account-level half of "History, detail, image,
re-run, delete") lives in `app/routes/account.py` — a separate resource,
a separate router.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, Response

from app.auth import Claims, require_auth
from app.errors import NotFound
from app.middleware import require_user_quota
from app.schemas import (
    AnalysisResult,
    NoQueryParams,
    PhotoDetail,
    PhotoListQuery,
    PhotoListResponse,
    PhotoSummary,
    RerunRequest,
    ResultVersion,
)
from app.services import blobs, photos, rerun

router = APIRouter(prefix="/api/photos")

# Best-effort content type for the image route — this app never renders
# RAW formats in a browser natively, but a correct Content-Type is still
# good practice for a direct download/preview. Falls back to a generic
# binary type for anything not in this table (never guessed from the
# caller's original filename, which is display metadata only).
_MEDIA_TYPES_BY_EXTENSION = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "nef": "image/x-nikon-nef",
    "cr3": "image/x-canon-cr3",
    "arw": "image/x-sony-arw",
    "dng": "image/x-adobe-dng",
}


def _media_type_for(extension: str) -> str:
    """Return the best-known Content-Type for a decoder extension, or a
    generic binary fallback."""
    return _MEDIA_TYPES_BY_EXTENSION.get(extension, "application/octet-stream")


def _photo_not_found() -> NotFound:
    """The one 404 every cross-owner or nonexistent-id lookup raises —
    factored out so every route in this module returns byte-identical
    bodies for both cases (AC14: a caller cannot distinguish "not yours"
    from "not real"). Mapped centrally in app/errors.py (AC29)."""
    return NotFound("Photo not found.")


def _invalid_cursor(raw_cursor: str) -> RequestValidationError:
    """Build the same 422 shape FastAPI's own request validation uses, for
    a cursor that passed the schema's charset pattern but failed the
    semantic re-validation after base64url-decoding (AC17's second
    validation stage)."""
    return RequestValidationError(
        [
            {
                "type": "value_error",
                "loc": ("query", "cursor"),
                "msg": "Cursor could not be decoded.",
                "input": raw_cursor,
            }
        ]
    )


def _result_version_from_row(row) -> ResultVersion:
    """Build one ResultVersion from a `results` row, parsing its stored
    `result_json` back into the same `AnalysisResult` shape `/analyze`
    returns."""
    return ResultVersion(
        id=row["id"],
        created_at=row["created_at"],
        focal=row["focal"],
        light=row["light"],
        analysis=AnalysisResult.model_validate_json(row["result_json"]),
    )


@router.get("", response_model=PhotoListResponse)
async def list_photos(
    query: Annotated[PhotoListQuery, Query()],
    claims: Claims = Depends(require_auth),
) -> PhotoListResponse:
    """The caller's photos, newest first, keyset-paginated (AC17).

    Args:
        query: `cursor` (optional, opaque, anchored charset at the schema —
            AC17's first validation stage) and `limit` (1-50, default 20).
        claims: The caller's verified identity — every row returned is
            scoped to `claims.uid`.

    Returns:
        Up to `query.limit` photos plus an opaque `next_cursor` (None once
        there is no further page).
    """
    after = None
    if query.cursor is not None:
        try:
            after = photos.decode_cursor(query.cursor)
        except photos.InvalidCursorError as error:
            raise _invalid_cursor(query.cursor) from error

    rows = photos.list_photos_for_owner(claims.uid, limit=query.limit, after=after)

    next_cursor = None
    if len(rows) == query.limit:
        last_row = rows[-1]
        next_cursor = photos.encode_cursor(last_row["created_at"], last_row["id"])

    return PhotoListResponse(
        photos=[PhotoSummary(**dict(row)) for row in rows],
        next_cursor=next_cursor,
    )


@router.get("/{photo_id}", response_model=PhotoDetail)
async def get_photo_detail(
    photo_id: uuid.UUID,
    _no_params: Annotated[NoQueryParams, Query()],
    claims: Claims = Depends(require_auth),
) -> PhotoDetail:
    """One photo's metadata plus its stored result versions (AC14, AC18's
    <=2-version bound).

    Args:
        photo_id: The path-param photo id (malformed UUID -> 422 before
            this function ever runs).
        claims: The caller's verified identity.

    Returns:
        The photo's metadata plus its result versions, newest first.

    Raises:
        NotFound: 404 if the photo doesn't exist or isn't owned by
            `claims.uid` (never 403 — AC14).
    """
    photo_row = photos.get_photo_for_owner(claims.uid, str(photo_id))
    if photo_row is None:
        raise _photo_not_found()

    result_rows = photos.list_results_for_photo(claims.uid, str(photo_id))
    return PhotoDetail(
        **dict(photo_row),
        results=[_result_version_from_row(row) for row in result_rows],
    )


@router.get("/{photo_id}/image")
async def get_photo_image(
    photo_id: uuid.UUID,
    _no_params: Annotated[NoQueryParams, Query()],
    claims: Claims = Depends(require_auth),
) -> Response:
    """Stream the stored photo blob, `Cache-Control: no-store` (a shared
    browser cache shouldn't retain someone's photo).

    Ownership is checked against the `photos` row BEFORE the file is ever
    opened, and the path is rebuilt entirely from that row (never from
    request input) — plan.md "History, detail, image...": "the path is
    rebuilt from the row, never from input."
    """
    photo_row = photos.get_photo_for_owner(claims.uid, str(photo_id))
    if photo_row is None:
        raise _photo_not_found()

    path = blobs.blob_path(claims.uid, photo_row["id"], photo_row["extension"])
    if not path.is_file():
        # The row exists but its blob is missing (e.g. a prior partial
        # failure) — the same 404 as "doesn't exist", never a 500; there is
        # nothing more specific a client could safely act on.
        raise _photo_not_found()

    return FileResponse(
        path,
        media_type=_media_type_for(photo_row["extension"]),
        headers={"Cache-Control": "no-store"},
    )


@router.post("/{photo_id}/rerun", response_model=AnalysisResult)
async def rerun_photo(
    photo_id: uuid.UUID,
    _no_params: Annotated[NoQueryParams, Query()],
    claims: Claims = Depends(require_auth),
    _quota: Claims = Depends(require_user_quota),
    body: RerunRequest | None = None,
) -> AnalysisResult:
    """Re-run analysis on an already-stored photo, synchronously (AC18-AC21).

    Args:
        photo_id: The path-param photo id (malformed UUID -> 422 before
            this function ever runs).
        _no_params: The NO-PARAMS query contract (feature-5, plan.md D9) —
            this route declares no query parameters, so any present is
            rejected 422 rather than silently ignored, the same contract
            every other param-less GET/DELETE in this module already binds.
        claims: The caller's verified identity.
        _quota: The Tier-2 per-uid throttle gate; unused beyond the gate
            itself (same pattern as `/analyze` — `require_auth`'s result is
            cached per request, so the token is verified exactly once).
        body: Optional `{focal, light, photo_type}` — a missing body, `{}`,
            or an omitted field all fall back to `"auto"`.

    Returns:
        The freshly generated AnalysisResult.

    Raises:
        NotFound: 404 if the photo doesn't exist or isn't owned by
            `claims.uid` (checked BEFORE any decode/Claude work — never 403).

    Ownership is checked here, once, before any app-owned or paid work
    runs — the same cheap-rejects-first discipline `/analyze` uses. The
    Tier-1 IP throttle and the daily Claude call cap are NOT wired here
    explicitly: Tier-1 already matches this path's shape
    (`app/middleware.py::_is_throttled_path`, added in T2 specifically for
    this route), and the daily cap is reserved inside
    `app/services/anthropic_client.py::generate_recipe` — the single SDK
    chokepoint `app/services/rerun.py` calls through, with no second
    reservation call site (AC9; `tests/test_budget.py`'s AC37 tree-scan
    would fail the build if this route imported the SDK or reserved budget
    itself).
    """
    photo_row = photos.get_photo_for_owner(claims.uid, str(photo_id))
    if photo_row is None:
        raise _photo_not_found()

    shot_context = body or RerunRequest()
    return rerun.rerun_analysis(
        claims.uid,
        photo_id=str(photo_id),
        extension=photo_row["extension"],
        display_filename=photo_row["display_filename"],
        focal=shot_context.focal,
        light=shot_context.light,
        photo_type=shot_context.photo_type,
    )


@router.delete("/{photo_id}", status_code=204)
async def delete_photo(
    photo_id: uuid.UUID,
    _no_params: Annotated[NoQueryParams, Query()],
    claims: Claims = Depends(require_auth),
    _quota: Claims = Depends(require_user_quota),
) -> Response:
    """Delete one photo — its row, its result versions (FK cascade), and
    its blob file (AC23).

    Args:
        photo_id: The path-param photo id (malformed UUID -> 422 before
            this function ever runs).
        claims: The caller's verified identity.
        _quota: The Tier-2 per-uid throttle gate — a destructive write is
            NOT covered by the read-only rate-limit waiver the GET routes
            in this module carry (acceptance.md's Input-surface table).

    Raises:
        NotFound: 404 if the photo doesn't exist or isn't owned by
            `claims.uid` (never 403 — AC14).

    The blob path is captured from the row BEFORE the row is deleted, and
    unlinked only AFTER the DB delete commits (plan.md "Deletion cascade" —
    delete-photo's wrinkle: its blob path needs the row's `extension`, so
    it can't be rebuilt after the row is gone).
    """
    photo_row = photos.get_photo_for_owner(claims.uid, str(photo_id))
    if photo_row is None:
        raise _photo_not_found()

    path = blobs.blob_path(claims.uid, photo_row["id"], photo_row["extension"])
    photos.delete_photo_for_owner(claims.uid, str(photo_id))
    blobs.delete_blob(path)
    return Response(status_code=204)
