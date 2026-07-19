"""Unit tests for app/errors.py — the single error-envelope facade.

Covers the exception-handler branches not already exercised by
tests/integration/test_health.py's forced-exception test: AnalysisUnavailable
(AC5's 503 mapping), FastAPI's own RequestValidationError, both branches of
the StarletteHTTPException handler (404 vs. any other status), and (AC29,
T8) the six new domain errors' central mapping: Unauthorized, NotFound,
ClaudeBudgetExceeded, BudgetUnavailable, PhotoLimitReached, and RerunFailed.
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db import DatabaseUnavailableError
from app.errors import (
    AnalysisUnavailable,
    NotFound,
    Unauthorized,
    register_error_handlers,
)
from app.services.budget import BudgetUnavailable, ClaudeBudgetExceeded
from app.services.photos import PhotoLimitReached
from app.services.rerun import RerunFailed


def _build_scratch_app() -> FastAPI:
    """A throwaway app wired with the real register_error_handlers, plus a
    few routes that deliberately trigger each exception-handler branch."""
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/unavailable")
    async def unavailable():
        raise AnalysisUnavailable("ANTHROPIC_API_KEY is not configured")

    @app.get("/needs-a-query-param")
    async def needs_a_query_param(required: int):
        return {"required": required}

    @app.get("/unauthorized")
    async def unauthorized():
        raise Unauthorized("token rejected for some internal reason never echoed")

    @app.get("/not-found")
    async def not_found():
        raise NotFound("photo abc123 not owned by this caller")

    @app.get("/daily-cap")
    async def daily_cap():
        raise ClaudeBudgetExceeded("2026-01-01", 50)

    @app.get("/budget-store-error")
    async def budget_store_error():
        raise BudgetUnavailable("the local call budget could not be reached")

    @app.get("/photo-limit")
    async def photo_limit():
        raise PhotoLimitReached("uid-123", 100)

    @app.get("/rerun-failed")
    async def rerun_failed():
        raise RerunFailed("the stored photo could not be read: /var/photos/uid/abc.jpg")

    @app.get("/db-unavailable")
    async def db_unavailable():
        raise DatabaseUnavailableError(
            "could not open the local database at 'var/lightnotes.db'"
        )

    return app


def test_analysis_unavailable_maps_to_503_envelope():
    """AC5: a missing-key-shaped domain error fails closed with a 503
    envelope, never a crash or a 4xx miscategorization."""
    client = TestClient(_build_scratch_app())

    response = client.get("/unavailable")

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "analysis_unavailable"
    assert "ANTHROPIC_API_KEY" not in body["error"]["message"]


def test_request_validation_error_maps_to_422_envelope():
    """A FastAPI/Pydantic request-validation failure (missing required
    query param here) maps to the one envelope shape, not FastAPI's default
    {"detail": [...]} body."""
    client = TestClient(_build_scratch_app())

    response = client.get("/needs-a-query-param")

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_failed"
    assert "requestId" in body["error"]


def test_http_exception_404_maps_to_not_found_code():
    """A route that genuinely doesn't exist maps to code 'not_found'."""
    client = TestClient(_build_scratch_app())

    response = client.get("/this-route-does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_http_exception_405_maps_to_http_error_code():
    """A wrong-method request (405) maps to the generic 'http_error' code —
    the StarletteHTTPException branch that isn't the 404 special case."""
    client = TestClient(_build_scratch_app())

    response = client.post("/unavailable")  # route only defines GET

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "http_error"


# ---------------------------------------------------------------------------
# AC29 — the six new domain errors all map centrally to the one envelope
# shape, with no exception type/message/stack/path ever reaching the client
# ---------------------------------------------------------------------------


def test_unauthorized_maps_to_401_envelope():
    """Unauthorized (app/auth/guards.py::require_auth) -> 401. The specific
    rejection reason passed to the exception is NEVER echoed to the client
    — an attacker learning why a token was rejected is an oracle."""
    client = TestClient(_build_scratch_app())

    response = client.get("/unauthorized")

    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "unauthorized"
    assert "internal reason" not in body["error"]["message"]
    assert "requestId" in body["error"]


def test_not_found_maps_to_404_envelope():
    """NotFound (cross-owner or nonexistent resource) -> 404 — the SAME
    code the generic StarletteHTTPException 404 branch already uses, so
    both paths produce an identical client-facing shape. The internal
    detail passed to the exception is never echoed (no photo id leak)."""
    client = TestClient(_build_scratch_app())

    response = client.get("/not-found")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert "abc123" not in body["error"]["message"]


def test_claude_budget_exceeded_still_maps_to_429_envelope():
    """ClaudeBudgetExceeded (T2) -> 429 daily_cap_reached — re-asserted
    here as part of AC29's complete six-error inventory, alongside the
    three errors T8 newly maps."""
    client = TestClient(_build_scratch_app())

    response = client.get("/daily-cap")

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "daily_cap_reached"


def test_budget_unavailable_still_maps_to_503_envelope():
    """BudgetUnavailable (T2) -> 503 — re-asserted here as part of AC29's
    complete six-error inventory."""
    client = TestClient(_build_scratch_app())

    response = client.get("/budget-store-error")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "budget_unavailable"


def test_photo_limit_reached_still_maps_to_409_envelope():
    """PhotoLimitReached (T4) -> 409 — re-asserted here as part of AC29's
    complete six-error inventory."""
    client = TestClient(_build_scratch_app())

    response = client.get("/photo-limit")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "photo_limit_reached"


def test_rerun_failed_maps_to_502_envelope():
    """RerunFailed (app/services/rerun.py — the stored blob could not be
    read) -> 502. The filesystem path passed to the exception is NEVER
    echoed to the client (STRIDE Info Disclosure: no filesystem path
    reaches the client on any route, plan.md's error-envelope invariant)."""
    client = TestClient(_build_scratch_app())

    response = client.get("/rerun-failed")

    assert response.status_code == 502
    body = response.json()
    assert body["error"]["code"] == "rerun_failed"
    assert "/var/photos" not in body["error"]["message"]


def test_database_unavailable_maps_to_503_envelope():
    """DatabaseUnavailableError (app/db — an unwritable/unopenable `var/`)
    maps centrally to a 503 `storage_unavailable` envelope, NOT a generic
    500 'internal'. The DB is only ever optional at process boot (AC1), so a
    DB-dependent route fails closed with a safe envelope. Parallel to
    BudgetUnavailable's 503. The filesystem path passed to the exception is
    never echoed to the client (STRIDE Info Disclosure)."""
    client = TestClient(_build_scratch_app())

    response = client.get("/db-unavailable")

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "storage_unavailable"
    assert "var/lightnotes.db" not in body["error"]["message"]
    assert "requestId" in body["error"]
