"""Integration tests for the Claude daily call cap (plan.md "Spend
control", Layer 3) — the operator's hard bill-protection requirement.

Exercises the real request pipeline end-to-end through `POST /analyze` (and,
as of T6, `POST /api/photos/{id}/rerun`), mocking only the raw
`anthropic.Anthropic` SDK constructor (never `generate_recipe` itself), so
the budget reservation inside `app/services/anthropic_client.py:generate_recipe`
runs for real on every test here — proving the cap is live on the actual
call path, not just at the unit level (tests/test_budget.py).

Covers AC8, AC9 (both halves: `/analyze` and re-run share one counter with
no second reservation call site), AC10, and AC11. AC37 (the sole-chokepoint
tree-scan) lives in tests/test_budget.py.
"""

import datetime
import sqlite3
from dataclasses import dataclass
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.schemas import RecipeResponse
from app.services import anthropic_client, blobs, photos

client = TestClient(app)


@pytest.fixture(autouse=True)
def anthropic_key_set(monkeypatch):
    """Every test here needs a configured key so the pipeline reaches the
    budget reservation at all."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")


@dataclass
class _FakeParsedResponse:
    """Stand-in for anthropic's ParsedMessage — exposes just .parsed_output."""

    parsed_output: RecipeResponse


def _install_fake_sdk(monkeypatch, sample_recipe_response=None, side_effect=None) -> MagicMock:
    """Patch the raw `anthropic.Anthropic` constructor — NOT
    `generate_recipe` — so the budget reservation inside `generate_recipe`
    runs for real while no network call is ever made. Returns the mock
    client instance so a test can assert on how (or whether) it was called.
    """
    fake_client = MagicMock()
    if side_effect is not None:
        fake_client.messages.parse.side_effect = side_effect
    else:
        fake_client.messages.parse.return_value = _FakeParsedResponse(
            parsed_output=sample_recipe_response
        )
    monkeypatch.setattr(
        anthropic_client.anthropic, "Anthropic", MagicMock(return_value=fake_client)
    )
    return fake_client


def _post_analyze(file_bytes: bytes, filename: str = "photo.jpg"):
    """One minimal multipart POST to /analyze."""
    return client.post(
        "/analyze", files={"file": (filename, file_bytes, "image/jpeg")}
    )


def _today_budget_row():
    """Read today's UTC row from claude_call_budget directly, for
    assertions the HTTP response can't express (the durable call count)."""
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    return db.get_connection().execute(
        "SELECT calls FROM claude_call_budget WHERE day = ?", (today,)
    ).fetchone()


def _seed_photo_for_default_test_uid(image_bytes: bytes) -> str:
    """Persist one photo owned by the module-wide default test uid
    (tests/integration/conftest.py's autouse auth-override seam), so a
    rerun test can hit a real, owned photo without also overriding auth.
    `image_bytes` must be a genuinely decodable image (rerun re-decodes the
    stored blob for real) — callers pass the `tiny_jpeg_bytes` fixture."""
    from tests.integration.conftest import DEFAULT_TEST_UID

    photo_id = blobs.new_photo_id()
    path = blobs.blob_path(DEFAULT_TEST_UID, photo_id, "jpg")
    blobs.write_blob(path, image_bytes)
    photos.persist_analysis(
        DEFAULT_TEST_UID,
        photo_id=photo_id,
        display_filename="photo.jpg",
        extension="jpg",
        byte_size=len(image_bytes),
        created_at="2026-01-01T00:00:00+00:00",
        result_id=blobs.new_photo_id(),
        focal="auto",
        light="auto",
        result_json='{"headerNote":"h","opener":"o","vibes":{"natural":{"intro":"i","sections":'
        '[{"label":"l","segs":[{"t":"t"}]},{"label":"l","segs":[{"t":"t"}]},{"label":"l","segs":[{"t":"t"}]}]},'
        '"contrast":{"intro":"i","sections":[{"label":"l","segs":[{"t":"t"}]},{"label":"l","segs":[{"t":"t"}]},'
        '{"label":"l","segs":[{"t":"t"}]}]},"cinematic":{"intro":"i","sections":[{"label":"l","segs":[{"t":"t"}]},'
        '{"label":"l","segs":[{"t":"t"}]},{"label":"l","segs":[{"t":"t"}]}]},"film":{"intro":"i","sections":'
        '[{"label":"l","segs":[{"t":"t"}]},{"label":"l","segs":[{"t":"t"}]},{"label":"l","segs":[{"t":"t"}]}]}},'
        '"file":"photo.jpg","date":"1 Jan 2026"}',
    )
    return photo_id


def _post_rerun(photo_id: str):
    """One minimal POST to /api/photos/{id}/rerun with no body."""
    return client.post(f"/api/photos/{photo_id}/rerun", json=None)


# ---------------------------------------------------------------------------
# AC8 — the (cap+1)-th call is refused with the daily_cap_reached envelope
# ---------------------------------------------------------------------------


def test_cap_exceeded_returns_429_envelope(monkeypatch, tiny_jpeg_bytes, sample_recipe_response):
    """The (cap+1)-th Claude call on a UTC day returns 429
    `daily_cap_reached` and makes NO SDK call at all."""
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "1")
    fake_client = _install_fake_sdk(monkeypatch, sample_recipe_response)

    first_response = _post_analyze(tiny_jpeg_bytes)
    assert first_response.status_code == 200
    assert fake_client.messages.parse.call_count == 1

    second_response = _post_analyze(tiny_jpeg_bytes)

    assert second_response.status_code == 429
    assert second_response.json()["error"]["code"] == "daily_cap_reached"
    assert fake_client.messages.parse.call_count == 1, "no second SDK call was made"


# ---------------------------------------------------------------------------
# AC9 — re-run counts against the SAME counter as /analyze, no second
# reservation call site
# ---------------------------------------------------------------------------


def test_rerun_counts_against_same_cap(monkeypatch, tiny_jpeg_bytes, sample_recipe_response):
    """An `/analyze` call and a `/rerun` call on the SAME UTC day increment
    the SAME counter — proving re-run shares the one chokepoint rather than
    reserving separately (AC9). The re-run target is seeded directly
    through the service layer (no Claude call of its own — persist_analysis
    is a pure DB write), so the ONLY calls counted are the real `/analyze`
    call and the real `/rerun` call this test makes."""
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "5")
    fake_client = _install_fake_sdk(monkeypatch, sample_recipe_response)
    photo_id = _seed_photo_for_default_test_uid(tiny_jpeg_bytes)
    assert _today_budget_row() is None, "seeding via persist_analysis directly makes no Claude call"

    analyze_response = _post_analyze(tiny_jpeg_bytes)
    assert analyze_response.status_code == 200
    assert fake_client.messages.parse.call_count == 1
    assert _today_budget_row()["calls"] == 1

    rerun_response = _post_rerun(photo_id)

    assert rerun_response.status_code == 200
    assert fake_client.messages.parse.call_count == 2
    assert _today_budget_row()["calls"] == 2, "the rerun call must increment the SAME counter"


def test_rerun_refused_when_cap_reached(monkeypatch, tiny_jpeg_bytes, sample_recipe_response):
    """Once the daily cap is already exhausted (by an `/analyze` call), a
    subsequent re-run is ALSO refused with 429 `daily_cap_reached` and makes
    no SDK call — the shared counter, not a separate re-run budget."""
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "1")
    fake_client = _install_fake_sdk(monkeypatch, sample_recipe_response)
    photo_id = _seed_photo_for_default_test_uid(tiny_jpeg_bytes)

    analyze_response = _post_analyze(tiny_jpeg_bytes)
    assert analyze_response.status_code == 200
    assert fake_client.messages.parse.call_count == 1
    assert _today_budget_row()["calls"] == 1

    rerun_response = _post_rerun(photo_id)

    assert rerun_response.status_code == 429
    assert rerun_response.json()["error"]["code"] == "daily_cap_reached"
    assert fake_client.messages.parse.call_count == 1, "no SDK call was made for the refused rerun"


def test_cap_zero_refuses_all(monkeypatch, tiny_jpeg_bytes, sample_recipe_response):
    """An explicit cap of 0 refuses EVERY call, including the first of a
    brand-new day — the kill-switch case."""
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "0")
    fake_client = _install_fake_sdk(monkeypatch, sample_recipe_response)

    response = _post_analyze(tiny_jpeg_bytes)

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "daily_cap_reached"
    fake_client.messages.parse.assert_not_called()


# ---------------------------------------------------------------------------
# AC10 — fail-closed on a budget-store error, before any SDK call
# ---------------------------------------------------------------------------


def test_budget_store_error_refuses_before_call(monkeypatch, tiny_jpeg_bytes, sample_recipe_response):
    """A budget-store error refuses the request (503) and makes NO SDK
    call — the reservation sits strictly before the paid call, so a store
    failure can never fall through to an uncounted call."""
    from app.services import budget as budget_module

    def _broken_transaction():
        raise sqlite3.OperationalError("simulated store failure")

    monkeypatch.setattr(budget_module, "transaction", _broken_transaction)
    fake_client = _install_fake_sdk(monkeypatch, sample_recipe_response)

    response = _post_analyze(tiny_jpeg_bytes)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "budget_unavailable"
    fake_client.messages.parse.assert_not_called()


# ---------------------------------------------------------------------------
# AC11 — durable across restart, and attempts (not successes) are counted
# ---------------------------------------------------------------------------


def test_count_survives_restart(monkeypatch, tmp_path, tiny_jpeg_bytes, sample_recipe_response):
    """The counter lives in SQLite, not process memory: closing every
    cached connection (simulating a process restart) and reopening the
    SAME on-disk file preserves the prior count."""
    db_path = tmp_path / "lightnotes.db"
    monkeypatch.setenv("LIGHTNOTES_DB_PATH", str(db_path))
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "5")
    db.reset_for_tests()

    _install_fake_sdk(monkeypatch, sample_recipe_response)
    assert _post_analyze(tiny_jpeg_bytes).status_code == 200

    # Simulate a restart: close every cached connection so the next
    # get_connection() call must re-open the file from disk, not reuse an
    # in-memory handle from before.
    db.reset_for_tests()

    _install_fake_sdk(monkeypatch, sample_recipe_response)
    assert _post_analyze(tiny_jpeg_bytes).status_code == 200

    row = _today_budget_row()
    assert row["calls"] == 2


def test_failed_call_still_consumes_budget(monkeypatch, tiny_jpeg_bytes):
    """A Claude call that raises is still counted — the reservation runs
    BEFORE the SDK call and is never refunded on failure, so a
    reliably-failing loop cannot bypass the cap."""
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "5")
    _install_fake_sdk(monkeypatch, side_effect=RuntimeError("simulated Claude failure"))

    # raise_server_exceptions=False: the SDK error here is deliberately
    # unhandled by any domain-specific error type, so app/errors.py's
    # catch-all maps it to a generic 500 — this client setting is what lets
    # the test observe that response instead of the exception re-raising
    # through the test client (see tests/integration/test_health.py's
    # scratch-app tests for the same pattern).
    non_raising_client = TestClient(app, raise_server_exceptions=False)
    response = non_raising_client.post(
        "/analyze", files={"file": ("photo.jpg", tiny_jpeg_bytes, "image/jpeg")}
    )

    assert response.status_code == 500  # unhandled SDK error -> the generic safe envelope
    row = _today_budget_row()
    assert row["calls"] == 1, "the attempt must be counted even though the call itself failed"
