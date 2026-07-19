"""Lazy SQLite connection factory + idempotent schema bootstrap.

Nothing here runs at import time (AC1): the DB file, its parent directory,
and the schema are all created on first *use*, never at import or app
startup — so `GET /health` answers 200 with no `var/` directory and no
SQLite file on disk. This module is stdlib `sqlite3` only; there is no ORM
and no migration tool (plan.md declines Alembic — see its Stack notes), so
schema evolution is a `PRAGMA user_version` bump in schema.sql plus the
operator deleting `var/lightnotes.db`, documented in app/db/README.md.
"""

import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from app.logging import get_logger

SCHEMA_PATH = Path(__file__).parent / "schema.sql"

# Bump alongside a schema.sql change and stamped via PRAGMA user_version —
# the local, migration-free analogue to a migration's revision id (AC25).
SCHEMA_USER_VERSION = 1

log = get_logger()

# One cached connection per resolved path, guarded by a process-wide lock.
# This app has exactly one writer process (no pool, no replica — see
# plan.md's DDIA rationale), so a lock is enough; there is no need for
# SQLite's own busy-retry machinery. Caching (rather than opening a fresh
# connection per call) also keeps the `:memory:` test default usable: an
# in-memory SQLite database is destroyed the instant its one connection
# closes, so a fresh connection per call would silently reset to an empty
# schema on the second call.
_lock = threading.RLock()
_connections: dict[str, sqlite3.Connection] = {}


class DatabaseUnavailableError(RuntimeError):
    """Raised when the local SQLite file or its parent directory cannot be
    opened or created (e.g. an unwritable `var/`).

    Callers map this to a safe 503 envelope rather than letting a raw
    ``OSError`` reach a client — the database is only ever *optional* at
    process boot (AC1); a DB-dependent route fails closed with this error
    instead of crashing the process.
    """


def _resolve_db_path() -> str:
    """Return the configured SQLite path, defaulting to ``var/lightnotes.db``.

    This is an ordinary filesystem path, not a credential, so it is read
    directly from the environment rather than through
    ``app/config/secrets.py`` — that facade's fail-loud contract is
    reserved for credentials, mirroring the existing ``ALLOWED_ORIGINS``
    precedent in ``app/middleware.py``.
    """
    return os.environ.get("LIGHTNOTES_DB_PATH", "var/lightnotes.db")


def bootstrap_schema(connection: sqlite3.Connection) -> None:
    """Apply ``schema.sql`` idempotently and stamp ``PRAGMA user_version``.

    Safe to call more than once against the same connection or file: every
    statement in ``schema.sql`` is ``CREATE ... IF NOT EXISTS``, so a
    repeat application is a no-op rather than an error (AC25 — the local
    analogue to migration reversibility, since this project declines
    Alembic; see plan.md's Stack notes).
    """
    connection.executescript(SCHEMA_PATH.read_text())
    # nosemgrep: python.lang.security.audit.formatted-sql-query.formatted-sql-query, python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- false positive: SQLite forbids parameter binding in a PRAGMA; SCHEMA_USER_VERSION is a module-level int constant, never user input.
    connection.execute(f"PRAGMA user_version = {SCHEMA_USER_VERSION}")
    connection.commit()
    log.info("schema applied", operation="db.bootstrap", user_version=SCHEMA_USER_VERSION)


def _open_connection(path: str) -> sqlite3.Connection:
    """Open one SQLite connection with the row factory and the
    per-connection pragma this app depends on.

    ``PRAGMA foreign_keys = ON`` is issued here, on every connection this
    factory creates, because SQLite defaults it OFF per connection — left
    unset, every ``ON DELETE CASCADE`` in schema.sql is silently inert and
    delete-account would leak the user's history (see plan.md's Data
    section, "enabling condition" note).
    """
    try:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, check_same_thread=False)
    except OSError as exc:
        raise DatabaseUnavailableError(
            f"could not open the local database at '{path}'"
        ) from exc
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def get_connection() -> sqlite3.Connection:
    """Return this process's connection for the configured DB path,
    opening and bootstrapping it lazily on first use.

    Never called at import or app startup (AC1) — only from inside a
    request or service call. Cached per resolved path rather than opened
    fresh every call; see the module docstring for why.
    """
    path = _resolve_db_path()
    with _lock:
        connection = _connections.get(path)
        if connection is None:
            connection = _open_connection(path)
            bootstrap_schema(connection)
            _connections[path] = connection
        return connection


@contextmanager
def transaction():
    """Run a block of work atomically against the shared connection,
    committing on success and rolling back on any exception.

    Serialized by the same process-wide lock ``get_connection`` uses.
    Later services (e.g. the daily-cap reservation, the 2-version eviction)
    open their one-transaction unit of work through this context manager
    rather than issuing their own ``BEGIN``/``COMMIT``.
    """
    connection = get_connection()
    with _lock:
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise


def reset_for_tests() -> None:
    """Close and forget every cached connection.

    Test-only escape hatch: without it, two tests that configure different
    ``LIGHTNOTES_DB_PATH`` values — or the same ``:memory:`` path expecting
    a fresh database — would see each other's state through this module's
    connection cache.
    """
    with _lock:
        for connection in _connections.values():
            connection.close()
        _connections.clear()
