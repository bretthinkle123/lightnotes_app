"""Integration tests for the auth boundary (AC12) — `require_auth` wired
through the REAL middleware + error-handler stack, exercised over HTTP.

No route in the shipped app consumes `require_auth` yet (T3's own
constraint — routes are wired starting T4), so these tests register a
stand-in protected route on a scratch app built with the SAME
`register_middleware`/`register_error_handlers` functions app.main uses
(the identical pattern tests/test_middleware.py already established for
`/api/photos/{id}/rerun`), proving the guard's own behavior independent of
which route eventually mounts it.

Every case here runs against the REAL `verify_id_token` — never a mock —
because mocking the thing under test would only prove the mock works.
That's safe entirely offline: `firebase-admin` validates `exp`/`aud`/`iss`
locally from the token's own claims in emulator mode, with no network call
(AC34) — see app/auth/firebase.py's docstring for the one library gap
(missing `exp` enforcement) this app's own facade closes.
"""

import base64
import json
import time
import uuid

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.auth import Claims, require_auth
from app.auth.firebase import reset_for_tests
from app.errors import register_error_handlers
from app.main import app as main_app
from app.middleware import register_middleware


@pytest.fixture(autouse=True)
def _emulator_mode(monkeypatch):
    """Emulator mode with no real emulator process — see
    tests/test_auth_guards.py's identical fixture for why this is safe and
    offline. Also resets the Tier-1 rate limiter so an unrelated test's
    bucket state can't leak into these (mirrors
    tests/integration/conftest.py's own reset)."""
    monkeypatch.setenv("FIREBASE_AUTH_EMULATOR_HOST", "127.0.0.1:9099")
    monkeypatch.delenv("FIREBASE_PROJECT_ID", raising=False)
    reset_for_tests()
    yield
    reset_for_tests()


def _b64url(data: dict) -> str:
    """Base64url-encode a dict with no padding — the JWT segment shape."""
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def _make_token(
    *,
    uid: str = "test-uid",
    aud: str = "demo-lightnotes",
    iss: str = "https://securetoken.google.com/demo-lightnotes",
    exp_delta_seconds: int = 3600,
) -> str:
    """Hand-craft an unsigned (alg: none) JWT — accepted by
    `firebase_admin.auth.verify_id_token` in emulator mode, which skips
    signature verification by design (plan.md "Auth"). Differs from the
    correctly-scoped token ONLY in the field a given test cares about, which
    is what makes the rejection cases non-vacuous against the positive
    control below."""
    header = {"alg": "none", "typ": "JWT"}
    now = int(time.time())
    payload = {"iss": iss, "aud": aud, "sub": uid, "iat": now, "exp": now + exp_delta_seconds}
    return f"{_b64url(header)}.{_b64url(payload)}."


def _scratch_app() -> FastAPI:
    """A throwaway app wired with the SAME registration functions app.main
    uses (register_middleware / register_error_handlers), plus one stand-in
    route protected by the real `require_auth` — proving the guard's
    behavior over HTTP without needing a real route to already exist."""
    app = FastAPI()
    register_middleware(app)
    register_error_handlers(app)

    @app.get("/protected")
    async def protected(claims: Claims = Depends(require_auth)):
        return {"uid": claims.uid}

    return app


@pytest.fixture
def client():
    """A fresh scratch-app client per test — cheap, and avoids any
    cross-test module-level app state."""
    return TestClient(_scratch_app())


# ---------------------------------------------------------------------------
# AC12 — missing / garbage / expired -> 401
# ---------------------------------------------------------------------------


def test_401_across_all_routes(client):
    """Missing, garbage, and expired tokens are all rejected with 401 and
    the one safe envelope shape — no exception internals, a requestId
    present."""
    cases = {
        "missing": None,
        "garbage": "not-a-jwt-at-all",
        "expired": _make_token(exp_delta_seconds=-3600),
    }
    for case_name, token in cases.items():
        headers = {"Authorization": f"Bearer {token}"} if token is not None else {}

        response = client.get("/protected", headers=headers)

        assert response.status_code == 401, f"{case_name} token must be rejected with 401"
        body = response.json()
        assert "error" in body, f"{case_name} response is missing the envelope shape"
        assert "requestId" in body["error"]
        assert "Traceback" not in json.dumps(body), f"{case_name} response leaked exception internals"


# ---------------------------------------------------------------------------
# AC12 — wrong-aud / wrong-iss -> 401, the load-bearing cases in this design
# ---------------------------------------------------------------------------


def test_wrong_audience_token_rejected_401(client):
    """A token minted for a different project (`aud` mismatch) is rejected
    — signature verification is skipped in emulator mode, so `aud` is what
    actually carries this boundary (plan.md "Auth")."""
    token = _make_token(aud="demo-someone-elses-project")

    response = client.get("/protected", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401


def test_wrong_issuer_token_rejected_401(client):
    """A token from a different issuer (`iss` mismatch) is rejected — the
    other half of the load-bearing check in emulator mode."""
    token = _make_token(iss="https://securetoken.google.com/demo-someone-elses-project")

    response = client.get("/protected", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401


def test_string_exp_token_yields_401_not_500(client):
    """A forged token whose `exp` is a JSON STRING must yield the uniform 401
    envelope, never a 500. In emulator mode the SDK skips exp validation, so
    the string exp reaches this app's own facade check; a non-numeric exp fed
    to `exp < time.time()` raises `TypeError`, which `require_auth` (catches
    only InvalidTokenError) would let escape as a 500 — an unhandled-crash
    oracle. The facade must classify a non-numeric exp as an invalid token."""
    header = {"alg": "none", "typ": "JWT"}
    now = int(time.time())
    payload = {
        "iss": "https://securetoken.google.com/demo-lightnotes",
        "aud": "demo-lightnotes",
        "sub": "test-uid",
        "iat": now,
        "exp": "9999999999",  # a STRING, not a number
    }
    token = f"{_b64url(header)}.{_b64url(payload)}."

    response = client.get("/protected", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401, "a non-numeric exp must be a 401, not a 500"
    body = response.json()
    assert body["error"]["code"] == "unauthorized"
    assert "requestId" in body["error"]
    assert "Traceback" not in json.dumps(body)


# ---------------------------------------------------------------------------
# AC12 — the positive control: same token shape, correctly scoped -> 200
# ---------------------------------------------------------------------------


def test_correctly_scoped_token_accepted(client):
    """A correctly-scoped token (right `aud`, right `iss`, not expired) IS
    accepted — same token shape as the two rejection tests above, differing
    only in the field each cares about. Without this, a wrong-`aud`/
    wrong-`iss` test that passed because the token was malformed for some
    unrelated reason would prove nothing (plan.md "Auth")."""
    token = _make_token(uid="uid-should-flow-through")

    response = client.get("/protected", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {"uid": "uid-should-flow-through"}


# ---------------------------------------------------------------------------
# AC28 — every param-less endpoint rejects an unknown query param with 422
# (the F4-01 escape shape: an endpoint that declares nothing checks nothing)
# ---------------------------------------------------------------------------


def test_unknown_query_params_rejected_422(tiny_jpeg_bytes):
    """Every NO-PARAMS endpoint acceptance.md's AC28 names
    (`/analyze`, `GET /api/photos/{id}`, `/image`, `DELETE /api/photos/{id}`,
    `DELETE /api/account`) rejects an unknown query param with 422 —
    against the REAL app (`app.main.app`), authenticated via the module-wide
    default test seam (tests/integration/conftest.py).

    Uses a photo id that doesn't even exist: FastAPI resolves query-param
    validation (`extra='forbid'` bound via `Query()`) BEFORE the route body
    ever runs, so a genuinely nonexistent photo still gets 422 here, not
    404 — proving the rejection comes from the query-param contract itself,
    not from business logic that happens to also reject the request.
    """
    real_client = TestClient(main_app)
    nonexistent_photo_id = uuid.uuid4()

    cases = [
        ("POST", "/analyze?debug=1", {"files": {"file": ("p.jpg", tiny_jpeg_bytes, "image/jpeg")}}),
        ("GET", f"/api/photos/{nonexistent_photo_id}?debug=1", {}),
        ("GET", f"/api/photos/{nonexistent_photo_id}/image?debug=1", {}),
        ("DELETE", f"/api/photos/{nonexistent_photo_id}?debug=1", {}),
        ("DELETE", "/api/account?debug=1", {"json": {"confirm": "DELETE MY ACCOUNT"}}),
    ]
    for method, path, kwargs in cases:
        response = real_client.request(method, path, **kwargs)
        assert response.status_code == 422, (
            f"{method} {path} returned {response.status_code}, expected 422"
        )
        assert response.json()["error"]["code"] == "validation_failed"
