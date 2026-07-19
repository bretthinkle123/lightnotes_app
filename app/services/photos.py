"""The ONLY module in this app that emits SQL against the `photos`/`results`
tables. Every accessor here takes `owner_uid` as a MANDATORY first
parameter — SQLite has no row-level security (no roles, no policies, no
session variables), so this module IS the enforcement layer plan.md's Data
section describes: an unscoped accessor (`get_photo(photo_id)`,
`list_all_photos()`) can never exist here by construction, and
`tests/test_pagination.py::test_no_unscoped_photo_accessor_exists` makes
that a tree-scanned CI gate rather than a code-review hope (AC15). AC26's
"no string-interpolated SQL" scan lives in the same test file, over this
module — and, as of T5, so does AC38's "every multi-row SELECT carries a
LIMIT" scan, which governs the keyset list + the ≤2-result-version read
below.

T4 introduced the module with its first two functions — the per-user
photo-count read behind the storage cap (AC22) and the persist-on-analyze
write (AC16). T5 added the three read paths behind history: the
keyset-paginated list, the single-photo detail read (including its result
versions), and the ownership check the image route uses before it ever
opens a file. T6 added the re-run write: `add_result_version_evicting_oldest`,
the insert-plus-eviction transaction behind the 2-version bound (AC18). T7
adds the two deletion writes: `delete_photo_for_owner` (AC23) and
`delete_all_data_for_owner` (AC24's DB half — relies on the SAME
`PRAGMA foreign_keys=ON` cascade `app/db/README.md` documents to remove
`photos`/`results` when the `users` row goes).
"""

import base64
import binascii
import importlib.metadata
import os
import sqlite3

from app.db import transaction, get_connection
from app.logging import get_logger

log = get_logger()

# Bumped alongside a material change to the analysis pipeline (decode,
# metrics, or prompt) — "which analyzer wrote this" (schema.sql's own
# comment, D7). Reuses the package's own version rather than maintaining a
# second, independently-drifting version string.
TOOL_VERSION = f"lightnotes/{importlib.metadata.version('lightnotes')}"

DEFAULT_MAX_PHOTOS_PER_USER = 100
_MAX_PHOTOS_ENV_VAR = "LIGHTNOTES_MAX_PHOTOS_PER_USER"


class PhotoLimitReached(RuntimeError):
    """Raised when persisting a new photo would push `owner_uid` past
    `LIGHTNOTES_MAX_PHOTOS_PER_USER`. Maps to 409 `photo_limit_reached`
    (app/errors.py). NEVER evicts an existing photo — a hard refusal, not
    silent data loss (plan.md "Per-user photo cap"). AC22.
    """

    def __init__(self, owner_uid: str, limit: int):
        self.owner_uid = owner_uid
        self.limit = limit
        super().__init__(f"owner {owner_uid!r} is already at the {limit}-photo cap")


def _max_photos_per_user() -> int:
    """Resolve the per-user photo cap, failing closed to the default on any
    missing/malformed/non-positive value.

    Ordinary non-secret config, read directly from the environment —
    mirrors `app/services/budget.py`'s `_daily_cap()` precedent (same
    fail-closed shape, same reasoning: a typo in the environment must
    degrade to a safe default, never to "unlimited").
    """
    raw = os.environ.get(_MAX_PHOTOS_ENV_VAR)
    if raw is None:
        return DEFAULT_MAX_PHOTOS_PER_USER
    try:
        value = int(raw)
    except ValueError:
        log.error(
            "malformed max-photos-per-user config, falling back to default",
            operation="photo.persist",
            error_type="ValueError",
        )
        return DEFAULT_MAX_PHOTOS_PER_USER
    if value < 1:
        log.error(
            "non-positive max-photos-per-user config, falling back to default",
            operation="photo.persist",
            error_type="ValueError",
        )
        return DEFAULT_MAX_PHOTOS_PER_USER
    return value


def count_photos_for_owner(owner_uid: str) -> int:
    """Return how many photos `owner_uid` currently owns — the read behind
    the per-user photo cap (AC22)."""
    connection = get_connection()
    row = connection.execute(
        "SELECT COUNT(*) AS photo_count FROM photos WHERE owner_uid = ?",
        (owner_uid,),
    ).fetchone()
    return row["photo_count"]


def ensure_owner_has_capacity(owner_uid: str) -> None:
    """Raise `PhotoLimitReached` if `owner_uid` is already at their photo
    cap. Checked BEFORE decode/metrics/the paid Claude call in the
    `/analyze` pipeline, so an over-cap caller is refused cheaply rather
    than after burning CPU or budget (plan.md "Backend — POST /analyze",
    step 7)."""
    limit = _max_photos_per_user()
    if count_photos_for_owner(owner_uid) >= limit:
        raise PhotoLimitReached(owner_uid, limit)


def _upsert_owner_row(connection, owner_uid: str, timestamp: str) -> None:
    """Ensure a `users` row exists for `owner_uid`, stamping `last_seen_at`.

    A gap plan.md's schema left implicit: `photos.owner_uid` is a `NOT NULL`
    foreign key to `users(uid)`, so the very first photo a caller ever
    persists would otherwise fail its FK constraint outright (verified
    empirically this session — the existing integration suite's first
    `/analyze` call raised `sqlite3.IntegrityError` before this upsert was
    added). Plan.md's Logging table names this event `auth.signin`
    ("first-seen user upsert") but never says which layer performs it. Done
    HERE — inside `persist_analysis`'s own transaction, the one write path
    that actually needs the row to exist — rather than in `app/auth/`,
    which stays free of any DB dependency; the user/photo/result rows this
    function writes then commit atomically or not at all. A caller who
    signs in but never uploads anything simply never gets a local `users`
    row, which is consistent with this being a photo tool: "having an
    account" here means "having analyzed something."

    Split into an `INSERT ... ON CONFLICT DO NOTHING` followed by an
    unconditional `UPDATE` (rather than one `INSERT ... ON CONFLICT DO
    UPDATE` statement) specifically so `cursor.rowcount` on the INSERT
    tells us whether this uid was genuinely first-seen (1) or already
    existed (0) — verified empirically against a real SQLite connection
    before relying on it — which is what lets `auth.signin` (AC35) fire
    only on a true first sign-in, not on every photo a returning user
    persists.
    """
    insert_cursor = connection.execute(
        "INSERT INTO users (uid, created_at, last_seen_at) VALUES (?, ?, ?) "
        "ON CONFLICT(uid) DO NOTHING",
        (owner_uid, timestamp, timestamp),
    )
    is_first_seen = insert_cursor.rowcount == 1
    connection.execute(
        "UPDATE users SET last_seen_at = ? WHERE uid = ?",
        (timestamp, owner_uid),
    )
    if is_first_seen:
        log.info("first-seen user upsert", operation="auth.signin", user_id=owner_uid)


def persist_analysis(
    owner_uid: str,
    *,
    photo_id: str,
    display_filename: str,
    extension: str,
    byte_size: int,
    created_at: str,
    result_id: str,
    focal: str,
    light: str,
    result_json: str,
) -> None:
    """Ensure the owner's `users` row exists, then insert one `photos` row
    and its first `results` row — all in a SINGLE transaction.

    Called only after a successful Claude call (a failed call never reaches
    this function — nothing is stored; AC16) and only after the blob itself
    has already been written to disk (`app/services/blobs.py`). If this
    transaction itself fails, the caller (`app/routes/analyze.py`) unlinks
    the just-written blob — this function only ever raises, it never
    touches the filesystem (plan.md "Persist order + fail-closed").
    """
    with transaction() as connection:
        _upsert_owner_row(connection, owner_uid, created_at)
        connection.execute(
            "INSERT INTO photos "
            "(id, owner_uid, display_filename, extension, byte_size, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (photo_id, owner_uid, display_filename, extension, byte_size, created_at),
        )
        connection.execute(
            "INSERT INTO results "
            "(id, photo_id, created_at, tool_version, focal, light, result_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (result_id, photo_id, created_at, TOOL_VERSION, focal, light, result_json),
        )
    log.info(
        "photo persisted",
        operation="photo.create",
        user_id=owner_uid,
        photo_id=photo_id,
        outcome="success",
    )


# ---------------------------------------------------------------------------
# Keyset cursor — base64url of `created_at|id`, validated both at the HTTP
# boundary (PhotoListQuery's anchored charset pattern, app/schemas.py) and
# again here after decoding (plan.md "Auth"'s two-stage validation shape,
# same discipline applied to the cursor: a cheap syntactic reject at the
# schema, then a semantic reject on the decoded content before it can reach
# a SQL parameter).
# ---------------------------------------------------------------------------


class InvalidCursorError(ValueError):
    """Raised when a cursor fails to base64url-decode, or decodes to
    something that isn't a genuine `created_at|id` pair. Maps to 422 at the
    route layer (re-using FastAPI's own RequestValidationError shape —
    app/routes/photos.py) — never reaches SQL (AC17, AC26)."""


def encode_cursor(created_at: str, photo_id: str) -> str:
    """Build the opaque pagination cursor for the row `(created_at, photo_id)`
    — the last row of a page, so the next page's query can resume strictly
    after it."""
    raw = f"{created_at}|{photo_id}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def decode_cursor(cursor: str) -> tuple[str, str]:
    """Decode a cursor back into its `(created_at, photo_id)` pair, raising
    `InvalidCursorError` on anything that isn't a genuine one — malformed
    base64, non-UTF8 bytes, a missing separator, or an empty half."""
    padded = cursor + "=" * (-len(cursor) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError) as error:
        raise InvalidCursorError("cursor did not base64url-decode to text") from error

    parts = raw.split("|", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise InvalidCursorError("decoded cursor is not a 'created_at|id' pair")
    return parts[0], parts[1]


# ---------------------------------------------------------------------------
# History reads — keyset list, single-photo detail, and the ownership check
# the image route uses. Every one of these is owner_uid-scoped (AC15); the
# list and results reads carry LIMIT (AC38, tree-scanned by
# tests/test_pagination.py); a cross-owner lookup returns no row, which the
# route layer turns into 404 rather than 403 (AC14).
# ---------------------------------------------------------------------------

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 50

_LIST_PHOTOS_FIRST_PAGE_SQL = (
    "SELECT id, display_filename, extension, byte_size, created_at "
    "FROM photos WHERE owner_uid = ? "
    "ORDER BY created_at DESC, id DESC LIMIT ?"
)
_LIST_PHOTOS_AFTER_CURSOR_SQL = (
    "SELECT id, display_filename, extension, byte_size, created_at "
    "FROM photos WHERE owner_uid = ? AND (created_at, id) < (?, ?) "
    "ORDER BY created_at DESC, id DESC LIMIT ?"
)


def list_photos_for_owner(
    owner_uid: str, *, limit: int, after: tuple[str, str] | None = None
) -> list[sqlite3.Row]:
    """Return up to `limit` of `owner_uid`'s photos, newest first, optionally
    starting strictly after the `(created_at, id)` pair a prior page ended
    on (keyset pagination — stable under concurrent inserts, unlike OFFSET;
    plan.md "History, detail, image, re-run, delete").

    `limit` has NO default (AC38): a caller cannot omit it and accidentally
    fetch an unbounded page. `PhotoListQuery` (app/schemas.py) is what
    actually bounds it 1-50 at the HTTP boundary.
    """
    connection = get_connection()
    if after is None:
        rows = connection.execute(
            _LIST_PHOTOS_FIRST_PAGE_SQL, (owner_uid, limit)
        ).fetchall()
    else:
        after_created_at, after_id = after
        rows = connection.execute(
            _LIST_PHOTOS_AFTER_CURSOR_SQL,
            (owner_uid, after_created_at, after_id, limit),
        ).fetchall()
    log.info(
        "photo history listed",
        operation="photo.list",
        user_id=owner_uid,
        outcome="success",
        count=len(rows),
    )
    return rows


def get_photo_for_owner(owner_uid: str, photo_id: str) -> sqlite3.Row | None:
    """Return `photo_id`'s row if — and only if — it is owned by
    `owner_uid`, else None. A primary-key equality read (`id = ?`, combined
    with the owner scope), so it is exempt from AC38's LIMIT requirement —
    it returns at most one row by construction. The route layer turns
    `None` into 404, uniformly for "doesn't exist" and "exists but isn't
    yours" (AC14 — a 403 would confirm existence).

    Deliberately does NOT select `owner_uid` itself — the caller already
    knows it (it's the scoping parameter), and the route layer spreads this
    row directly into `PhotoSummary`/`PhotoDetail` (`extra='forbid'`), which
    have no `owner_uid` field (ASVS 15.3.1: minimal response fields, never
    an internal/other-table column a caller doesn't need).

    Logs `photo.access_denied` (warning — "an attack signal", plan.md's
    Logging table) on every None result, and `photo.read` (info) on every
    hit. **A deliberate simplification, stated plainly:** this ONE function
    backs the ownership check for FOUR routes (detail/image/rerun/delete),
    so a successful rerun or delete request also emits a `photo.read` line
    as a side effect of its own ownership pre-check — not just `GET
    /api/photos/{id}` proper. Splitting a route-specific variant of this
    function only to vary the log line was judged not worth the
    duplication (YAGNI) — the log line is still an accurate statement
    ("this photo record was read and access was granted"), just not
    exclusively tied to the detail route.
    """
    connection = get_connection()
    row = connection.execute(
        "SELECT id, display_filename, extension, byte_size, created_at "
        "FROM photos WHERE owner_uid = ? AND id = ?",
        (owner_uid, photo_id),
    ).fetchone()
    if row is None:
        log.warning(
            "photo access denied",
            operation="photo.access_denied",
            user_id=owner_uid,
            photo_id=photo_id,
        )
    else:
        log.info(
            "photo read",
            operation="photo.read",
            user_id=owner_uid,
            photo_id=photo_id,
            outcome="success",
        )
    return row


class PhotoNotFoundForOwner(RuntimeError):
    """Raised by `add_result_version_evicting_oldest` if `photo_id` no
    longer belongs to `owner_uid` at write time. The route layer already
    checks ownership before ever calling this function (a cheap 404 before
    any decode/Claude work), so this is defense-in-depth against a genuine
    race (a concurrent delete-photo between that check and this write) —
    rare enough that it falls through to the generic 500 envelope rather
    than earning its own error code."""

    def __init__(self, owner_uid: str, photo_id: str):
        self.owner_uid = owner_uid
        self.photo_id = photo_id
        super().__init__(f"photo {photo_id!r} is not owned by {owner_uid!r}")


def add_result_version_evicting_oldest(
    owner_uid: str,
    *,
    photo_id: str,
    result_id: str,
    created_at: str,
    focal: str,
    light: str,
    result_json: str,
) -> None:
    """Insert a new result version for `photo_id` and evict everything
    except the 2 newest — in a SINGLE transaction (AC18's 2-version bound).

    Called only by `app/services/rerun.py`, only AFTER a successful Claude
    call. A failed or timed-out call never reaches this function at all, so
    the prior result versions are preserved INHERENTLY, by call order, not
    by a rollback path here (AC19 — plan.md "History, detail, image,
    re-run, delete").

    Re-verifies ownership INSIDE this transaction (not just trusting the
    route's earlier read) so `owner_uid` is genuinely load-bearing here,
    not a decorative parameter — the same discipline
    `list_results_for_photo`'s defense-in-depth JOIN already applies to
    reads, applied here to a write (AC15).
    """
    with transaction() as connection:
        owned = connection.execute(
            "SELECT id FROM photos WHERE owner_uid = ? AND id = ?",
            (owner_uid, photo_id),
        ).fetchone()
        if owned is None:
            raise PhotoNotFoundForOwner(owner_uid, photo_id)

        connection.execute(
            "INSERT INTO results "
            "(id, photo_id, created_at, tool_version, focal, light, result_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (result_id, photo_id, created_at, TOOL_VERSION, focal, light, result_json),
        )
        # Keep only the 2 newest by (created_at, id) DESC — self-correcting
        # (evicts down to 2 regardless of how many existed before this
        # insert), verified empirically this session against a real SQLite
        # connection across four consecutive inserts.
        connection.execute(
            "DELETE FROM results WHERE photo_id = ? AND id NOT IN ("
            "  SELECT id FROM results WHERE photo_id = ? "
            "  ORDER BY created_at DESC, id DESC LIMIT 2"
            ")",
            (photo_id, photo_id),
        )


def list_results_for_photo(owner_uid: str, photo_id: str) -> list[sqlite3.Row]:
    """Return `photo_id`'s stored result versions, newest first, capped at 2
    (the 2-version bound, AC18) — scoped through an explicit join back to
    `photos.owner_uid` rather than trusting a caller already checked
    ownership, so this function stays owner-scoped even if called on its
    own (AC15). `photo_id` alone is not a primary-key equality read against
    `results` (multiple result rows share one `photo_id`), so this carries
    an explicit `LIMIT 2` (AC38) — genuine defense-in-depth: it keeps this
    read bounded even if the 2-version invariant were ever broken by a bug
    elsewhere."""
    connection = get_connection()
    return connection.execute(
        "SELECT results.id, results.created_at, results.tool_version, "
        "results.focal, results.light, results.result_json "
        "FROM results JOIN photos ON photos.id = results.photo_id "
        "WHERE photos.owner_uid = ? AND results.photo_id = ? "
        "ORDER BY results.created_at DESC, results.id DESC LIMIT 2",
        (owner_uid, photo_id),
    ).fetchall()


def delete_photo_for_owner(owner_uid: str, photo_id: str) -> None:
    """Delete `photo_id`'s `photos` row (its `results` rows cascade via the
    live `PRAGMA foreign_keys=ON` connection — see `app/db/README.md`).

    The caller (`app/routes/photos.py`) already looked the row up via
    `get_photo_for_owner` to build the blob path BEFORE calling this (AC23:
    "capture the blob path before the row delete") — this function only
    ever deletes rows genuinely scoped to `owner_uid`, so it is naturally
    idempotent: deleting an already-gone or never-owned photo_id affects
    zero rows and does not raise.
    """
    with transaction() as connection:
        connection.execute(
            "DELETE FROM photos WHERE owner_uid = ? AND id = ?",
            (owner_uid, photo_id),
        )
    log.info(
        "photo deleted",
        operation="photo.delete",
        user_id=owner_uid,
        photo_id=photo_id,
        outcome="success",
    )


def delete_all_data_for_owner(owner_uid: str) -> None:
    """Delete `owner_uid`'s `users` row — the DB half of the delete-account
    cascade (AC24). Their `photos` rows cascade via `ON DELETE CASCADE` to
    `users`, and their `results` rows cascade again from `photos`, all
    through the SAME live `PRAGMA foreign_keys=ON` connection this module's
    every other write already depends on (`test_fk_cascade_actually_fires`
    proves this is the mechanism doing the work, not application code).

    Naturally idempotent: deleting an already-gone `uid` affects zero rows
    and does not raise — the retry-idempotent half of plan.md's "Deletion
    cascade" ordering rule. `claude_call_budget` is untouched by design: it
    holds no user reference at all.

    Counts photos/results BEFORE deleting (a cascaded delete's row count
    does not show up in the primary `DELETE`'s own `cursor.rowcount` — only
    directly-affected rows do) so the `account.delete` log line (plan.md
    "Logging": `user_id`, counts removed) reports genuine numbers rather
    than a fixed placeholder.
    """
    with transaction() as connection:
        photo_count = connection.execute(
            "SELECT COUNT(*) AS photo_count FROM photos WHERE owner_uid = ?",
            (owner_uid,),
        ).fetchone()["photo_count"]
        result_count = connection.execute(
            "SELECT COUNT(*) AS result_count FROM results "
            "JOIN photos ON photos.id = results.photo_id "
            "WHERE photos.owner_uid = ?",
            (owner_uid,),
        ).fetchone()["result_count"]
        connection.execute("DELETE FROM users WHERE uid = ?", (owner_uid,))
    log.info(
        "account deleted",
        operation="account.delete",
        user_id=owner_uid,
        photos_removed=photo_count,
        results_removed=result_count,
    )
