"""Integration tests for `GET /api/photos` — the keyset-paginated photo
history list.

Covers AC17 (keyset pagination: LIMIT always present, stable under a
concurrent insert, invalid cursor rejected before it reaches SQL) and AC29
(a DB-layer error maps to the one generic envelope, never a leaked
exception/stack trace).
"""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.auth import Claims, require_auth
from app.main import app
from app.schemas import AnalysisResult, ChipSegment, Section, TextSegment, VibeContent, VibesBlock
from app.services import blobs, photos

client = TestClient(app)


def _authenticate_as(owner_uid: str) -> None:
    app.dependency_overrides[require_auth] = lambda: Claims(uid=owner_uid)


def _sample_result_json() -> str:
    """A schema-valid AnalysisResult serialized to JSON text — the exact
    shape `results.result_json` stores. Local duplicate rather than a
    shared fixture (matches this codebase's existing precedent of small
    per-file test helpers, e.g. test_analyze.py's own `_FakeRawPy`)."""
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


def _seed_photo(owner_uid: str, created_at: str, display_filename: str = "photo.jpg") -> str:
    """Persist one photo directly through the service layer (bypassing HTTP)
    so a test can control `created_at` precisely — needed for deterministic
    ordering/keyset-stability assertions. Mirrors what
    `app/routes/analyze.py::_persist_or_rollback` does for a real request."""
    photo_id = blobs.new_photo_id()
    path = blobs.blob_path(owner_uid, photo_id, "jpg")
    blobs.write_blob(path, b"fake-jpeg-bytes")
    photos.persist_analysis(
        owner_uid,
        photo_id=photo_id,
        display_filename=display_filename,
        extension="jpg",
        byte_size=15,
        created_at=created_at,
        result_id=blobs.new_photo_id(),
        focal="auto",
        light="auto",
        result_json=_sample_result_json(),
    )
    return photo_id


def _get_photos(**query_params):
    return client.get("/api/photos", params=query_params)


# ---------------------------------------------------------------------------
# AC17 — keyset pagination: newest first, LIMIT respected, cursor round-trips
# ---------------------------------------------------------------------------


def test_list_returns_newest_first_and_respects_limit():
    """Three photos, newest first, page size 2 -> exactly the two newest,
    plus a next_cursor for the remaining one."""
    _authenticate_as("uid-history-order")
    _seed_photo("uid-history-order", "2026-01-01T00:00:00+00:00", "oldest.jpg")
    _seed_photo("uid-history-order", "2026-01-02T00:00:00+00:00", "middle.jpg")
    _seed_photo("uid-history-order", "2026-01-03T00:00:00+00:00", "newest.jpg")

    response = _get_photos(limit=2)

    assert response.status_code == 200
    body = response.json()
    assert [photo["display_filename"] for photo in body["photos"]] == ["newest.jpg", "middle.jpg"]
    assert body["next_cursor"] is not None


def test_list_second_page_via_cursor_returns_the_remainder():
    """Following next_cursor from a full first page returns exactly the
    remaining (older) photo, with no further next_cursor."""
    _authenticate_as("uid-history-page2")
    _seed_photo("uid-history-page2", "2026-01-01T00:00:00+00:00", "oldest.jpg")
    _seed_photo("uid-history-page2", "2026-01-02T00:00:00+00:00", "middle.jpg")
    _seed_photo("uid-history-page2", "2026-01-03T00:00:00+00:00", "newest.jpg")

    first_page = _get_photos(limit=2).json()
    second_page = _get_photos(limit=2, cursor=first_page["next_cursor"]).json()

    assert [photo["display_filename"] for photo in second_page["photos"]] == ["oldest.jpg"]
    assert second_page["next_cursor"] is None


def test_default_limit_is_20_when_unspecified():
    """No `limit` given -> the default page size (20), not unbounded."""
    _authenticate_as("uid-history-default-limit")
    for index in range(25):
        _seed_photo(
            "uid-history-default-limit", f"2026-01-01T00:00:{index:02d}+00:00", f"p{index}.jpg"
        )

    response = _get_photos()

    assert response.status_code == 200
    assert len(response.json()["photos"]) == 20


def test_limit_over_50_is_rejected_422():
    """`limit` outside 1-50 is rejected at the schema boundary, never
    reaches the service layer."""
    response = _get_photos(limit=51)

    assert response.status_code == 422


def test_unknown_query_param_rejected_422():
    """`GET /api/photos` declares exactly `cursor`/`limit` — any other query
    param is rejected with 422 (AC28's NO-PARAMS discipline extended to a
    param-FUL endpoint: unknown extras still get 422 via `extra='forbid'`)."""
    response = _get_photos(cursor=None, debug="1")

    assert response.status_code == 422


# ---------------------------------------------------------------------------
# AC17 — page stability under a concurrent insert (the reason keyset beats
# OFFSET): a newer row inserted after page 1 was fetched must not shift or
# duplicate anything on page 2.
# ---------------------------------------------------------------------------


def test_pages_are_stable_under_concurrent_insert():
    """Fetch page 1 (the 2 newest of 3), THEN insert a brand-new photo
    (newer than all three), THEN fetch page 2 using page 1's cursor — the
    new photo must not appear on page 2, and page 2 must be exactly the
    single remaining original photo, unaffected by the insert."""
    _authenticate_as("uid-history-concurrent")
    _seed_photo("uid-history-concurrent", "2026-01-01T00:00:00+00:00", "oldest.jpg")
    _seed_photo("uid-history-concurrent", "2026-01-02T00:00:00+00:00", "middle.jpg")
    _seed_photo("uid-history-concurrent", "2026-01-03T00:00:00+00:00", "newest.jpg")

    first_page = _get_photos(limit=2).json()
    assert [p["display_filename"] for p in first_page["photos"]] == ["newest.jpg", "middle.jpg"]

    # Simulate a concurrent insert of an even-newer photo AFTER page 1 was
    # already handed to the caller.
    _seed_photo("uid-history-concurrent", "2026-01-04T00:00:00+00:00", "inserted-later.jpg")

    second_page = _get_photos(limit=2, cursor=first_page["next_cursor"]).json()

    assert [p["display_filename"] for p in second_page["photos"]] == ["oldest.jpg"]
    assert second_page["next_cursor"] is None


# ---------------------------------------------------------------------------
# AC17 / AC26 — an invalid or injection-shaped cursor is rejected before it
# reaches SQL, never a 500
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_cursor",
    [
        "'; DROP TABLE photos;--",  # injection-shaped — fails the charset pattern outright
        "not valid base64 at all!!",  # spaces/! outside the allowed charset
        "aGVsbG8td29ybGQ",  # legal charset, decodes to "hello-world" — no separator
    ],
)
def test_injection_shaped_cursor_is_rejected(bad_cursor):
    """A cursor that is injection-shaped or otherwise malformed is rejected
    with 422 — never reaches a SQL statement, and never a 500."""
    _authenticate_as("uid-history-bad-cursor")

    response = _get_photos(cursor=bad_cursor)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


# ---------------------------------------------------------------------------
# AC29 — a DB-layer error maps to the generic safe envelope, never a leak
# ---------------------------------------------------------------------------


def test_db_error_returns_generic_envelope(monkeypatch):
    """A SQLite error inside the list query surfaces as the one generic 500
    envelope — no exception type, message, or SQL fragment reaches the
    client."""
    _authenticate_as("uid-history-db-error")

    def _broken_list(*args, **kwargs):
        raise sqlite3.OperationalError("simulated database error: disk I/O error")

    monkeypatch.setattr(photos, "list_photos_for_owner", _broken_list)

    non_raising_client = TestClient(app, raise_server_exceptions=False)
    response = non_raising_client.get("/api/photos")

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal"
    assert "sqlite3" not in response.text.lower()
    assert "disk i/o error" not in response.text.lower()
