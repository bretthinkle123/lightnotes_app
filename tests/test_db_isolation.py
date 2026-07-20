"""Finding #6 — DB/blob test isolation must never escape to the developer's
real ``var/``.

The escape that seeded real ``uid-perf-measure2`` rows was a DB access that
resolved the path while ``LIGHTNOTES_DB_PATH`` was not set to ``:memory:``:
``_resolve_db_path()`` then returned the repo default ``var/lightnotes.db`` and
``get_connection()`` created the developer's real database. Two regressions
lock the fix:

1. The path resolver, hardened by the autouse ``_lightnotes_db_in_memory``
   fixture, must never yield the repo default during a test — even with the
   env override removed mid-test (the exact escape condition).
2. The ``_var_signature`` snapshot the ``_forbid_real_var_writes`` guard uses
   must actually DETECT a create/modify, proven against a stand-in dir.
"""

from app import db
from tests.conftest import _REPO_VAR_DIR, _var_signature


def test_db_path_never_resolves_to_repo_default_even_with_env_unset(monkeypatch):
    """With ``LIGHTNOTES_DB_PATH`` unset mid-test (the escape condition), the
    hardened resolver must still yield ``:memory:`` — never the repo default
    ``var/lightnotes.db`` — and a real write lands in-memory, leaving no repo
    ``var/`` (the ``_forbid_real_var_writes`` guard independently asserts that
    after this test too).

    Fails before the fix: unpatched ``_resolve_db_path`` returns
    ``var/lightnotes.db``, so the first assertion fails BEFORE any write — the
    test never touches the developer's real DB even in the pre-fix state.
    """
    var_existed_before = _REPO_VAR_DIR.exists()

    monkeypatch.delenv("LIGHTNOTES_DB_PATH", raising=False)
    db.reset_for_tests()

    # Load-bearing, checked BEFORE any write: a pre-fix run fails here without
    # ever creating the real var/.
    assert db._resolve_db_path() == ":memory:"

    # A real DB write on that resolution stays in-memory: it round-trips within
    # this connection, and (per the guard fixture) creates no repo var/.
    connection = db.get_connection()
    connection.execute(
        "INSERT OR IGNORE INTO users(uid, created_at, last_seen_at) "
        "VALUES ('finding6-isolation-probe', '2026-01-01T00:00:00+00:00', "
        "'2026-01-01T00:00:00+00:00')"
    )
    connection.commit()
    stored = connection.execute(
        "SELECT uid FROM users WHERE uid = 'finding6-isolation-probe'"
    ).fetchone()
    assert stored is not None
    db.reset_for_tests()

    # The write above must not have created a repo var/ that didn't exist.
    assert _REPO_VAR_DIR.exists() == var_existed_before


def test_var_write_guard_detects_a_created_or_modified_file(tmp_path):
    """The ``_var_signature`` snapshot the guard fixture relies on must detect
    both a NEW file and a MODIFIED file under var/. Proven against a stand-in
    var/ dir (``tmp_path``) so it never touches the developer's real one.

    Fails before the fix: ``_var_signature`` does not exist yet (ImportError)."""
    fake_var = tmp_path / "var"
    fake_var.mkdir()
    (fake_var / "lightnotes.db").write_bytes(b"seed")
    before = _var_signature(fake_var)

    # Simulate an escaped write: modify the DB file AND add a photo blob.
    (fake_var / "lightnotes.db").write_bytes(b"seed-plus-a-leaked-row")
    (fake_var / "photos").mkdir()
    (fake_var / "photos" / "leaked.jpg").write_bytes(b"leaked blob bytes")
    after = _var_signature(fake_var)

    assert before != after
    assert "photos/leaked.jpg" in (set(after) - set(before))
    assert before["lightnotes.db"] != after["lightnotes.db"]


def test_var_signature_is_empty_when_var_absent(tmp_path):
    """An absent var/ signs as an empty dict — so the guard treats "no var/"
    as the clean baseline and only ever fires on a real create/modify."""
    assert _var_signature(tmp_path / "does-not-exist") == {}
