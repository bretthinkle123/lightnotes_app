"""Integration tests for the deletion cascade — `DELETE /api/photos/{id}`
(AC23) and `DELETE /api/account` (AC24).

Every test mocks `app.auth.firebase.delete_user` at its single boundary
(the SAME seam the rest of this suite uses for `verify_id_token`-adjacent
calls) — unlike token verification, `delete_user` is a genuine Admin API
call routed to the emulator, so exercising it for real would need a live
emulator, violating AC34's "no test starts the emulator" posture.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.auth import Claims, require_auth
from app.main import app
from app.schemas import AnalysisResult, ChipSegment, Section, TextSegment, VibeContent, VibesBlock
from app.services import blobs, photos

client = TestClient(app)


def _authenticate_as(owner_uid: str) -> None:
    app.dependency_overrides[require_auth] = lambda: Claims(uid=owner_uid)


def _sample_result_json() -> str:
    """A schema-valid AnalysisResult serialized to JSON text — the exact
    shape `results.result_json` stores (local duplicate of
    test_history.py's identical helper)."""
    section = Section(label="Exposure", segs=[TextSegment(t="Try pulling"), ChipSegment(c="Shadows +15")])
    vibe = VibeContent(intro="A lovely soft morning shot.", sections=[section, section, section])
    result = AnalysisResult(
        headerNote="h",
        opener="o",
        file="photo.jpg",
        date="1 Jan 2026",
        vibes=VibesBlock(natural=vibe, contrast=vibe, cinematic=vibe, film=vibe),
    )
    return result.model_dump_json()


def _seed_photo(owner_uid: str, created_at: str = "2026-01-01T00:00:00+00:00") -> str:
    """Persist one photo (with one result version) directly through the
    service layer, bypassing HTTP."""
    photo_id = blobs.new_photo_id()
    path = blobs.blob_path(owner_uid, photo_id, "jpg")
    blobs.write_blob(path, b"fake-jpeg-bytes")
    photos.persist_analysis(
        owner_uid,
        photo_id=photo_id,
        display_filename="photo.jpg",
        extension="jpg",
        byte_size=15,
        created_at=created_at,
        result_id=blobs.new_photo_id(),
        focal="auto",
        light="auto",
        result_json=_sample_result_json(),
    )
    return photo_id


def _mock_delete_user(monkeypatch):
    """Patch the one boundary call `app.auth.firebase.delete_user` makes,
    at its call site in `app.routes.account` — returns a list the test can
    inspect for the uid(s) it was called with."""
    calls = []

    def _fake_delete_user(uid: str) -> None:
        calls.append(uid)

    monkeypatch.setattr("app.routes.account.firebase.delete_user", _fake_delete_user)
    return calls


def _photo_row(photo_id: str):
    return db.get_connection().execute(
        "SELECT * FROM photos WHERE id = ?", (photo_id,)
    ).fetchone()


def _result_rows_for(photo_id: str) -> list:
    return db.get_connection().execute(
        "SELECT * FROM results WHERE photo_id = ?", (photo_id,)
    ).fetchall()


def _user_row(uid: str):
    return db.get_connection().execute(
        "SELECT * FROM users WHERE uid = ?", (uid,)
    ).fetchone()


# ---------------------------------------------------------------------------
# AC23 — DELETE /api/photos/{id}
# ---------------------------------------------------------------------------


def test_delete_photo_removes_row_results_and_blob():
    """A successful delete removes the photos row, its results row(s), and
    the blob file — all three targets of AC23's cascade."""
    _authenticate_as("uid-delete-photo")
    photo_id = _seed_photo("uid-delete-photo")
    blob_file = blobs.blob_path("uid-delete-photo", photo_id, "jpg")
    assert blob_file.exists()

    response = client.delete(f"/api/photos/{photo_id}")

    assert response.status_code == 204
    assert _photo_row(photo_id) is None
    assert _result_rows_for(photo_id) == []
    assert not blob_file.exists()


def test_delete_photo_other_owners_unaffected():
    """Deleting one owner's photo leaves a DIFFERENT owner's photo (and
    blob) completely untouched."""
    other_photo_id = _seed_photo("uid-delete-photo-other")
    other_blob = blobs.blob_path("uid-delete-photo-other", other_photo_id, "jpg")

    _authenticate_as("uid-delete-photo-mine")
    my_photo_id = _seed_photo("uid-delete-photo-mine")

    response = client.delete(f"/api/photos/{my_photo_id}")

    assert response.status_code == 204
    assert _photo_row(other_photo_id) is not None
    assert other_blob.exists()


def test_delete_photo_cross_owner_returns_404():
    """Another owner's photo id returns 404 on delete too (AC14's
    uniformity, applied here) — never 403, and nothing is deleted."""
    victim_photo_id = _seed_photo("uid-delete-photo-victim")
    _authenticate_as("uid-delete-photo-attacker")

    response = client.delete(f"/api/photos/{victim_photo_id}")

    assert response.status_code == 404
    assert _photo_row(victim_photo_id) is not None, "the victim's photo must survive"


def test_delete_photo_nonexistent_returns_404():
    """A well-formed but nonexistent photo id returns 404, never a crash."""
    import uuid

    _authenticate_as("uid-delete-photo-404")

    response = client.delete(f"/api/photos/{uuid.uuid4()}")

    assert response.status_code == 404


def test_delete_photo_without_auth_returns_401():
    """The real delete-photo route rejects an unauthenticated caller."""
    photo_id = _seed_photo("uid-delete-photo-noauth")
    app.dependency_overrides.pop(require_auth, None)

    response = client.delete(f"/api/photos/{photo_id}")

    assert response.status_code == 401


def test_delete_photo_unknown_query_param_returns_422():
    """DELETE /api/photos/{id} declares no query parameters — an unknown
    one is rejected with 422 (AC28's NO-PARAMS row explicitly names this
    endpoint)."""
    _authenticate_as("uid-delete-photo-badquery")
    photo_id = _seed_photo("uid-delete-photo-badquery")

    response = client.delete(f"/api/photos/{photo_id}?debug=1")

    assert response.status_code == 422


# ---------------------------------------------------------------------------
# AC24 — DELETE /api/account
# ---------------------------------------------------------------------------


def test_account_delete_cascades_all_five_targets(monkeypatch):
    """A successful account delete removes: the caller's photos rows, their
    results rows, their blob DIRECTORY, their users row, and calls the
    emulator's delete_user with their uid — all five targets AC24 names.
    `claude_call_budget` (a sixth table, holding no user reference) is left
    untouched."""
    delete_user_calls = _mock_delete_user(monkeypatch)
    _authenticate_as("uid-delete-account")
    photo_id = _seed_photo("uid-delete-account")
    owner_directory = blobs.blob_path("uid-delete-account", photo_id, "jpg").parent
    assert owner_directory.exists()
    assert _user_row("uid-delete-account") is not None

    # Seed a claude_call_budget row so its survival is a real assertion, not
    # a vacuous "the empty table stayed empty" check.
    db.get_connection().execute(
        "INSERT INTO claude_call_budget (day, calls) VALUES ('2026-01-01', 3)"
    )
    db.get_connection().commit()

    response = client.request(
        "DELETE", "/api/account", json={"confirm": "DELETE MY ACCOUNT"}
    )

    assert response.status_code == 204
    assert _photo_row(photo_id) is None, "photos row must be gone"
    assert _result_rows_for(photo_id) == [], "results rows must be gone"
    assert not owner_directory.exists(), "the whole blob directory must be gone"
    assert _user_row("uid-delete-account") is None, "users row must be gone"
    assert delete_user_calls == ["uid-delete-account"], "the emulator user must be deleted"

    budget_row = db.get_connection().execute(
        "SELECT calls FROM claude_call_budget WHERE day = '2026-01-01'"
    ).fetchone()
    assert budget_row["calls"] == 3, "claude_call_budget holds no user reference and must be untouched"


def test_fk_cascade_actually_fires():
    """Isolates the FK mechanism specifically: deleting only the `users`
    row (via the service layer, not raw SQL) removes `photos` and
    `results` too — proving `PRAGMA foreign_keys=ON` is genuinely live on
    this connection, not merely declared in schema.sql (SQLite defaults it
    OFF per connection)."""
    photo_id = _seed_photo("uid-fk-cascade")
    assert _photo_row(photo_id) is not None
    assert _result_rows_for(photo_id) != []

    photos.delete_all_data_for_owner("uid-fk-cascade")

    assert _photo_row(photo_id) is None
    assert _result_rows_for(photo_id) == []


def test_account_delete_is_idempotent_on_retry(monkeypatch):
    """A retried delete-account (e.g. after a client-side timeout on a
    successful first attempt) succeeds again rather than erroring — the DB
    delete and the blob-directory removal both tolerate their target
    already being gone (an empty DELETE affects zero rows; a missing
    directory is a no-op — see their own unit tests for those two
    guarantees in isolation). `firebase.delete_user`'s own
    UserNotFoundError-swallowing is unit-tested directly in
    tests/test_auth_guards.py; here it's mocked as a plain success, since
    THIS test's job is proving the other two steps' idempotency, not
    re-proving the facade's."""
    _mock_delete_user(monkeypatch)
    _authenticate_as("uid-delete-account-retry")
    # Deliberately do NOT seed any photo/blob/user row — simulates the state
    # AFTER a first successful delete whose response the client never saw.

    response = client.request(
        "DELETE", "/api/account", json={"confirm": "DELETE MY ACCOUNT"}
    )

    assert response.status_code == 204


def test_delete_account_wrong_confirm_string_returns_422(monkeypatch):
    """A `confirm` value other than the exact typed string is rejected —
    the misclick-defense the typed confirmation exists for."""
    _mock_delete_user(monkeypatch)
    _authenticate_as("uid-delete-account-wrong-confirm")

    response = client.request("DELETE", "/api/account", json={"confirm": "delete my account"})

    assert response.status_code == 422


def test_delete_account_without_auth_returns_401(monkeypatch):
    """The real delete-account route rejects an unauthenticated caller."""
    _mock_delete_user(monkeypatch)
    app.dependency_overrides.pop(require_auth, None)

    response = client.request(
        "DELETE", "/api/account", json={"confirm": "DELETE MY ACCOUNT"}
    )

    assert response.status_code == 401


def test_delete_account_unknown_query_param_returns_422(monkeypatch):
    """DELETE /api/account declares no query parameters at all."""
    _mock_delete_user(monkeypatch)
    _authenticate_as("uid-delete-account-badquery")

    response = client.request(
        "DELETE", "/api/account?debug=1", json={"confirm": "DELETE MY ACCOUNT"}
    )

    assert response.status_code == 422
