"""Unit tests for the app/db connection factory itself: the fail-closed
DatabaseUnavailableError path and transaction()'s commit/rollback
semantics. The integration-level AC1/AC25 behavior (lazy boot, idempotent
bootstrap) is covered by tests/integration/test_health_no_deps.py; this
file exercises the branches that require deliberately breaking the
connection (permission errors, mid-transaction exceptions).
"""

import stat

import pytest

from app import db


@pytest.fixture(autouse=True)
def _clean_db_cache():
    """Every test in this module opens its own path, so start and end each
    one with an empty connection cache — otherwise a leftover cached
    connection from an earlier test could mask a bug in get_connection()."""
    db.reset_for_tests()
    yield
    db.reset_for_tests()


def test_get_connection_raises_database_unavailable_on_unwritable_parent(
    tmp_path, monkeypatch
):
    """A parent directory that cannot be created (permission denied) raises
    the module's own DatabaseUnavailableError, never a raw OSError —
    callers map this to a safe 503 rather than crashing."""
    unwritable_root = tmp_path / "readonly"
    unwritable_root.mkdir()
    unwritable_root.chmod(stat.S_IREAD | stat.S_IEXEC)
    monkeypatch.setenv(
        "LIGHTNOTES_DB_PATH", str(unwritable_root / "nested" / "lightnotes.db")
    )

    try:
        with pytest.raises(db.DatabaseUnavailableError):
            db.get_connection()
    finally:
        unwritable_root.chmod(stat.S_IRWXU)


def test_transaction_commits_on_success(tmp_path, monkeypatch):
    """Work performed inside transaction() is visible once the block exits
    without raising."""
    monkeypatch.setenv("LIGHTNOTES_DB_PATH", str(tmp_path / "lightnotes.db"))

    with db.transaction() as connection:
        connection.execute(
            "INSERT INTO users (uid, created_at, last_seen_at) VALUES (?, ?, ?)",
            ("test-uid", "2026-07-16T00:00:00Z", "2026-07-16T00:00:00Z"),
        )

    row = db.get_connection().execute(
        "SELECT uid FROM users WHERE uid = ?", ("test-uid",)
    ).fetchone()
    assert row["uid"] == "test-uid"


def test_transaction_rolls_back_on_exception(tmp_path, monkeypatch):
    """A block that raises inside transaction() leaves no partial write —
    the insert is rolled back rather than committed."""
    monkeypatch.setenv("LIGHTNOTES_DB_PATH", str(tmp_path / "lightnotes.db"))

    with pytest.raises(ValueError):
        with db.transaction() as connection:
            connection.execute(
                "INSERT INTO users (uid, created_at, last_seen_at) VALUES (?, ?, ?)",
                ("rolled-back-uid", "2026-07-16T00:00:00Z", "2026-07-16T00:00:00Z"),
            )
            raise ValueError("simulated failure mid-transaction")

    row = db.get_connection().execute(
        "SELECT uid FROM users WHERE uid = ?", ("rolled-back-uid",)
    ).fetchone()
    assert row is None


def test_foreign_keys_pragma_cascades_on_delete(tmp_path, monkeypatch):
    """A deleted user's photos are removed too — proving PRAGMA
    foreign_keys=ON is genuinely active on the connection this factory
    hands out, not merely declared in schema.sql (see the plan's
    'enabling condition' note: SQLite defaults this OFF per connection)."""
    monkeypatch.setenv("LIGHTNOTES_DB_PATH", str(tmp_path / "lightnotes.db"))
    connection = db.get_connection()

    with db.transaction() as tx:
        tx.execute(
            "INSERT INTO users (uid, created_at, last_seen_at) VALUES (?, ?, ?)",
            ("owner-1", "2026-07-16T00:00:00Z", "2026-07-16T00:00:00Z"),
        )
        tx.execute(
            "INSERT INTO photos (id, owner_uid, display_filename, extension, "
            "byte_size, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("photo-1", "owner-1", "sample.jpg", "jpg", 1024, "2026-07-16T00:00:00Z"),
        )

    with db.transaction() as tx:
        tx.execute("DELETE FROM users WHERE uid = ?", ("owner-1",))

    remaining = connection.execute(
        "SELECT id FROM photos WHERE id = ?", ("photo-1",)
    ).fetchone()
    assert remaining is None
