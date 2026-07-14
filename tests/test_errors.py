"""Unit tests for app/errors.py — the single error-envelope facade.

Covers the exception-handler branches not already exercised by
tests/integration/test_health.py's forced-exception test: AnalysisUnavailable
(AC5's 503 mapping), FastAPI's own RequestValidationError, and both branches
of the StarletteHTTPException handler (404 vs. any other status).
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import AnalysisUnavailable, register_error_handlers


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
