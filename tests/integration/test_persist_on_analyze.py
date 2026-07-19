"""Integration tests for persist-on-analyze (plan.md "Backend — POST
/analyze", steps 7 and 10) — the blob write + `photos`/`results` row commit
that now follows a successful `/analyze` call, and the per-user photo cap
that guards it.

Covers AC15 (behaviorally — every persisted row is owner-scoped), AC16
(persist-on-success / nothing-on-failure), AC22 (the photo cap refuses,
never evicts), AC26 (parameterized SQL, exercised for real through the
route), and AC27 (behaviorally — the blob lands under the caller's own
uid directory, built server-side).
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.auth import Claims, require_auth
from app.main import app
from app.services import blobs

client = TestClient(app)


@pytest.fixture(autouse=True)
def anthropic_key_set(monkeypatch):
    """Every test here needs a configured key to reach the persistence step
    at all (the key-unset path is covered in test_analyze.py)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")


def _install_fake_generate_recipe(monkeypatch, recipe_response=None, side_effect=None):
    """Replace the one Anthropic-SDK-facing call `app/services/recipe.py`
    makes — the same seam test_analyze.py/test_daily_cap.py already use."""
    from app.services import recipe as recipe_module

    def _fake_generate_recipe(system_prompt: str, user_prompt: str, timeout: float = None):
        if side_effect is not None:
            raise side_effect
        return recipe_response

    monkeypatch.setattr(recipe_module.anthropic_client, "generate_recipe", _fake_generate_recipe)


def _authenticate_as(owner_uid: str) -> None:
    """Override the module-wide default test uid (conftest.py) with a
    specific one — needed whenever a test's assertions depend on WHICH uid
    owns the persisted rows/blob."""
    app.dependency_overrides[require_auth] = lambda: Claims(uid=owner_uid)


def _post_analyze(file_bytes: bytes, filename: str = "photo.jpg"):
    return client.post("/analyze", files={"file": (filename, file_bytes, "image/jpeg")})


def _photo_rows_for(owner_uid: str) -> list:
    return db.get_connection().execute(
        "SELECT * FROM photos WHERE owner_uid = ?", (owner_uid,)
    ).fetchall()


def _result_rows_for(photo_id: str) -> list:
    return db.get_connection().execute(
        "SELECT * FROM results WHERE photo_id = ?", (photo_id,)
    ).fetchall()


def _blob_files_under(owner_uid: str) -> list[Path]:
    """List every file under a caller's blob directory — empty (possibly
    non-existent) if nothing has been persisted for them yet."""
    import os

    owner_dir = Path(os.environ["LIGHTNOTES_BLOB_DIR"]) / owner_uid
    if not owner_dir.exists():
        return []
    return [path for path in owner_dir.iterdir() if path.is_file()]


# ---------------------------------------------------------------------------
# AC16 — a successful call persists the blob + both rows, all owned by uid
# ---------------------------------------------------------------------------


def test_success_persists_all_three(monkeypatch, tiny_jpeg_bytes, sample_recipe_response):
    """A successful POST /analyze stores exactly one blob file, one photos
    row, and one results row — all owned by the caller's uid (AC15
    behaviorally, AC16)."""
    _authenticate_as("uid-persist-success")
    _install_fake_generate_recipe(monkeypatch, sample_recipe_response)

    response = _post_analyze(tiny_jpeg_bytes, "vacation.jpg")

    assert response.status_code == 200
    photo_rows = _photo_rows_for("uid-persist-success")
    assert len(photo_rows) == 1
    photo_row = photo_rows[0]
    assert photo_row["owner_uid"] == "uid-persist-success"
    assert photo_row["display_filename"] == "vacation.jpg"
    assert photo_row["extension"] == "jpg"
    assert photo_row["byte_size"] == len(tiny_jpeg_bytes)

    result_rows = _result_rows_for(photo_row["id"])
    assert len(result_rows) == 1
    assert result_rows[0]["focal"] == "auto"
    assert result_rows[0]["light"] == "auto"

    blob_files = _blob_files_under("uid-persist-success")
    assert len(blob_files) == 1
    assert blob_files[0].name == f"{photo_row['id']}.jpg"
    assert blob_files[0].read_bytes() == tiny_jpeg_bytes


def test_response_never_contains_key(monkeypatch, tiny_jpeg_bytes, sample_recipe_response):
    """The persisted response body never carries the Anthropic key, in any
    shape (AC3's response-body half — the frontend-bundle half is covered
    in tests/test_key_secrecy.py)."""
    _authenticate_as("uid-key-check")
    _install_fake_generate_recipe(monkeypatch, sample_recipe_response)

    response = _post_analyze(tiny_jpeg_bytes)

    assert response.status_code == 200
    assert "sk-ant-" not in response.text


# ---------------------------------------------------------------------------
# AC16 — a failed Claude call persists NOTHING: no orphan blob, no half photo
# ---------------------------------------------------------------------------


def test_claude_failure_persists_nothing(monkeypatch, tiny_jpeg_bytes):
    """A Claude call that raises leaves no photos row, no results row, and
    no blob file — persistence (step 10) never runs when generate_analysis
    itself raises (step 9 comes strictly before it)."""
    _authenticate_as("uid-claude-failure")
    _install_fake_generate_recipe(monkeypatch, side_effect=RuntimeError("simulated Claude failure"))

    non_raising_client = TestClient(app, raise_server_exceptions=False)
    response = non_raising_client.post(
        "/analyze", files={"file": ("photo.jpg", tiny_jpeg_bytes, "image/jpeg")}
    )

    assert response.status_code == 500
    assert _photo_rows_for("uid-claude-failure") == []
    assert _blob_files_under("uid-claude-failure") == []


# ---------------------------------------------------------------------------
# AC16 — a row-commit failure AFTER a successful blob write unlinks the blob
# ---------------------------------------------------------------------------


def test_row_commit_failure_unlinks_the_blob(monkeypatch, tiny_jpeg_bytes, sample_recipe_response):
    """If `photos.persist_analysis` itself raises (a rare store fault) after
    the blob has already been written, the blob is unlinked before the
    error propagates — no orphan file survives a failed commit."""
    from app.services import photos as photos_module

    _authenticate_as("uid-row-commit-failure")
    _install_fake_generate_recipe(monkeypatch, sample_recipe_response)

    def _broken_persist(*args, **kwargs):
        raise RuntimeError("simulated row-commit failure")

    monkeypatch.setattr(photos_module, "persist_analysis", _broken_persist)

    non_raising_client = TestClient(app, raise_server_exceptions=False)
    response = non_raising_client.post(
        "/analyze", files={"file": ("photo.jpg", tiny_jpeg_bytes, "image/jpeg")}
    )

    assert response.status_code == 500
    assert _photo_rows_for("uid-row-commit-failure") == []
    assert _blob_files_under("uid-row-commit-failure") == [], (
        "the blob written before the row-commit failure must be unlinked, not orphaned"
    )


# ---------------------------------------------------------------------------
# AC22 — the per-user photo cap refuses (409), never evicts
# ---------------------------------------------------------------------------


def test_photo_cap_refuses_never_evicts(monkeypatch, tiny_jpeg_bytes, sample_recipe_response):
    """With the cap set to 1, a second photo from the SAME owner is refused
    with 409 `photo_limit_reached`, and the first photo is left completely
    untouched (no eviction) — a hard refusal, not silent data loss."""
    monkeypatch.setenv("LIGHTNOTES_MAX_PHOTOS_PER_USER", "1")
    _authenticate_as("uid-at-cap")
    _install_fake_generate_recipe(monkeypatch, sample_recipe_response)

    first_response = _post_analyze(tiny_jpeg_bytes, "first.jpg")
    assert first_response.status_code == 200

    second_response = _post_analyze(tiny_jpeg_bytes, "second.jpg")

    assert second_response.status_code == 409
    assert second_response.json()["error"]["code"] == "photo_limit_reached"

    remaining_photos = _photo_rows_for("uid-at-cap")
    assert len(remaining_photos) == 1
    assert remaining_photos[0]["display_filename"] == "first.jpg", (
        "the first (and only allowed) photo must survive untouched — no eviction"
    )


def test_photo_cap_is_per_owner_not_global(monkeypatch, tiny_jpeg_bytes, sample_recipe_response):
    """The cap is scoped per owner_uid: a DIFFERENT caller at the same
    global photo count is not refused — proving the cap check itself is
    owner-scoped, not a global counter (AC15's behavioral half applied to
    the cap)."""
    monkeypatch.setenv("LIGHTNOTES_MAX_PHOTOS_PER_USER", "1")
    _install_fake_generate_recipe(monkeypatch, sample_recipe_response)

    _authenticate_as("uid-cap-owner-one")
    assert _post_analyze(tiny_jpeg_bytes).status_code == 200

    _authenticate_as("uid-cap-owner-two")
    second_owner_response = _post_analyze(tiny_jpeg_bytes)

    assert second_owner_response.status_code == 200, (
        "a second owner's first photo must succeed even though a DIFFERENT "
        "owner is already at the cap"
    )
