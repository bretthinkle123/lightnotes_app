"""The single error-envelope facade — every exception in this app terminates
in exactly one response shape: ``{"error": {"code", "message", "requestId"}}``.
Handlers and middleware raise/return through the helpers here rather than
building their own error responses, so no code path can accidentally leak an
exception type, stack trace, SQL fragment, or file path to the client
(ASVS 16.5.1/16.5.3 — see plan.md STRIDE "Info Disclosure — error responses").
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.db import DatabaseUnavailableError
from app.logging import get_logger
from app.services.budget import BudgetUnavailable, ClaudeBudgetExceeded
from app.services.decode import ImageTooLargeError, UnsupportedImageError
from app.services.photos import PhotoLimitReached
from app.services.rerun import RerunFailed

log = get_logger()


class AnalysisUnavailable(RuntimeError):
    """Raised when `/analyze` cannot proceed because a required dependency —
    currently just the `ANTHROPIC_API_KEY` secret — is not configured. Maps
    to a 503 so the client can distinguish "try again later" from a 4xx
    input problem (AC5's fail-closed contract: no decode/metric work is
    attempted when the letter can't be written)."""


class Unauthorized(RuntimeError):
    """Raised by `app/auth/guards.py::require_auth` on a missing,
    malformed, expired, or wrong-audience/wrong-issuer bearer token. Maps
    to 401. Deliberately generic — the exception's own message is never
    echoed to the client (an attacker learning WHY a token was rejected is
    an oracle for calibrating a forgery attempt, not a courtesy); the
    distinguishing `reason` (expired/invalid/missing/wrong_audience/
    wrong_issuer) is logged server-side only, by a later task (plan.md
    "Logging", `auth.verify`), not surfaced here. AC29.
    """


class NotFound(RuntimeError):
    """Raised when a requested resource doesn't exist OR exists but isn't
    owned by the caller — deliberately the SAME exception for both cases
    (a 403 would confirm existence; AC14 applies this uniformly across
    detail/image/rerun/delete). Maps to 404 — the SAME code the generic
    StarletteHTTPException 404 branch below already uses, so a genuinely
    missing route and a genuinely missing/foreign resource are
    indistinguishable to a client either way. AC29.
    """


_STATUS_BY_CODE = {
    "analysis_unavailable": 503,
    "rate_limited": 429,
    "validation_failed": 422,
    "payload_too_large": 413,
    "unsupported_media_type": 415,
    "not_found": 404,
    "unauthorized": 401,
    "daily_cap_reached": 429,
    "budget_unavailable": 503,
    "storage_unavailable": 503,
    "photo_limit_reached": 409,
    "rerun_failed": 502,
    "internal": 500,
}


def build_error_envelope(
    code: str,
    message: str,
    request: Request,
    status: int | None = None,
    extra_headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build the one response shape every error maps to.

    `message` must always be safe to show a client — human-readable, never a
    stack trace, exception type, SQL fragment, or file path. The
    `requestId` echoes `request.state.request_id` (set by
    `app.middleware.RequestContextMiddleware`) so a user-reported error ties
    back to a server log line without exposing anything else.
    """
    body = {
        "error": {
            "code": code,
            "message": message,
            "requestId": getattr(request.state, "request_id", None),
        }
    }
    return JSONResponse(
        body,
        status_code=status or _STATUS_BY_CODE.get(code, 500),
        headers=extra_headers,
    )


def register_error_handlers(app: FastAPI) -> None:
    """Register the app-wide exception handlers that back the error envelope.

    Every exception type FastAPI/Starlette or this app's domain code can
    raise is mapped here — nothing falls through to a framework-default
    response shape.
    """

    @app.exception_handler(AnalysisUnavailable)
    async def _handle_analysis_unavailable(request: Request, exc: AnalysisUnavailable):
        """Missing/unconfigured secret — structured 503, never a crash."""
        log.error(
            "analysis unavailable",
            operation="analyze.image",
            error_type=type(exc).__name__,
        )
        return build_error_envelope(
            "analysis_unavailable",
            "Analysis isn't set up right now. Please try again later.",
            request,
        )

    @app.exception_handler(ImageTooLargeError)
    async def _handle_image_too_large(request: Request, exc: ImageTooLargeError):
        """Upload exceeded the byte-size cap or the decoded pixel-count cap
        (app/services/decode.py) — 413, never a crash. The decoder's own
        size numbers are logged server-side only, never echoed to the
        client (STRIDE Tampering mitigation, decompression-bomb surface)."""
        log.warning(
            "upload rejected: too large",
            operation=f"{request.method} {request.url.path}",
            error_type=type(exc).__name__,
        )
        return build_error_envelope(
            "payload_too_large", "The uploaded file is too large.", request
        )

    @app.exception_handler(UnsupportedImageError)
    async def _handle_unsupported_image(request: Request, exc: UnsupportedImageError):
        """Corrupt, truncated, or unrecognized-format upload
        (app/services/decode.py) — 415, never a crash. The underlying
        native-decoder exception is logged server-side only."""
        log.warning(
            "upload rejected: unsupported or corrupt",
            operation=f"{request.method} {request.url.path}",
            error_type=type(exc).__name__,
        )
        return build_error_envelope(
            "unsupported_media_type",
            "The uploaded file could not be read as a supported image format.",
            request,
        )

    @app.exception_handler(ClaudeBudgetExceeded)
    async def _handle_claude_budget_exceeded(request: Request, exc: ClaudeBudgetExceeded):
        """The daily Claude call cap has been reached (or is configured to
        0, a deliberate kill switch) — 429, never a crash. The reservation
        in app/services/budget.py runs before the paid SDK call, so no
        Claude call is ever made once this fires (plan.md "Spend control",
        Layer 3; AC8/AC9)."""
        log.warning(
            "daily claude call cap reached",
            operation="claude.budget.exceeded",
            day=exc.day,
            cap=exc.cap,
        )
        return build_error_envelope(
            "daily_cap_reached",
            "The daily analysis limit has been reached. Please try again tomorrow.",
            request,
        )

    @app.exception_handler(BudgetUnavailable)
    async def _handle_budget_unavailable(request: Request, exc: BudgetUnavailable):
        """The local call-budget store could not be reached — 503,
        fail-closed. No Claude call is made when this fires: the
        reservation sits strictly before the SDK call inside the facade
        (AC10)."""
        cause = exc.__cause__
        log.error(
            "budget store error, refusing call",
            operation="claude.budget.error",
            error_type=type(cause).__name__ if cause is not None else type(exc).__name__,
        )
        return build_error_envelope(
            "budget_unavailable",
            "Analysis isn't available right now. Please try again shortly.",
            request,
        )

    @app.exception_handler(DatabaseUnavailableError)
    async def _handle_database_unavailable(request: Request, exc: DatabaseUnavailableError):
        """The local SQLite file or its parent dir could not be opened
        (e.g. an unwritable `var/`) — 503, fail-closed, never a 500. The DB
        is only ever optional at process boot (AC1): a DB-dependent route
        fails closed with a safe envelope instead of leaking an OSError or a
        filesystem path. Registered at the envelope-facade altitude (not
        wrapped per route) — the parallel of the BudgetUnavailable -> 503
        handler above, with a parallel `storage_unavailable` code; only
        app/services/budget.py wraps this error into its own domain type, so
        every OTHER DB-dependent route (the /api/photos family) relies on
        this handler to reach the documented 503."""
        cause = exc.__cause__
        log.error(
            "database unavailable, refusing request",
            operation=f"{request.method} {request.url.path}",
            error_type=type(cause).__name__ if cause is not None else type(exc).__name__,
        )
        return build_error_envelope(
            "storage_unavailable",
            "Your photos aren't available right now. Please try again shortly.",
            request,
        )

    @app.exception_handler(PhotoLimitReached)
    async def _handle_photo_limit_reached(request: Request, exc: PhotoLimitReached):
        """The caller's per-user photo cap (LIGHTNOTES_MAX_PHOTOS_PER_USER)
        has been reached — 409, and NOTHING is evicted to make room (a hard
        refusal is the product decision, not silent data loss; plan.md
        "Per-user photo cap"). Checked before decode/metrics/the paid Claude
        call, so this never follows wasted work. AC22."""
        log.warning(
            "per-user photo limit reached",
            operation="photo.persist",
            user_id=exc.owner_uid,
            limit=exc.limit,
        )
        return build_error_envelope(
            "photo_limit_reached",
            "You've reached the maximum number of stored photos. Delete one to add another.",
            request,
        )

    @app.exception_handler(Unauthorized)
    async def _handle_unauthorized(request: Request, exc: Unauthorized):
        """A missing/invalid/expired/wrong-scope bearer token — 401. The
        exception's own message is deliberately never forwarded (see
        Unauthorized's docstring for why); the client always gets the same
        fixed, safe message regardless of the specific rejection reason.

        NO LOGGING HERE BY DESIGN (unlike this file's other handlers):
        plan.md's Logging table names this event `auth.verify` with a
        `reason` field (expired/invalid/missing/wrong_audience/wrong_issuer)
        only the raise site (app/auth/guards.py, which alone knows WHY a
        given token was rejected) can supply — a later task
        (`logging-conventions`' event set) adds that log call there, not a
        generic one here that would have to be reworked once the reason is
        available.
        """
        return build_error_envelope(
            "unauthorized",
            "Missing or invalid authentication token.",
            request,
        )

    @app.exception_handler(NotFound)
    async def _handle_not_found(request: Request, exc: NotFound):
        """A cross-owner or genuinely nonexistent resource — 404, never
        403 (AC14: a 403 would confirm existence). The exception's own
        message (which may name the resource/owner internally) is
        deliberately never forwarded to the client.

        NO LOGGING HERE BY DESIGN: plan.md's Logging table names
        `photo.access_denied` (warning, `user_id`+`photo_id` — "an attack
        signal") for the cross-owner case specifically, fields only the
        raise site has (this generic handler sees neither) — a later task
        adds that log call at the route layer, not a field-less stub here.
        """
        return build_error_envelope(
            "not_found",
            "The requested resource was not found.",
            request,
        )

    @app.exception_handler(RerunFailed)
    async def _handle_rerun_failed(request: Request, exc: RerunFailed):
        """The app-owned portion of a re-run (reading the stored blob)
        failed before any Claude call was attempted — 502. Nothing was
        persisted at this point (app/services/rerun.py's preserve-on-
        failure ordering), so the prior result version is untouched and an
        immediate retry is safe (AC19). The exception's own message (which
        may carry a filesystem path) is deliberately never forwarded.

        NO LOGGING HERE BY DESIGN: plan.md's Logging table names
        `analysis.rerun` (error, on failure) with `user_id`/`photo_id`/
        `duration_ms` — fields only the raise site has, added by a later
        task rather than a field-less stub here.
        """
        return build_error_envelope(
            "rerun_failed",
            "Re-analysis could not be completed. Please try again.",
            request,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(request: Request, exc: RequestValidationError):
        """Pydantic/FastAPI request validation failures — 422, safe message
        only (field names/types are safe; raw exception internals are not
        forwarded). Input-validation failures are a reliable attack signal
        (logging-conventions), logged at warn."""
        log.warning(
            "request validation failed",
            operation=f"{request.method} {request.url.path}",
            error_count=len(exc.errors()),
        )
        return build_error_envelope(
            "validation_failed", "The request could not be validated.", request
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_exception(request: Request, exc: StarletteHTTPException):
        """FastAPI/Starlette's own HTTPException (e.g. 404, 405) — re-shaped
        into the one envelope instead of Starlette's default plain body."""
        code = "not_found" if exc.status_code == 404 else "http_error"
        return build_error_envelope(code, str(exc.detail), request, status=exc.status_code)

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception):
        """Catch-all — maps every otherwise-unhandled exception to a generic
        500. The detail is logged server-side only; the client only ever
        sees the fixed safe message (never exc's message/type/stack).

        This handler backs Starlette's ServerErrorMiddleware, which sits
        OUTSIDE SecurityHeadersMiddleware — so an unhandled-exception 500 is
        built out here, never passing back through the header middleware. We
        therefore stamp the security headers onto the 500 ourselves, so a 500
        carries the same CSP/nosniff/frame-options set as every other
        response (the import is function-local to avoid an import cycle:
        app.middleware already imports build_error_envelope from this module)."""
        from app.middleware import SECURITY_HEADERS

        log.error(
            "unhandled exception",
            operation=f"{request.method} {request.url.path}",
            error_type=type(exc).__name__,
        )
        response = build_error_envelope("internal", "An unexpected error occurred.", request)
        for header_name, header_value in SECURITY_HEADERS.items():
            response.headers.setdefault(header_name, header_value)
        return response
