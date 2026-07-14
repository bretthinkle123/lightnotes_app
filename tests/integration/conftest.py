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

from app.middleware import analyze_rate_limiter


@pytest.fixture(autouse=True)
def reset_analyze_rate_limiter():
    """Clear the shared in-process rate-limit state before each test."""
    analyze_rate_limiter.reset()
    yield
    analyze_rate_limiter.reset()
