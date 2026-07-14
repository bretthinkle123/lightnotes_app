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

from app.logging import get_logger
from app.services.decode import ImageTooLargeError, UnsupportedImageError

log = get_logger()


class AnalysisUnavailable(RuntimeError):
    """Raised when `/analyze` cannot proceed because a required dependency —
    currently just the `ANTHROPIC_API_KEY` secret — is not configured. Maps
    to a 503 so the client can distinguish "try again later" from a 4xx
    input problem (AC5's fail-closed contract: no decode/metric work is
    attempted when the letter can't be written)."""


_STATUS_BY_CODE = {
    "analysis_unavailable": 503,
    "rate_limited": 429,
    "validation_failed": 422,
    "payload_too_large": 413,
    "unsupported_media_type": 415,
    "not_found": 404,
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
