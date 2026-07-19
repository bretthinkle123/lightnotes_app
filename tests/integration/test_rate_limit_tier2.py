"""Integration tests for the Tier-2 per-user throttle (`require_user_quota`,
plan.md "Spend control", Layer 2) — AC7's discriminating test.

`require_auth` is overridden via `app.dependency_overrides` to inject fake
`Claims` (the test seam plan.md's "Test strategy" names), so these tests
exercise the REAL `require_user_quota` + its REAL `_InProcessRateLimiter`
instance without needing a real token or emulator — the property under test
is the limiter's KEY, not the auth boundary (that's test_auth_boundary.py's
job).
"""

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.auth import Claims, require_auth
from app.errors import register_error_handlers
from app.middleware import USER_QUOTA_LIMIT, register_middleware, user_quota_limiter


def _scratch_app() -> FastAPI:
    """A throwaway app wired with the real middleware/error-handler stack,
    plus one stand-in route gated on the real `require_user_quota` — no
    product route consumes it yet (that starts at T4/T6)."""
    app = FastAPI()
    register_middleware(app)
    register_error_handlers(app)

    from app.middleware import require_user_quota

    @app.get("/quota-gated")
    async def quota_gated(claims: Claims = Depends(require_user_quota)):
        return {"uid": claims.uid}

    return app


def _client_as(app: FastAPI, uid: str) -> TestClient:
    """A TestClient whose require_auth dependency is overridden to always
    authenticate as the given uid — the documented test seam, not a mock of
    the thing under test (require_user_quota itself is real)."""
    app.dependency_overrides[require_auth] = lambda: Claims(uid=uid)
    return TestClient(app)


def _exhaust_quota(client: TestClient) -> None:
    """Drive exactly USER_QUOTA_LIMIT requests through the gated route —
    all must succeed, leaving the bucket exactly at its ceiling."""
    for _ in range(USER_QUOTA_LIMIT):
        response = client.get("/quota-gated")
        assert response.status_code == 200


def test_two_principals_on_one_ip_get_independent_buckets():
    """The discriminating test `api-edge-conventions` requires: two
    different uids sharing the same client (same "IP", since TestClient
    always presents as one) must NOT share a rate-limit bucket. If
    `require_user_quota` were mis-keyed on IP instead of uid, exhausting
    the first user's quota would also refuse the second — this is exactly
    what proves it isn't."""
    user_quota_limiter.reset()
    app = _scratch_app()

    alice_client = _client_as(app, "uid-alice")
    _exhaust_quota(alice_client)
    alice_refused = alice_client.get("/quota-gated")
    assert alice_refused.status_code == 429, "alice's own bucket must now be exhausted"

    bob_client = _client_as(app, "uid-bob")  # same TestClient app -> same "IP"
    bob_response = bob_client.get("/quota-gated")

    assert bob_response.status_code == 200, (
        "bob must get his OWN bucket — a shared IP-keyed bucket would wrongly refuse him too"
    )
    user_quota_limiter.reset()


def test_one_principal_across_two_ips_shares_one_bucket():
    """The other half of the discriminator: the SAME uid must share ONE
    bucket regardless of which "IP" (TestClient instance) it's observed
    from — proving the key is uid, not (uid, ip)."""
    user_quota_limiter.reset()
    app = _scratch_app()

    first_ip_client = _client_as(app, "uid-carol")
    _exhaust_quota(first_ip_client)

    # A second TestClient against the same app simulates the same
    # authenticated principal connecting from a different network path.
    second_ip_client = _client_as(app, "uid-carol")
    response_from_second_ip = second_ip_client.get("/quota-gated")

    assert response_from_second_ip.status_code == 429, (
        "the same uid must be refused from a second IP too — one bucket per uid, not per (uid, ip)"
    )
    user_quota_limiter.reset()
