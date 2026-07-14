"""Unit tests for the app.main skeleton (T1).

T5 owns the full integration suite for /health (security headers, error
envelope, etc. — tests/integration/test_health.py). This file only covers
T1's own contract: the module imports cleanly and /health answers 200
without ANTHROPIC_API_KEY set, since main.py is the CI/smoke import target.
"""

import importlib

from fastapi.testclient import TestClient


def test_import_app_main_succeeds():
    """app.main must import without raising — the CI + smoke-check target."""
    module = importlib.import_module("app.main")
    assert hasattr(module, "app")


def test_health_returns_200_without_api_key(monkeypatch):
    """/health must be answerable with ANTHROPIC_API_KEY unset (smoke target)."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from app.main import app

    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
