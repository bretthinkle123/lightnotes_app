-- LightNotes SQLite schema — applied idempotently on first use by
-- app/db/__init__.py:bootstrap_schema(). Every statement is
-- `CREATE ... IF NOT EXISTS`, so re-applying this file is a no-op (AC25).
-- There is no migration tool (plan.md Stack notes) — a schema change in a
-- future feature is a `PRAGMA user_version` bump here plus the operator
-- deleting var/lightnotes.db, documented in app/db/README.md.

-- Enabling condition, not a nicety: SQLite defaults foreign keys OFF per
-- connection. Without this, every ON DELETE CASCADE below is silently
-- inert and delete-account would leak the user's entire history. This
-- pragma does not persist in the file, so app/db/__init__.py also issues
-- it on every connection it opens.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
  uid          TEXT PRIMARY KEY,           -- Firebase uid from the verified token; nothing else
  created_at   TEXT NOT NULL,              -- ISO 8601 UTC
  last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS photos (
  id               TEXT PRIMARY KEY,       -- server-generated UUID4 — never client-supplied
  owner_uid        TEXT NOT NULL REFERENCES users(uid) ON DELETE CASCADE,
  display_filename TEXT NOT NULL,          -- sanitize_filename() output; DISPLAY ONLY, never a path
  extension        TEXT NOT NULL,          -- from decode.py's allowlist
  byte_size        INTEGER NOT NULL,
  created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_photos_owner_created
  ON photos(owner_uid, created_at DESC, id DESC);   -- serves the keyset page exactly

CREATE TABLE IF NOT EXISTS results (
  id           TEXT PRIMARY KEY,           -- UUID4
  photo_id     TEXT NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
  created_at   TEXT NOT NULL,
  tool_version TEXT NOT NULL,              -- D7 survives: which analyzer wrote this
  focal        TEXT NOT NULL,              -- the allowlisted enum used for this run
  light        TEXT NOT NULL,
  result_json  TEXT NOT NULL               -- the AnalysisResult, serialized
);
CREATE INDEX IF NOT EXISTS idx_results_photo_created
  ON results(photo_id, created_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS claude_call_budget (
  day   TEXT PRIMARY KEY,                  -- UTC date, 'YYYY-MM-DD'
  calls INTEGER NOT NULL
);
