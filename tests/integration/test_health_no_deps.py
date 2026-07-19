"""AC1 — the smoke-check contract: `uvicorn app.main:app` boots and
`GET /health` answers 200 with genuinely nothing configured: no `var/`
directory, no SQLite file, no `ANTHROPIC_API_KEY`, and no Firebase emulator.
This holds because the DB connection factory (`app/db/__init__.py`) is
lazy by construction — it is never touched at import or app startup, only
from inside a request that actually needs it (none do yet — T1 adds no
routes).

Also covers AC25 (schema bootstrap is idempotent and stamps
`PRAGMA user_version`) directly against `app/db`, since that is the module
this task introduces.
"""

import stat

from fastapi.testclient import TestClient

from app import db
from app.main import app

client = TestClient(app)


def _table_names(connection) -> set[str]:
    """Return the set of table names present in the given SQLite connection."""
    rows = connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {row["name"] for row in rows}


def test_health_200_with_nothing_configured(tmp_path, monkeypatch):
    """/health answers 200 with no var/ directory, no db file, and no
    ANTHROPIC_API_KEY set — proving the DB connection factory is never
    touched at import or app startup."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    db_path = tmp_path / "var" / "lightnotes.db"
    monkeypatch.setenv("LIGHTNOTES_DB_PATH", str(db_path))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert not db_path.parent.exists(), "GET /health must never create the DB directory"
    assert not db_path.exists(), "GET /health must never create the DB file"


def test_unwritable_var_does_not_block_boot(tmp_path, monkeypatch):
    """Even when the configured DB directory cannot be created (permission
    denied), the app still boots and /health still answers 200 — a
    DB-dependent route (added by a later task) would fail with a safe
    503 envelope instead, but the process itself never crashes."""
    unwritable_root = tmp_path / "readonly"
    unwritable_root.mkdir()
    unwritable_root.chmod(stat.S_IREAD | stat.S_IEXEC)  # read + execute, no write
    monkeypatch.setenv(
        "LIGHTNOTES_DB_PATH", str(unwritable_root / "nested" / "lightnotes.db")
    )

    try:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
    finally:
        # Restore write access so pytest's tmp_path cleanup can remove it.
        unwritable_root.chmod(stat.S_IRWXU)


def test_bootstrap_is_idempotent_and_stamps_user_version(tmp_path, monkeypatch):
    """Applying schema.sql via bootstrap_schema() twice against the same
    connection is a no-op (no error, no duplicate objects), and
    PRAGMA user_version is stamped to the schema generation — the local
    analogue to migration reversibility since no migration tool is used
    (AC25)."""
    db_path = tmp_path / "lightnotes.db"
    monkeypatch.setenv("LIGHTNOTES_DB_PATH", str(db_path))
    db.reset_for_tests()
    try:
        connection = db.get_connection()  # first bootstrap, via the lazy factory

        tables_before = _table_names(connection)
        assert {"users", "photos", "results", "claude_call_budget"} <= tables_before
        assert connection.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_USER_VERSION

        # Re-applying the schema explicitly (simulating a second first-use,
        # e.g. a restarted process pointed at an existing file) must not
        # raise and must not change the set of tables.
        db.bootstrap_schema(connection)

        assert _table_names(connection) == tables_before
        assert connection.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_USER_VERSION
    finally:
        db.reset_for_tests()
