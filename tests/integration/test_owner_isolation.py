"""Integration tests for cross-owner isolation on the history routes (AC14):
a caller passing another owner's `photo_id` gets 404 — never 403, which
would confirm the id exists.

T5 covers detail + image (the two routes it builds); re-run and delete's
owner-isolation cases land with T6/T7, when those routes exist.
"""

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
    shape `results.result_json` stores (local duplicate of
    test_history.py's identical helper, matching this codebase's existing
    small-per-file-helper precedent)."""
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


# ---------------------------------------------------------------------------
# AC14 — cross-owner detail/image -> 404, not 403
# ---------------------------------------------------------------------------


def test_detail_cross_owner_returns_404():
    """Another owner's photo id returns 404 on the detail route, never 403
    (which would confirm the id exists at all)."""
    photo_id = _seed_photo("uid-owner-alice")
    _authenticate_as("uid-owner-mallory")

    response = client.get(f"/api/photos/{photo_id}")

    assert response.status_code == 404


def test_image_cross_owner_returns_404():
    """Another owner's photo id returns 404 on the image route — and the
    file is never opened for a non-owner (ownership is checked against the
    DB row first)."""
    photo_id = _seed_photo("uid-owner-bob")
    _authenticate_as("uid-owner-mallory")

    response = client.get(f"/api/photos/{photo_id}/image")

    assert response.status_code == 404


def test_detail_nonexistent_photo_id_returns_404():
    """A well-formed but entirely nonexistent photo id ALSO returns 404 —
    the same code as a cross-owner id, so a caller can't distinguish "not
    yours" from "not real" (AC14)."""
    import uuid

    _authenticate_as("uid-owner-someone")

    response = client.get(f"/api/photos/{uuid.uuid4()}")

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Positive controls — the caller's OWN photo succeeds, proving the 404s
# above are a real ownership check, not a broken route
# ---------------------------------------------------------------------------


def test_detail_own_photo_succeeds():
    """The caller's own photo returns 200 with its metadata."""
    photo_id = _seed_photo("uid-owner-carol")
    _authenticate_as("uid-owner-carol")

    response = client.get(f"/api/photos/{photo_id}")

    assert response.status_code == 200
    assert response.json()["id"] == photo_id


def test_image_own_photo_succeeds_with_no_store_header():
    """The caller's own photo image streams back 200 with
    Cache-Control: no-store (a shared browser cache shouldn't retain
    someone's photo)."""
    photo_id = _seed_photo("uid-owner-dave")
    _authenticate_as("uid-owner-dave")

    response = client.get(f"/api/photos/{photo_id}/image")

    assert response.status_code == 200
    assert response.content == b"fake-jpeg-bytes"
    assert response.headers["cache-control"] == "no-store"


def test_image_returns_404_when_row_exists_but_blob_is_missing():
    """A row with no corresponding blob file on disk (e.g. a prior partial
    failure that predates this session's fail-closed rollback, or manual
    tampering with var/photos/) returns 404, never a 500 from an
    unhandled FileResponse-on-missing-file error."""
    photo_id = _seed_photo("uid-owner-grace")
    _authenticate_as("uid-owner-grace")
    blobs.blob_path("uid-owner-grace", photo_id, "jpg").unlink()

    response = client.get(f"/api/photos/{photo_id}/image")

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# AC14 (behavioral, list half) — the list route only ever returns the
# caller's own photos
# ---------------------------------------------------------------------------


def test_list_never_returns_another_owners_photos():
    """Two owners each have a photo; a caller's list contains only their
    own."""
    _seed_photo("uid-owner-erin")
    _authenticate_as("uid-owner-erin")
    own_photo_id = _seed_photo("uid-owner-erin")
    _seed_photo("uid-owner-frank")  # a different owner's photo, must never appear

    response = client.get("/api/photos")

    assert response.status_code == 200
    returned_ids = {photo["id"] for photo in response.json()["photos"]}
    assert own_photo_id in returned_ids
    assert len(returned_ids) == 2  # only erin's two photos, never frank's
