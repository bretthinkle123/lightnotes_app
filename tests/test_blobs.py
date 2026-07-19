"""Unit tests for app/services/blobs.py — the local blob path builder +
atomic writer. Covers AC27 (path traversal cannot escape the blob root),
the atomic-write/idempotent-delete behavior the persist-on-analyze pipeline
(app/routes/analyze.py) depends on, and (T7) the owner-directory removal
delete-account's cascade (app/routes/account.py) depends on.
"""

import inspect

import pytest

from app.services.blobs import (
    InvalidExtensionError,
    InvalidOwnerUidError,
    blob_path,
    delete_blob,
    delete_owner_directory,
    new_photo_id,
    owner_blob_directory,
    write_blob,
)


# ---------------------------------------------------------------------------
# AC27 — the blob path is built ONLY from verified/server-controlled parts
# ---------------------------------------------------------------------------


def test_blob_path_shape_from_verified_components(monkeypatch, tmp_path):
    """A well-formed uid/id/extension builds the expected
    `<root>/<uid>/<id>.<ext>` path."""
    monkeypatch.setenv("LIGHTNOTES_BLOB_DIR", str(tmp_path))

    path = blob_path(owner_uid="uid-abc123", photo_id="photo-1", extension="jpg")

    assert path == tmp_path / "uid-abc123" / "photo-1.jpg"


def test_filename_is_never_a_path_component():
    """Structural half of AC27: `blob_path()`'s own signature has no
    filename-shaped parameter at all — there is no channel for a raw upload
    filename to reach a path, traversal-shaped or not."""
    parameter_names = set(inspect.signature(blob_path).parameters)

    assert parameter_names == {"owner_uid", "photo_id", "extension"}
    assert not any("file" in name or "name" in name for name in parameter_names)


def test_traversal_filename_cannot_escape_blob_root(monkeypatch, tmp_path):
    """A traversal-shaped string handed to the one component that accepts
    caller-influenced-looking input (`extension`) is rejected outright by
    the allowlist — it can never reach the path-join at all, so it cannot
    escape the blob root."""
    monkeypatch.setenv("LIGHTNOTES_BLOB_DIR", str(tmp_path))

    with pytest.raises(InvalidExtensionError):
        blob_path(owner_uid="uid-abc123", photo_id="photo-1", extension="../../../../etc/passwd")


def test_traversal_shaped_owner_uid_is_rejected(monkeypatch, tmp_path):
    """A REAL gap this module closes, found while implementing this task:
    firebase-admin's own `sub`-claim validation enforces only non-empty and
    <=128 characters — no charset restriction — so a locally forged
    emulator token (unsigned, per plan.md's accepted risk) COULD carry a
    path-traversal-shaped uid. blob_path() must refuse it rather than
    silently building an escaping path."""
    monkeypatch.setenv("LIGHTNOTES_BLOB_DIR", str(tmp_path))

    with pytest.raises(InvalidOwnerUidError):
        blob_path(owner_uid="../../../../etc", photo_id="photo-1", extension="jpg")


def test_new_photo_id_is_a_uuid4_string():
    """The server-generated photo id is UUID4-shaped and unique per call —
    never client-supplied."""
    first_id = new_photo_id()
    second_id = new_photo_id()

    assert first_id != second_id
    assert len(first_id) == 36  # canonical UUID string length
    assert first_id.count("-") == 4


# ---------------------------------------------------------------------------
# write_blob — atomic temp-write + os.replace
# ---------------------------------------------------------------------------


def test_write_blob_creates_parent_dirs_and_writes_content(tmp_path):
    """write_blob creates the owner's subdirectory on demand and the final
    file holds exactly the bytes given."""
    target = tmp_path / "uid-1" / "photo-1.jpg"

    write_blob(target, b"pretend-jpeg-bytes")

    assert target.read_bytes() == b"pretend-jpeg-bytes"


def test_write_blob_leaves_no_temp_file_behind(tmp_path):
    """After a successful write, only the final file exists in the owner's
    directory — no stray `.tmp-*` sibling."""
    target = tmp_path / "uid-1" / "photo-1.jpg"

    write_blob(target, b"data")

    remaining = list(target.parent.iterdir())
    assert remaining == [target]


def test_write_blob_overwrite_is_atomic_and_leaves_final_content(tmp_path):
    """Writing twice to the same path (e.g. a retried request) leaves the
    LATEST content, never a torn/partial file, and no leftover temp file."""
    target = tmp_path / "uid-1" / "photo-1.jpg"

    write_blob(target, b"first-version")
    write_blob(target, b"second-version")

    assert target.read_bytes() == b"second-version"
    assert list(target.parent.iterdir()) == [target]


# ---------------------------------------------------------------------------
# delete_blob — idempotent unlink, the fail-closed rollback primitive
# ---------------------------------------------------------------------------


def test_delete_blob_removes_an_existing_file(tmp_path):
    """delete_blob removes a file that exists."""
    target = tmp_path / "photo.jpg"
    target.write_bytes(b"data")

    delete_blob(target)

    assert not target.exists()


def test_delete_blob_on_a_missing_file_does_not_raise(tmp_path):
    """Idempotent: deleting a path that was never written (e.g. a retried
    rollback after a prior partial failure) is a silent no-op, not an
    error — a row-commit-failure rollback must never itself crash."""
    missing = tmp_path / "never-existed.jpg"

    delete_blob(missing)  # must not raise


def test_write_blob_cleans_up_temp_file_on_replace_failure(tmp_path, monkeypatch):
    """If the final `os.replace` step itself fails (e.g. a disk error), the
    sibling temp file is cleaned up rather than left behind as a stray
    partial write, and the original OSError still propagates."""
    import os as os_module

    target = tmp_path / "uid-1" / "photo-1.jpg"

    def _broken_replace(source, destination):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(os_module, "replace", _broken_replace)

    with pytest.raises(OSError):
        write_blob(target, b"data")

    leftover_files = list(target.parent.iterdir())
    assert leftover_files == [], f"a temp file was left behind: {leftover_files}"


# ---------------------------------------------------------------------------
# owner_blob_directory / delete_owner_directory — the delete-account cascade
# ---------------------------------------------------------------------------


def test_owner_blob_directory_shape(monkeypatch, tmp_path):
    """The owner directory is `<root>/<uid>` — the parent of every blob
    that owner's blob_path() would ever build."""
    monkeypatch.setenv("LIGHTNOTES_BLOB_DIR", str(tmp_path))

    assert owner_blob_directory("uid-abc123") == tmp_path / "uid-abc123"


def test_owner_blob_directory_rejects_traversal_shaped_uid(monkeypatch, tmp_path):
    """The SAME anchored owner-uid allowlist blob_path() enforces applies
    here — a path-traversal-shaped uid is rejected before it can become a
    directory name to `rmtree`."""
    monkeypatch.setenv("LIGHTNOTES_BLOB_DIR", str(tmp_path))

    with pytest.raises(InvalidOwnerUidError):
        owner_blob_directory("../../../../etc")


def test_delete_owner_directory_removes_everything_inside(tmp_path, monkeypatch):
    """Deleting an owner's directory removes it AND every blob file inside
    it, in one call."""
    monkeypatch.setenv("LIGHTNOTES_BLOB_DIR", str(tmp_path))
    owner_dir = tmp_path / "uid-with-photos"
    owner_dir.mkdir()
    (owner_dir / "photo-1.jpg").write_bytes(b"data-1")
    (owner_dir / "photo-2.png").write_bytes(b"data-2")

    delete_owner_directory("uid-with-photos")

    assert not owner_dir.exists()


def test_delete_owner_directory_on_a_missing_directory_does_not_raise(tmp_path, monkeypatch):
    """Idempotent: an owner with no blob directory at all (never uploaded
    anything, or a retried delete-account after a successful first
    attempt) is a silent no-op — a retried delete-account must never fail
    here."""
    monkeypatch.setenv("LIGHTNOTES_BLOB_DIR", str(tmp_path))

    delete_owner_directory("uid-with-no-directory")  # must not raise


def test_delete_owner_directory_propagates_a_genuine_permission_error(tmp_path, monkeypatch):
    """A REAL failure (not "already gone") is NOT swallowed — it propagates
    so the caller can log it and return a safe 500, per plan.md's "a
    rmtree ... failure after the commit logs at error and returns 500"."""
    monkeypatch.setenv("LIGHTNOTES_BLOB_DIR", str(tmp_path))
    owner_dir = tmp_path / "uid-permission-denied"
    owner_dir.mkdir()
    (owner_dir / "photo.jpg").write_bytes(b"data")

    def _broken_rmtree(path):
        raise PermissionError("simulated: permission denied")

    monkeypatch.setattr("shutil.rmtree", _broken_rmtree)

    with pytest.raises(PermissionError):
        delete_owner_directory("uid-permission-denied")
