"""Unit-level regression tests for app/middleware.py — the request-context
correlation-id logging (RequestContextMiddleware) and the in-process rate
limiter's memory bounding (_InProcessRateLimiter).

These exercise paths the integration suite left uncovered: the "request
completed" log line's correlation ids (on both the success and the
exception path), and the rate limiter's eviction of expired keys.
"""

import structlog
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import register_error_handlers
from app.middleware import ANALYZE_RATE_LIMIT, _InProcessRateLimiter, analyze_rate_limiter, register_middleware
import app.middleware as middleware


def _capture_request_logs(run):
    """Run `run()` with the real structlog processor chain (so
    merge_contextvars still injects request-scoped fields) but capture each
    rendered event dict into a list instead of writing JSON to stdout."""
    captured: list[dict] = []

    def _capture(_, __, event_dict):
        captured.append(dict(event_dict))
        return ""

    original = structlog.get_config()["processors"]
    structlog.configure(processors=original[:-1] + [_capture])
    try:
        run()
    finally:
        structlog.configure(processors=original)
    return captured


def _scratch_app():
    """A throwaway app wired with the SAME registration functions app.main
    uses, so these tests prove the real middleware + error-handler stack."""
    app = FastAPI()
    register_middleware(app)
    register_error_handlers(app)

    @app.get("/ok")
    async def ok():
        return {"ok": True}

    @app.get("/boom")
    async def boom():
        raise ValueError("some internal detail that must never reach the client")

    return app


# ---------------------------------------------------------------------------
# Finding #1 — the "request completed" line must carry request_id/trace_id,
# and must still be emitted when the handler raises.
# ---------------------------------------------------------------------------


def test_completion_log_carries_correlation_ids_on_success():
    """The "request completed" line is emitted with request_id + trace_id
    still bound (the old code cleared contextvars first, so those ids were
    None on the completion line)."""
    client = TestClient(_scratch_app())

    events = _capture_request_logs(lambda: client.get("/ok"))

    completed = [e for e in events if e.get("event") == "request completed"]
    assert completed, "a completion log line must be emitted on success"
    entry = completed[-1]
    assert entry.get("request_id"), "completion line lost request_id"
    assert entry.get("trace_id"), "completion line lost trace_id"
    assert entry.get("status_code") == 200
    assert "duration_ms" in entry


def test_completion_log_emitted_on_exception_path_with_ids():
    """When the handler raises an unhandled exception, a completion/outcome
    line is STILL emitted (the old code put it after the try/finally, so it
    was skipped entirely on the exception path) and still carries the
    correlation ids and a latency figure."""
    client = TestClient(_scratch_app(), raise_server_exceptions=False)

    events = _capture_request_logs(lambda: client.get("/boom"))

    completed = [e for e in events if e.get("event") == "request completed"]
    assert completed, "a completion/outcome line must be emitted even on an exception"
    entry = completed[-1]
    assert entry.get("request_id"), "exception-path completion line lost request_id"
    assert entry.get("trace_id"), "exception-path completion line lost trace_id"
    assert entry.get("status_code") == 500
    assert "duration_ms" in entry


# ---------------------------------------------------------------------------
# Finding #3 — the in-process rate limiter must evict fully-expired keys so
# its dict cannot grow without bound as distinct IPs come and go.
# ---------------------------------------------------------------------------


def test_rate_limiter_evicts_keys_with_an_expired_window(monkeypatch):
    """A key whose only hits have aged out of the window is removed on the
    next sweep, so a stream of one-shot distinct IPs can't grow the dict
    unboundedly. Time is driven deterministically via a patched monotonic
    clock so the test never depends on wall-clock timing."""
    fake_now = [1000.0]
    monkeypatch.setattr(middleware.time, "monotonic", lambda: fake_now[0])

    limiter = _InProcessRateLimiter(limit=10, window_seconds=60)

    # First IP records a single hit at t=1000.
    limiter.check("1.2.3.4")
    assert "1.2.3.4" in limiter._hits_by_key

    # Advance past the window AND past the once-per-window sweep interval, so
    # the first IP's hit is now expired and a sweep is due.
    fake_now[0] = 1000.0 + 60 + 61

    # A different IP's request triggers the sweep.
    limiter.check("5.6.7.8")

    assert "1.2.3.4" not in limiter._hits_by_key, "expired key was not evicted (unbounded growth)"
    assert "5.6.7.8" in limiter._hits_by_key, "the new, active key must survive the sweep"


def test_rate_limiter_sweep_keeps_still_active_hits(monkeypatch):
    """The sweep trims expired hits but must KEEP a key that still has a hit
    inside the window — it evicts only fully-expired keys, never live ones."""
    fake_now = [1000.0]
    monkeypatch.setattr(middleware.time, "monotonic", lambda: fake_now[0])

    limiter = _InProcessRateLimiter(limit=10, window_seconds=60)

    limiter.check("1.2.3.4")  # hit at t=1000
    fake_now[0] = 1050.0
    limiter.check("1.2.3.4")  # hit at t=1050 (still no sweep — under a window apart)

    fake_now[0] = 1061.0
    limiter.check("5.6.7.8")  # triggers the sweep at t=1061 (window_start=1001)

    # The t=1000 hit is expired and dropped; the t=1050 hit is still live and kept.
    assert limiter._hits_by_key["1.2.3.4"] == [1050.0]


def test_rate_limiter_still_enforces_limit_for_active_key(monkeypatch):
    """The eviction sweep must not change the allow/deny behavior for an
    active key: 10 hits inside the window are allowed, the 11th is denied."""
    fake_now = [5000.0]
    monkeypatch.setattr(middleware.time, "monotonic", lambda: fake_now[0])

    limiter = _InProcessRateLimiter(limit=10, window_seconds=60)

    for _ in range(10):
        allowed, _retry = limiter.check("9.9.9.9")
        assert allowed

    allowed, retry_after = limiter.check("9.9.9.9")
    assert allowed is False
    assert retry_after >= 1


# ---------------------------------------------------------------------------
# AC6 — the Tier-1 throttle covers the PARAMETERIZED re-run path via a
# regex match, not exact-set membership (the bug class the operator is
# explicitly guarding against — plan.md "Spend control", Layer 1), and
# /health stays exempt.
# ---------------------------------------------------------------------------


def test_rerun_path_is_throttled():
    """The Tier-1 IP throttle also covers `/api/photos/{id}/rerun` — a
    parameterized path an exact-match frozenset would silently never
    match. The route doesn't exist yet (a later task adds it); a scratch
    app registers a stand-in at the same path shape to prove the
    middleware's own matching, independent of the real route."""
    analyze_rate_limiter.reset()
    app = FastAPI()
    register_middleware(app)
    register_error_handlers(app)

    @app.post("/api/photos/{photo_id}/rerun")
    async def rerun(photo_id: str):
        return {"ok": True}

    client = TestClient(app)
    for _ in range(ANALYZE_RATE_LIMIT):
        response = client.post("/api/photos/some-id/rerun")
        assert response.status_code != 429

    response = client.post("/api/photos/some-id/rerun")

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    analyze_rate_limiter.reset()


def test_health_never_throttled():
    """/health (the smoke/liveness probe) is never subject to the Tier-1
    throttle, matching api-edge-conventions' requirement that probe paths
    stay exempt — even after well more than the throttle limit's worth of
    requests."""
    analyze_rate_limiter.reset()
    app = FastAPI()
    register_middleware(app)
    register_error_handlers(app)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    client = TestClient(app)
    for _ in range(ANALYZE_RATE_LIMIT + 5):
        response = client.get("/health")
        assert response.status_code == 200
    analyze_rate_limiter.reset()
