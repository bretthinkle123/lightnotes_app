"""Integration tests for the app-wide HTTP edge (T5): the served app,
security headers, the error envelope, and the Tier-1 /analyze rate limit.

Covers AC4 (/health key-independent), AC7 (rate limit), AC8-serve (served
SPA shell), AC13 (ASVS-relevant error/header behavior, verification
delegated to security), AC14 (DAST-1 — /openapi.json lists both routes).
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import register_error_handlers
from app.main import app
from app.middleware import (
    ANALYZE_RATE_LIMIT,
    SECURITY_HEADERS,
    register_middleware,
)

client = TestClient(app)


# ---------------------------------------------------------------------------
# /health — key-independent (AC4)
# ---------------------------------------------------------------------------


def test_health_returns_200_with_key_unset(monkeypatch):
    """/health answers 200 even with ANTHROPIC_API_KEY unset — the
    smoke-check contract."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_ignores_unknown_query_params():
    """/health is the one endpoint plan.md's validation-contract table
    explicitly documents as an exception to "unknown query params rejected
    422" (F4-01): "N/A with rationale: public liveness probe, no data
    surface — extra query params are ignored and expose nothing; returns
    200 regardless." Unlike /analyze (which declares an explicit
    extra="forbid" reject), /health has no params model, so this pins the
    documented alternative rather than leaving it unasserted."""
    response = client.get("/health?bogus=1&another=2")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ---------------------------------------------------------------------------
# GET / — the served SPA shell (AC8-serve)
# ---------------------------------------------------------------------------


def test_root_serves_the_spa_shell():
    """GET / returns the static index.html shell, served by the app itself
    (not an external static host)."""
    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "LightNotes" in response.text


# ---------------------------------------------------------------------------
# GET /openapi.json — DAST-1 served-schema readiness (AC14)
# ---------------------------------------------------------------------------


def test_openapi_schema_lists_both_routes():
    """The served OpenAPI schema tracks the implemented routes — required
    for DAST-1 readiness (dast-conventions), independent of any auth
    context since both endpoints are unauthenticated."""
    response = client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/analyze" in paths
    assert "/health" in paths


# ---------------------------------------------------------------------------
# Security headers on every response
# ---------------------------------------------------------------------------


def test_security_headers_present_on_success_response():
    """Every declared security header is present on a normal 200 response."""
    response = client.get("/health")

    for header_name, header_value in SECURITY_HEADERS.items():
        assert response.headers.get(header_name) == header_value


def test_csp_img_src_literally_allows_self_data_and_blob():
    """The served Content-Security-Policy's `img-src` directive must
    literally permit `'self'`, `data:`, AND `blob:`. `blob:` is
    load-bearing: the frontend's `AuthorizedImage` renders every private
    photo through `URL.createObjectURL()` (a `blob:` URL), which
    `img-src 'self' data:` alone would block — every history thumbnail and
    the detail image would silently fail the CSP.

    Asserts the LITERAL sources parsed out of the served header on a real
    response — deliberately NOT a comparison against the SECURITY_HEADERS
    constant (the header-set test above already does that, so it would
    self-ratify a wrong value). This pins the actual directive shape."""
    response = client.get("/health")

    csp = response.headers["Content-Security-Policy"]
    img_src_directive = next(
        directive.strip()
        for directive in csp.split(";")
        if directive.strip().startswith("img-src")
    )
    sources = img_src_directive.split()[1:]  # drop the "img-src" name itself

    assert "'self'" in sources
    assert "data:" in sources
    assert "blob:" in sources


def test_csp_script_src_literally_allows_self_and_apis_google():
    """The served `script-src` must literally permit exactly `'self'` and
    `https://apis.google.com` — the Firebase sign-in helper (option A):
    firebase-auth-compat's `signInWithPopup` loads Google's gapi client from
    apis.google.com. `'self'` alone would block it and sign-in would fail.

    Asserts the LITERAL sources parsed out of the served header on a real
    response (mirrors the img-src test above) — deliberately NOT a comparison
    against the SECURITY_HEADERS constant, so this can't self-ratify a wrong
    value. Exact-set assertion: no unexpected origin may creep in either."""
    response = client.get("/health")

    csp = response.headers["Content-Security-Policy"]
    script_src_directive = next(
        directive.strip()
        for directive in csp.split(";")
        if directive.strip().startswith("script-src")
    )
    sources = script_src_directive.split()[1:]  # drop the "script-src" name itself

    assert set(sources) == {"'self'", "https://apis.google.com"}


def test_csp_frame_src_literally_allows_self_emulator_and_apis_google():
    """The served `frame-src` must literally permit exactly `'self'`, both
    loopback spellings of the auth emulator (`http://127.0.0.1:9099` and
    `http://localhost:9099`), and `https://apis.google.com` — the origins
    `signInWithPopup` opens iframes to during the popup handshake (option A).
    Both loopback spellings are listed because CSP matches origins exactly.

    Parsed from the served header, constant-independent, exact-set — same
    shape as the script-src and img-src tests above."""
    response = client.get("/health")

    csp = response.headers["Content-Security-Policy"]
    frame_src_directive = next(
        directive.strip()
        for directive in csp.split(";")
        if directive.strip().startswith("frame-src")
    )
    sources = frame_src_directive.split()[1:]  # drop the "frame-src" name itself

    assert set(sources) == {
        "'self'",
        "http://127.0.0.1:9099",
        "http://localhost:9099",
        "https://apis.google.com",
    }


def test_security_headers_present_on_error_response():
    """Security headers are also set on error responses (a 404 here) — the
    headers middleware wraps the error envelope, not just success paths."""
    response = client.get("/this-route-does-not-exist")

    assert response.status_code == 404
    for header_name in SECURITY_HEADERS:
        assert header_name in response.headers


def test_security_headers_present_on_500_response():
    """An unhandled-exception 500 also carries the full security-header set.
    ServerErrorMiddleware builds that 500 OUTSIDE SecurityHeadersMiddleware,
    so the headers are stamped by the generic 500 handler itself
    (app/errors.py::_handle_unexpected). Exercised against a throwaway app
    wired with the SAME registration functions app.main uses, so this proves
    the real middleware + error-handler stack (the 404 test above only covers
    the header-middleware path; this covers the 500 path it can't reach)."""
    scratch_app = FastAPI()
    register_middleware(scratch_app)
    register_error_handlers(scratch_app)

    @scratch_app.get("/boom")
    async def boom():
        raise ValueError("some internal detail that must never reach the client")

    scratch_client = TestClient(scratch_app, raise_server_exceptions=False)
    response = scratch_client.get("/boom")

    assert response.status_code == 500
    for header_name, header_value in SECURITY_HEADERS.items():
        assert response.headers.get(header_name) == header_value


# ---------------------------------------------------------------------------
# The error envelope — forced exception -> generic 500, no stack (safe-error shape)
# ---------------------------------------------------------------------------


def test_unhandled_exception_maps_to_generic_500_envelope():
    """An unhandled exception anywhere in a route never reaches the client
    as a stack trace or raw exception message — only the fixed, safe
    envelope. Exercised against a throwaway app wired with the SAME
    registration functions app.main uses, so this proves the real
    middleware+error-handler stack (not a reimplementation of it)."""
    scratch_app = FastAPI()
    register_middleware(scratch_app)
    register_error_handlers(scratch_app)

    @scratch_app.get("/boom")
    async def boom():
        raise ValueError("some internal detail that must never reach the client")

    scratch_client = TestClient(scratch_app, raise_server_exceptions=False)
    response = scratch_client.get("/boom")

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal"
    assert "internal detail" not in body["error"]["message"]
    assert "ValueError" not in body["error"]["message"]
    assert "Traceback" not in response.text


def test_error_envelope_echoes_request_id():
    """Every error envelope carries a requestId so a user report ties back
    to a server log line."""
    response = client.get("/this-route-does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["requestId"]


# ---------------------------------------------------------------------------
# Tier-1 rate limit on /analyze — IP-burst -> 429 + Retry-After; /health exempt
# ---------------------------------------------------------------------------


def _post_analyze():
    """One minimal multipart POST to /analyze — content doesn't matter for
    the T5 stub handler, only that a request is made."""
    return client.post(
        "/analyze", files={"file": ("test.jpg", b"not a real image", "image/jpeg")}
    )


def test_analyze_burst_over_the_limit_returns_429_with_retry_after():
    """The (ANALYZE_RATE_LIMIT + 1)th request from one IP within the window
    is rejected with 429 and a Retry-After header."""
    for _ in range(ANALYZE_RATE_LIMIT):
        response = _post_analyze()
        assert response.status_code != 429

    response = _post_analyze()

    assert response.status_code == 429
    assert "Retry-After" in response.headers
    assert response.json()["error"]["code"] == "rate_limited"


def test_health_is_exempt_from_the_analyze_rate_limit():
    """/health never counts toward or is subject to the /analyze throttle —
    calling it many times in a row (well past ANALYZE_RATE_LIMIT) never 429s."""
    for _ in range(ANALYZE_RATE_LIMIT + 5):
        response = client.get("/health")
        assert response.status_code == 200


# ---------------------------------------------------------------------------
# Trace-id resolution
# ---------------------------------------------------------------------------


def test_request_with_amzn_trace_header_still_succeeds():
    """A request carrying an X-Amzn-Trace-Id header (the AWS-native trace
    propagation case) is handled without error — RequestContextMiddleware
    extracts the Root= segment instead of generating a new trace id."""
    response = client.get("/health", headers={"X-Amzn-Trace-Id": "Root=1-abc-def123"})

    assert response.status_code == 200
