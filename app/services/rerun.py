"""Photo re-run orchestration — `POST /api/photos/{id}/rerun`'s
synchronous pipeline: read the stored blob, decode it, compute metrics,
get a fresh Claude recipe (bounded at `RERUN_TIMEOUT_SECONDS`, below the
SDK's 60s default — AC20), then persist it as a new result version,
evicting the oldest so at most 2 remain (AC18).

**How the 2-version bound and preserve-on-failure coexist** (plan.md
"History, detail, image, re-run, delete"): the insert-plus-eviction
transaction (`app/services/photos.py::add_result_version_evicting_oldest`)
is opened ONLY after `generate_analysis` returns successfully. A failed or
timed-out Claude call raises before that function is ever called, so prior
result versions are preserved INHERENTLY — by call order, not by a
rollback path someone has to remember to write (AC19).

**No new Claude-SDK call site.** This module never imports `anthropic` and
never constructs an SDK client — it calls the SAME
`app/services/recipe.py::generate_analysis` orchestration `/analyze` uses,
which is the sole caller of `anthropic_client.generate_recipe` (T2's AC37
chokepoint). The daily call-budget cap is therefore inherited automatically
(AC9): a re-run reserves against the exact same counter `/analyze` does,
with no second reservation call site for AC37's tree-scan to ever need to
know about.

**Full-resolution sharpness/clipping, inherited for free (plan.md Part 3).**
This module re-decodes the stored blob on every re-run rather than replaying
persisted metrics (`ImageMetrics` has never been persisted — ledger row 24).
Because `decode_image` now measures sharpness/clipping on full-resolution
pixels before its downscale runs, re-running a photo analysed BEFORE this
feature shipped recomputes those two figures the new way automatically, with
no migration and no special-casing here — `compute_metrics(decoded.rgb,
full_res=decoded.full_res)` below is identical to `/analyze`'s call.
"""

import time
import uuid
from datetime import datetime, timezone

from app.logging import get_logger
from app.schemas import AnalysisResult
from app.services import blobs, photos
from app.services.decode import decode_image
from app.services.metrics import compute_metrics
from app.services.recipe import generate_analysis

log = get_logger()

# Below the Anthropic SDK facade's 60s default (app/services/anthropic_client.py)
# — a synchronous re-run request must not hang a request thread indefinitely
# (STRIDE DoS mitigation, plan.md "History, detail, image, re-run, delete"). AC20.
RERUN_TIMEOUT_SECONDS = 30.0


class RerunFailed(RuntimeError):
    """Raised when the app-owned portion of a re-run (reading the stored
    blob) fails BEFORE any Claude call is even attempted. Falls through to
    the existing generic 500 envelope — nothing has been persisted at this
    point, so preserve-on-failure holds trivially (there is nothing to roll
    back)."""


def rerun_analysis(
    owner_uid: str,
    *,
    photo_id: str,
    extension: str,
    display_filename: str,
    focal: str,
    light: str,
    photo_type: str = "auto",
) -> AnalysisResult:
    """Re-run analysis on an already-stored photo.

    Args:
        owner_uid: The caller's verified uid — the route has already
            confirmed this photo belongs to them (`get_photo_for_owner`)
            before calling this function; `add_result_version_evicting_oldest`
            re-verifies it again at write time.
        photo_id: The photo to re-analyze.
        extension: The photo's stored extension (from its `photos` row) —
            used to rebuild the blob path and to dispatch the decoder; never
            taken from request input.
        display_filename: The photo's already-sanitized display filename —
            reused for the response's `file` field; never placed in the
            Claude prompt (same invariant as `/analyze`).
        focal: The allowlisted focal-length hint for this run.
        light: The allowlisted lighting-direction hint for this run.
        photo_type: The allowlisted photo-genre hint for this run, default
            "auto" (feature-5, plan.md D9). `RerunRequest.photo_type`
            reaches here from `app/routes/photos.py::rerun_photo`.

    Returns:
        The freshly generated AnalysisResult, already persisted as the
        newest result version.

    Raises:
        RerunFailed: the stored blob could not be read.
        (decode.py's UnsupportedImageError/ImageTooLargeError, or any
        exception from the Claude call including a timeout, propagate
        unchanged — the existing generic/domain error handlers already
        turn those into a safe envelope, and no partial state exists yet
        at that point.)
    """
    start = time.monotonic()
    try:
        path = blobs.blob_path(owner_uid, photo_id, extension)
        try:
            image_bytes = path.read_bytes()
        except OSError as error:
            raise RerunFailed("the stored photo could not be read") from error

        decoded = decode_image(image_bytes, f"stored.{extension}")
        metrics = compute_metrics(decoded.rgb, full_res=decoded.full_res)
        # Every argument past `filename` is keyword-only (feature-5, plan.md
        # D9) — this is the fix, not just the photo_type/exif additions
        # themselves. A keyword-defaulted parameter added after an existing
        # POSITIONAL call site is exactly the defect shape that silently
        # dropped `photo_type` on every re-run since feature-3 (invisible
        # to type checkers and to a test that only checks the parameter is
        # accepted): making every call here explicit removes the shape,
        # not just this one instance of it.
        result = generate_analysis(
            metrics,
            focal,
            light,
            display_filename,
            photo_type=photo_type,
            exif=decoded.exif,
            timeout=RERUN_TIMEOUT_SECONDS,
        )

        # Reached only after a successful Claude call — see this module's
        # docstring for why that ordering is what makes preserve-on-failure
        # inherent rather than a rollback path.
        photos.add_result_version_evicting_oldest(
            owner_uid,
            photo_id=photo_id,
            result_id=str(uuid.uuid4()),
            created_at=datetime.now(timezone.utc).isoformat(),
            focal=focal,
            light=light,
            result_json=result.model_dump_json(),
        )
    except Exception as error:
        log.error(
            "rerun failed",
            operation="analysis.rerun",
            user_id=owner_uid,
            photo_id=photo_id,
            outcome="failure",
            duration_ms=round((time.monotonic() - start) * 1000),
            error_type=type(error).__name__,
        )
        raise

    log.info(
        "rerun succeeded",
        operation="analysis.rerun",
        user_id=owner_uid,
        photo_id=photo_id,
        outcome="success",
        duration_ms=round((time.monotonic() - start) * 1000),
    )
    return result
