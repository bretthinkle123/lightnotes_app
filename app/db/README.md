# app/db/

The local SQLite connection factory — the only place this app opens a
database connection or applies its schema.

## Modules

| File / module | Responsibility |
|---|---|
| `__init__.py` | `get_connection()` — lazy, cached-per-path connection factory (`PRAGMA foreign_keys = ON` on every connection it opens); `transaction()` — an atomic, lock-serialized unit-of-work context manager; `bootstrap_schema()` — idempotent `schema.sql` application + `PRAGMA user_version` stamp. |
| `schema.sql` | The four tables (`users`, `photos`, `results`, `claude_call_budget`) + their two keyset-serving indexes. Every statement is `CREATE ... IF NOT EXISTS`, so re-applying it is a no-op. |

## Relationships

`app/services/photos.py`, `app/services/budget.py`, and `app/services/rerun.py`
(later tasks) are the only callers of `get_connection()` / `transaction()` — no
route ever opens a connection or writes SQL directly. Nothing in this package is
touched at import time or app startup: the connection, the parent directory, and
the schema are all created on first genuine use, so `GET /health` boots and
answers 200 with no `var/` directory and no SQLite file on disk (AC1).

## Why SQLite, why no migration tool

See plan.md's Data / migrations section (DDIA rationale) for the full reasoning.
In short: this is a disposable, single-user, gitignored local file with no
deployed instance to migrate — Alembic's value (managing schema evolution across
environments you cannot drop) doesn't apply here. Schema evolution is instead a
`SCHEMA_USER_VERSION` bump in this module plus a `schema.sql` change; the
supported "upgrade path" for an incompatible change is deleting
`var/lightnotes.db` (documented in the project README) and letting the app
re-bootstrap an empty one.

## Row-level security — not available, compensated structurally

SQLite has no roles, policies, or session variables to enforce per-user
isolation. The compensating control lives in `app/services/photos.py`, not
here: every accessor there takes `owner_uid` as a mandatory first parameter and
scopes its query to it — there is no unscoped read to call by mistake. See
plan.md's Data section for the full argument (AC14/AC15 are its tests).

## Notes

- `PRAGMA foreign_keys = ON` does not persist in the database file — SQLite
  resets it to OFF for every new connection, so it must be (and is) reissued
  by `_open_connection()` on every connection this factory creates. Without it,
  every `ON DELETE CASCADE` in `schema.sql` is silently inert.
- `LIGHTNOTES_DB_PATH` (default `var/lightnotes.db`, `:memory:` in tests) is
  ordinary filesystem config, not a credential, so it is read directly from the
  environment rather than through `app/config/secrets.py`.
- An unwritable or missing `var/` directory never blocks app boot — it only
  surfaces when a DB-dependent route is actually hit, as a `DatabaseUnavailableError`.
  `app/errors.py` registers a dedicated handler for it (parallel to
  `BudgetUnavailable`) that maps it to the `storage_unavailable` envelope code,
  HTTP 503 — added in code-review remediation after a gap was found where any
  `/api/photos*` route hit an unopenable `var/` and fell through to the generic
  500 handler instead of this documented contract.
