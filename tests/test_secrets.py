"""Unit tests for the secrets facade (app/config/secrets.py).

Covers T1 acceptance: get_secret raises loudly when the named env var is
absent, and returns the value when present — the only two behaviors the
facade promises.
"""

import pytest

from app.config.secrets import SecretNotConfiguredError, get_secret


def test_get_secret_returns_value_when_env_set(monkeypatch):
    """get_secret reads straight from the environment when the var is set."""
    monkeypatch.setenv("SOME_TEST_SECRET", "shh-its-a-secret")

    assert get_secret("SOME_TEST_SECRET") == "shh-its-a-secret"


def test_get_secret_raises_when_absent(monkeypatch):
    """Absence must fail loudly — never a hardcoded fallback or silent None."""
    monkeypatch.delenv("SOME_MISSING_SECRET", raising=False)

    with pytest.raises(SecretNotConfiguredError):
        get_secret("SOME_MISSING_SECRET")


def test_get_secret_raises_when_env_value_is_blank(monkeypatch):
    """An empty string is treated as absent, not a valid secret value."""
    monkeypatch.setenv("BLANK_TEST_SECRET", "")

    with pytest.raises(SecretNotConfiguredError):
        get_secret("BLANK_TEST_SECRET")
