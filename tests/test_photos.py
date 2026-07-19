"""Unit tests for app/services/photos.py's config parsing — the fail-closed
LIGHTNOTES_MAX_PHOTOS_PER_USER parse (mirrors app/services/budget.py's
_daily_cap() precedent, tested the same way in tests/test_budget.py).

The DB-touching behavior (count/persist/cap enforcement) is covered at the
integration tier (tests/integration/test_persist_on_analyze.py), where a
real SQLite connection is cheap and the FK/transaction semantics matter;
this file only isolates the pure config-parsing branches.
"""

import pytest

from app.services.photos import DEFAULT_MAX_PHOTOS_PER_USER, _max_photos_per_user


def test_max_photos_defaults_when_unset(monkeypatch):
    """No LIGHTNOTES_MAX_PHOTOS_PER_USER set -> the default (100)."""
    monkeypatch.delenv("LIGHTNOTES_MAX_PHOTOS_PER_USER", raising=False)

    assert _max_photos_per_user() == DEFAULT_MAX_PHOTOS_PER_USER


def test_max_photos_honors_an_explicit_positive_value(monkeypatch):
    """A well-formed positive integer is honored literally."""
    monkeypatch.setenv("LIGHTNOTES_MAX_PHOTOS_PER_USER", "7")

    assert _max_photos_per_user() == 7


@pytest.mark.parametrize("malformed_value", ["banana", "", "1.5", "1e3"])
def test_max_photos_falls_back_to_default_on_malformed_value(monkeypatch, malformed_value):
    """An unparseable value falls back to the default rather than crashing
    or being treated as unlimited."""
    monkeypatch.setenv("LIGHTNOTES_MAX_PHOTOS_PER_USER", malformed_value)

    assert _max_photos_per_user() == DEFAULT_MAX_PHOTOS_PER_USER


@pytest.mark.parametrize("non_positive_value", ["0", "-1", "-100"])
def test_max_photos_falls_back_to_default_on_non_positive_value(monkeypatch, non_positive_value):
    """Zero or negative never disables the cap (unlike the daily Claude
    cap, where 0 is a deliberate kill switch) — a photo-storage cap of 0
    would refuse every upload with no way to tell that apart from a
    misconfiguration, so it falls back to the safe default instead."""
    monkeypatch.setenv("LIGHTNOTES_MAX_PHOTOS_PER_USER", non_positive_value)

    assert _max_photos_per_user() == DEFAULT_MAX_PHOTOS_PER_USER
