"""Edge middleware — request-id/trace, security headers, CORS, and the
Tier-1 IP-keyed rate limit on `/analyze`. Registered once at app
construction (`register_middleware`); a route inherits this behavior by
being mounted on the app, never by re-declaring it (the facade rule in
code-standards + api-edge-conventions).

Ordering (outermost -> innermost, applied by `register_middleware`):
  1. RequestContextMiddleware — request id + trace id, so every layer below
     (including the error envelope) can log/echo it.
  2. SecurityHeadersMiddleware — set on every response, including errors.
  3. CORSMiddleware — same-origin allowlist, rejected before any work.
  4. EdgeThrottleMiddleware — Tier-1, IP-keyed, /analyze + /rerun.
  5. (innermost) the route handler, wrapped by app/errors.py's exception
     handlers — registered separately via `register_error_handlers`.

This module also holds `require_user_quota` — the Tier-2, per-**uid**
throttle. It is deliberately NOT in the middleware chain above: it is a
FastAPI dependency a route declares `Depends(require_auth)`-after (plan.md
"Spend control", Layer 2), because keying a rate limit at a pre-auth
middleware hook is the exact defect `api-edge-conventions` names — the
principal doesn't exist yet at that point, so the key silently degrades to
IP, which Tier-1 above already covers. Living here rather than in
`app/auth/` keeps every rate-limit concern (the shared `_InProcessRateLimiter`
class, both tier instances) in one module.
"""

import os
import re
import time
import uuid

import structlog
from fastapi import Depends, FastAPI, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.auth import Claims, require_auth
from app.errors import build_error_envelope
from app.logging import get_logger

log = get_logger()

# --- 1. Request context (request id + trace id) ---------------------------


def _resolve_trace_id(request: Request) -> str:
    """AWS X-Amzn-Trace-Id Root when present, else a generated UUID —
    matches the traceId resolution order in logging-conventions."""
    for part in request.headers.get("x-amzn-trace-id", "").split(";"):
        if part.startswith("Root="):
            return part[5:]
    return uuid.uuid4().hex


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assigns a request id (exposed on `request.state.request_id` for the
    error envelope to echo) and binds it plus a trace id into structlog's
    contextvars, so every log line emitted anywhere during this request
    carries both — without every call site passing them explicitly."""

    async def dispatch(self, request: Request, call_next):
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        structlog.contextvars.bind_contextvars(
            request_id=request_id, trace_id=_resolve_trace_id(request)
        )
        start = time.monotonic()
        operation = f"{request.method} {request.url.path}"
        log.info("request started", operation=operation)
        # Default outcome if `call_next` raises before returning: an unhandled
        # exception travels up to ServerErrorMiddleware's 500 handler, so 500
        # is the honest status to record for the completion line below.
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            # Emit the completion/latency line BEFORE clearing contextvars so
            # request_id/trace_id are still bound and get merged into it — and
            # do it in `finally` so the line is emitted on BOTH the success and
            # the exception path (the block runs even while an exception
            # propagates). The old code cleared contextvars first (dropping the
            # correlation ids from this line) and logged after the try/finally
            # (skipping the line entirely whenever call_next raised).
            log.info(
                "request completed",
                operation=operation,
                status_code=status_code,
                duration_ms=round((time.monotonic() - start) * 1000),
            )
            structlog.contextvars.clear_contextvars()


# --- 2. Security headers (set on every response, including errors) --------

SECURITY_HEADERS = {
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
    # Matches the plan's declared web idioms: Google-Fonts <link>s, inline
    # styles on every element (the design's porting rule), vendored UMD
    # React (no external script CDN) — no other external origins are used.
    "Content-Security-Policy": (
        "default-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        # script-src / frame-src carry the Firebase sign-in helper (option A,
        # operator-approved 2026-07-19). firebase-auth-compat's
        # `signInWithPopup` loads Google's gapi client from
        # https://apis.google.com and opens iframes to both the auth emulator
        # (127.0.0.1:9099 / localhost:9099) and the gapi origin to run the
        # popup handshake. Emulator accounts stay entirely local — only this
        # one helper script is fetched over the internet, so sign-in (and
        # only sign-in) needs connectivity for it. Both are pinned literally
        # by constant-independent tests in tests/integration/test_health.py.
        "script-src 'self' https://apis.google.com; "
        "frame-src 'self' http://127.0.0.1:9099 http://localhost:9099 https://apis.google.com; "
        # `blob:` is load-bearing, not decorative: the frontend's
        # AuthorizedImage renders every private photo (history thumbnails +
        # the detail image) through URL.createObjectURL() — a `blob:` URL —
        # because a plain <img src> can't attach the `Authorization: Bearer`
        # header the `/api/photos/{id}/image` route requires. `data:` stays
        # for any inline data-URI asset; `'self'` for same-origin images.
        "img-src 'self' data: blob:; "
        # 'self' plus the loopback Firebase Auth emulator (firebase.json,
        # 127.0.0.1:9099) — the frontend Firebase JS SDK talks to it
        # directly via fetch/XHR (connectAuthEmulator). Both loopback
        # spellings are listed because CSP matches origins exactly (no
        # hostname-equivalence), and a browser may resolve either
        # `127.0.0.1` or `localhost` depending on how the SDK is pointed.
        "connect-src 'self' http://127.0.0.1:9099 http://localhost:9099"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
}


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Applied outer enough that error responses carry the headers too — a
    JSON API/static-file server should still send nosniff + a restrictive CSP."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        for header_name, header_value in SECURITY_HEADERS.items():
            response.headers.setdefault(header_name, header_value)
        return response


# --- 3. CORS — same-origin allowlist ---------------------------------------

# Non-secret runtime config — read directly from the environment rather
# than through app/config/secrets.py, whose fail-loud get_secret() is
# specifically for credentials (see its docstring); ALLOWED_ORIGINS is
# ordinary config with a safe default, not a secret. Empty by default: the
# frontend is served by this same app (plan.md Frontend — "a static bundle
# served by FastAPI"), so no cross-origin access is needed. Set
# ALLOWED_ORIGINS to add one if a separately-hosted frontend is ever
# introduced.
def _allowed_origins() -> list[str]:
    """Read the CORS allowlist from the environment (comma-separated),
    defaulting to no cross-origin access — the same-origin allowlist the
    plan calls for."""
    raw = os.environ.get("ALLOWED_ORIGINS", "")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def build_cors_kwargs() -> dict:
    """CORS configuration for `CORSMiddleware` — explicit allowlist, no
    wildcard, no credentials (this app has no cookies/auth to protect)."""
    return {
        "allow_origins": _allowed_origins(),
        "allow_credentials": False,
        "allow_methods": ["GET", "POST"],
        "allow_headers": ["Content-Type"],
    }


# --- 4. Tier-1 edge throttle — IP-keyed, /analyze only ---------------------

# ~10 req/min/IP per the plan's Threat Model DoS row. In-process counter is
# an accepted deviation from api-edge-conventions' "shared store" default —
# justified because the app runs as a single direct process with no load
# balancer (plan.md Stack notes). If an LB is ever introduced, this must
# move to a shared store (Redis) and trust forwarded-IP headers.
ANALYZE_RATE_LIMIT = 10
ANALYZE_RATE_WINDOW_SECONDS = 60

# Every path that can trigger a paid Claude call must be throttled here —
# `/analyze` (exact) and the re-run path, which is PARAMETERIZED
# (`/api/photos/{id}/rerun`). An exact-match frozenset would silently never
# throttle the latter (a real bug class, not a hypothetical one — this is
# exactly the gap plan.md's "Spend control" section calls out by name), so
# matching is a small predicate rather than set membership. `/health` (the
# smoke/liveness probe) and every other route (the static SPA,
# `/openapi.json`) stay exempt, matching the plan's STRIDE DoS mitigation
# (cost-DoS is specific to paths that can trigger a paid Claude call).
_RERUN_PATH_PATTERN = re.compile(r"^/api/photos/[^/]+/rerun$")


def _is_throttled_path(path: str) -> bool:
    """Return whether `path` is subject to the Tier-1 IP-keyed throttle.

    Exact match for `/analyze`; a regex for the re-run path since its
    `{photo_id}` segment can't be matched by a static frozenset.
    """
    return path == "/analyze" or bool(_RERUN_PATH_PATTERN.match(path))


class _InProcessRateLimiter:
    """A fixed-window, per-key hit counter held in process memory.

    See the module-level note above for why an in-process store is an
    accepted choice here rather than the api-edge-conventions default of a
    shared store.
    """

    def __init__(self, limit: int, window_seconds: int):
        self._limit = limit
        self._window_seconds = window_seconds
        self._hits_by_key: dict[str, list[float]] = {}
        # Monotonic time of the last full eviction sweep. Without the sweep,
        # every distinct client IP that ever hits /analyze would leave a dict
        # entry that lives for the whole process lifetime — unbounded memory
        # growth. The sweep (below) runs at most once per window, so a key is
        # evicted at most one window after its last hit.
        self._last_sweep = time.monotonic()

    def check(self, key: str) -> tuple[bool, int]:
        """Record one hit for `key` and report whether it's within the
        limit. Returns (allowed, retry_after_seconds) — retry_after is only
        meaningful when allowed is False."""
        now = time.monotonic()
        self._sweep_expired(now)
        window_start = now - self._window_seconds
        recent_hits = [hit for hit in self._hits_by_key.get(key, []) if hit > window_start]
        if len(recent_hits) >= self._limit:
            retry_after_seconds = max(1, round(self._window_seconds - (now - recent_hits[0])))
            self._hits_by_key[key] = recent_hits
            return False, retry_after_seconds
        recent_hits.append(now)
        self._hits_by_key[key] = recent_hits
        return True, 0

    def _sweep_expired(self, now: float) -> None:
        """Evict any key whose hits have all aged out of the current window,
        bounding memory to keys seen within roughly the last window. Amortized
        cheap: it walks the dict at most once per window, not on every call.
        The (allow/deny) decision for any still-active key is unchanged — only
        fully-expired keys are dropped."""
        if now - self._last_sweep < self._window_seconds:
            return
        self._last_sweep = now
        window_start = now - self._window_seconds
        for existing_key in list(self._hits_by_key):
            kept = [hit for hit in self._hits_by_key[existing_key] if hit > window_start]
            if kept:
                self._hits_by_key[existing_key] = kept
            else:
                del self._hits_by_key[existing_key]

    def reset(self) -> None:
        """Clear all recorded hits — a test-only seam so integration tests
        don't leak rate-limit state into one another across the suite."""
        self._hits_by_key.clear()
        self._last_sweep = time.monotonic()


# One shared limiter instance for the process's lifetime — module-level so
# tests can import and reset it between cases (see tests/integration/conftest.py).
analyze_rate_limiter = _InProcessRateLimiter(
    limit=ANALYZE_RATE_LIMIT, window_seconds=ANALYZE_RATE_WINDOW_SECONDS
)


def _client_ip(request: Request) -> str:
    """The real client IP. Trustworthy as `request.client.host` only because
    this app runs as a single direct process with no proxy/load balancer in
    front (plan.md Stack notes) — a deployment behind an LB must switch to
    validated X-Forwarded-For parsing per api-edge-conventions."""
    return request.client.host if request.client else "unknown"


class EdgeThrottleMiddleware(BaseHTTPMiddleware):
    """Tier-1, pre-handler, IP-keyed throttle scoped to `/analyze` and the
    parameterized re-run path (see `_is_throttled_path`).

    This is the STRIDE Denial-of-Service mitigation for the cost-DoS vector
    named in the plan: an unauthenticated flood against a paid Claude call.
    `/health` and every other route never reach the limiter at all.
    """

    def __init__(self, app, limiter: _InProcessRateLimiter):
        super().__init__(app)
        self._limiter = limiter

    async def dispatch(self, request: Request, call_next):
        if not _is_throttled_path(request.url.path):
            return await call_next(request)

        client_ip = _client_ip(request)
        allowed, retry_after_seconds = self._limiter.check(client_ip)
        if not allowed:
            log.warning(
                "rate limit exceeded",
                operation=f"{request.method} {request.url.path}",
                client_ip=client_ip,
            )
            return build_error_envelope(
                "rate_limited",
                "Too many requests. Please slow down and try again shortly.",
                request,
                status=429,
                extra_headers={"Retry-After": str(retry_after_seconds)},
            )
        return await call_next(request)


# --- 5. Tier-2 per-user throttle — a dependency, not middleware -----------

# Deliberately looser than Tier-1 (10/min/IP): this bucket is keyed on a
# single authenticated uid rather than a whole IP (which may front many
# users), so a tighter-than-Tier-1 number would punish one legitimate user's
# normal back-to-back requests before an anonymous flood even reaches
# Tier-1's limit. No number is pinned in plan.md's Spend control section for
# this layer — the durable bill ceiling is the daily cap (Layer 3), so this
# throttle's job is burst-shaping, not the bill ceiling.
USER_QUOTA_LIMIT = 20
USER_QUOTA_WINDOW_SECONDS = 60

# A second, independent limiter instance — same class as Tier-1, keyed on
# uid instead of client IP. Reuses `_InProcessRateLimiter` for the same
# reason already recorded for Tier-1: one process, no load balancer, so an
# in-process counter is exact rather than the "silently fails open behind a
# load balancer" trap `api-edge-conventions` warns against.
user_quota_limiter = _InProcessRateLimiter(
    limit=USER_QUOTA_LIMIT, window_seconds=USER_QUOTA_WINDOW_SECONDS
)


async def require_user_quota(claims: Claims = Depends(require_auth)) -> Claims:
    """FastAPI dependency: the Tier-2 per-uid throttle. Declared
    `Depends(require_auth)` so the principal it keys on always exists by the
    time this runs — see the module docstring for why that ordering is not
    optional.

    Raises `HTTPException(429)` when the caller's uid has exceeded its
    window — routed through the existing generic `StarletteHTTPException`
    handler in `app/errors.py`, so it never bypasses the one envelope shape.
    (That generic handler does not forward `HTTPException.headers`, so
    unlike Tier-1's `EdgeThrottleMiddleware` this path does not carry a
    `Retry-After` header — an accepted, minor gap: AC7 only requires
    per-principal bucket independence, not header parity with Tier-1.)

    Returns the same `Claims` it received, so a route can chain
    `Depends(require_user_quota)` in place of `Depends(require_auth)` and
    still receive the principal.
    """
    allowed, _retry_after_seconds = user_quota_limiter.check(claims.uid)
    if not allowed:
        log.warning(
            "per-user rate limit exceeded",
            operation="auth.rate_limit",
            user_id=claims.uid,
        )
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please slow down and try again shortly.",
        )
    return claims


def register_middleware(app: FastAPI) -> None:
    """Register the middleware stack in the correct order.

    Starlette applies middleware in reverse of add order (the last one
    added wraps everything added before it), so the calls below are ordered
    innermost-first to produce the outer-to-inner execution order documented
    in this module's docstring.
    """
    app.add_middleware(EdgeThrottleMiddleware, limiter=analyze_rate_limiter)
    app.add_middleware(CORSMiddleware, **build_cors_kwargs())
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestContextMiddleware)
