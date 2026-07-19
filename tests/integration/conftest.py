"""Shared fixtures for the integration test tier.

The Tier-1 `/analyze` rate limiter (app/middleware.py) is a single
process-lifetime object, deliberately module-level so production code has
one shared limiter instance. Left unmanaged, one test's burst of `/analyze`
calls would leak hits into every other test that happens to call `/analyze`
later in the same pytest session (test order dependency, flaky failures).
This autouse fixture resets it before every integration test so each test
starts from a clean bucket regardless of run order.
"""

import pytest

from app.auth import Claims, require_auth
from app.main import app as main_app
from app.middleware import analyze_rate_limiter, user_quota_limiter

# One fixed uid for every integration test that doesn't care WHICH caller
# it is — a test that needs a SPECIFIC or a SECOND distinct uid (owner
# isolation, the photo cap) overrides `main_app.dependency_overrides[require_auth]`
# itself for the duration of that test, same seam, different value.
DEFAULT_TEST_UID = "test-uid-integration-default"


@pytest.fixture(autouse=True)
def reset_analyze_rate_limiter():
    """Clear the shared in-process rate-limit state before each test."""
    analyze_rate_limiter.reset()
    yield
    analyze_rate_limiter.reset()


@pytest.fixture(autouse=True)
def _default_authenticated_caller():
    """Authenticate every integration-tier request by default via the
    documented test seam (plan.md "Test strategy": `require_auth` is
    overridden via `app.dependency_overrides` to inject fake `Claims`) —
    never a mock of `require_auth` itself, so `require_user_quota`'s real
    per-uid throttle still runs for real on top of it.

    Also resets the Tier-2 limiter per test, for the identical reason
    `reset_analyze_rate_limiter` resets Tier-1: many tests share
    `DEFAULT_TEST_UID`, and its bucket would otherwise accumulate hits
    across the whole suite and start spuriously 429-ing unrelated tests.
    """
    user_quota_limiter.reset()
    main_app.dependency_overrides[require_auth] = lambda: Claims(uid=DEFAULT_TEST_UID)
    yield
    main_app.dependency_overrides.pop(require_auth, None)
    user_quota_limiter.reset()
