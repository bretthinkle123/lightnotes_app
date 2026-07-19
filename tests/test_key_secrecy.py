"""Tests guarding the operator's #1 named risk — the Anthropic key leaking
from a public repo — plus the schema-level guarantee that no credential or
PII is ever stored (AC30).

T1 added the structural schema scan below (the task that introduces
`app/db/schema.sql`). T2 (this addition) adds the sole-key-reader,
key-absent-from-frontend, and no-secret-material-committed tests now that
`app/services/budget.py` and `.env.example` exist (AC2, AC3, AC5).
"""

import re
import sqlite3
import subprocess
from pathlib import Path

from app.db import SCHEMA_PATH

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_ROOT = REPO_ROOT / "app"
STATIC_ROOT = APP_ROOT / "static"

# Column-name substrings that would signal a stored credential or identity
# field. `display_filename` is the one deliberate, waived exception (a
# user-chosen filename, checked explicitly below) — everything else in the
# schema must avoid all of these.
_FORBIDDEN_COLUMN_SUBSTRINGS = (
    "password",
    "token",
    "secret",
    "key",
    "hash",
    "email",
    "name",
    "photo_url",
)

_WAIVED_COLUMNS = {"display_filename"}  # personal data, but not a credential or identity field


def test_schema_stores_no_credential_or_pii():
    """No table in schema.sql has a password/token/secret/key/hash column,
    and no table stores an email, display name, or photo URL — the schema
    identifies a user only by the opaque Firebase `uid` (AC30)."""
    connection = sqlite3.connect(":memory:")
    connection.executescript(SCHEMA_PATH.read_text())

    tables = [
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    ]
    assert tables, "schema.sql produced no tables — nothing to scan"

    for table in tables:
        # nosemgrep: python.lang.security.audit.formatted-sql-query.formatted-sql-query, python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- false positive: SQLite forbids parameter binding in a PRAGMA; `table` comes from the sqlite_master catalog (the schema's own table names), never user input.
        columns = connection.execute(f'PRAGMA table_info("{table}")').fetchall()
        for column in columns:
            column_name = column[1].lower()
            if column_name in _WAIVED_COLUMNS:
                continue
            for forbidden in _FORBIDDEN_COLUMN_SUBSTRINGS:
                assert forbidden not in column_name, (
                    f"{table}.{column_name} looks like a credential/PII field "
                    f"(matched '{forbidden}') — schema.sql must not store this"
                )


# ---------------------------------------------------------------------------
# AC2 — get_secret() is the sole reader of ANTHROPIC_API_KEY
# ---------------------------------------------------------------------------

_SECRETS_FACADE_PATH = APP_ROOT / "config" / "secrets.py"

# Matches os.environ.get("ANTHROPIC_API_KEY"), os.environ["ANTHROPIC_API_KEY"],
# and os.getenv("ANTHROPIC_API_KEY") — the direct-read shapes get_secret()
# exists to be the sole legitimate caller of. Deliberately more precise than
# a bare substring co-occurrence check, which would false-positive on a file
# that merely mentions the key name in a comment/docstring near unrelated
# os.environ usage elsewhere in the same file.
_DIRECT_ENV_READ_PATTERN = re.compile(
    r'os\.(?:environ(?:\.get)?\s*[\[\(]|getenv\s*\()\s*["\']ANTHROPIC_API_KEY["\']'
)


def test_secrets_facade_is_sole_key_reader():
    """ANTHROPIC_API_KEY is read only through app/config/secrets.py's
    get_secret() — no other module under app/ pairs the key name with a
    direct os.environ/os.getenv read (AC2)."""
    offending_files = []
    for path in APP_ROOT.rglob("*.py"):
        if path.resolve() == _SECRETS_FACADE_PATH.resolve():
            continue
        if _DIRECT_ENV_READ_PATTERN.search(path.read_text()):
            offending_files.append(str(path))

    assert not offending_files, (
        "found a direct os.environ/os.getenv read of ANTHROPIC_API_KEY outside "
        f"the secrets facade: {offending_files}"
    )


# ---------------------------------------------------------------------------
# AC3 — the key never reaches the frontend bundle
# ---------------------------------------------------------------------------


def test_key_absent_from_frontend_bundle():
    """No file under app/static/** references ANTHROPIC or an Anthropic-key
    shape — the key must never reach the browser (AC3; the response-body
    half of this criterion is covered once persistence exists, in a later
    task's tests/integration/test_persist_on_analyze.py)."""
    key_shape = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")
    offending_files = []
    for path in STATIC_ROOT.rglob("*"):
        if not path.is_file():
            continue
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            continue  # a binary asset (jpg sample, .sha256 digest) — not a leak vector
        if "anthropic" in text.lower() or key_shape.search(text):
            offending_files.append(str(path))

    assert not offending_files, (
        f"found a key-shaped or ANTHROPIC reference under app/static/: {offending_files}"
    )


# ---------------------------------------------------------------------------
# AC5 — no secret material is ever committed
# ---------------------------------------------------------------------------


def test_no_secret_material_committed():
    """No sk-ant- key literal, no serviceAccount*.json file, and no tracked
    .env exists anywhere in the repo — .env is gitignored and .env.example
    holds placeholders only (AC5; gitleaks in CI is the independent,
    non-Python-specific check for the same property)."""
    result = subprocess.run(
        ["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    )
    tracked_files = result.stdout.splitlines()

    assert ".env" not in tracked_files, ".env must never be committed"

    service_account_files = [
        path for path in tracked_files if "serviceaccount" in path.lower() and path.lower().endswith(".json")
    ]
    assert not service_account_files, (
        f"found a committed service-account key file: {service_account_files}"
    )

    key_shape = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")
    offending_files = []
    for relative_path in tracked_files:
        full_path = REPO_ROOT / relative_path
        if not full_path.is_file():
            continue
        try:
            text = full_path.read_text()
        except (UnicodeDecodeError, OSError):
            continue
        if key_shape.search(text):
            offending_files.append(relative_path)

    assert not offending_files, f"found an sk-ant- key-shaped literal committed at: {offending_files}"
