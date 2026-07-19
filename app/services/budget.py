"""The Claude daily call cap — the operator's hard bill-protection control
(plan.md "Spend control", Layer 3).

`reserve_daily_call()` is the only entry point: it atomically reserves one
call against a hard ceiling on total Claude calls per UTC day, across every
user and every path, before `app/services/anthropic_client.py:generate_recipe`
is allowed to make the actual paid SDK call. This is the only module that
reads or writes the `claude_call_budget` table.
"""

import datetime
import os
import sqlite3

from app.db import DatabaseUnavailableError, transaction
from app.logging import get_logger

log = get_logger()

# Never treated as "unlimited" — a missing or malformed config value always
# falls back to this, so a typo in the environment cannot remove the bill
# ceiling (AC10).
DEFAULT_DAILY_CAP = 50

_ENV_VAR = "LIGHTNOTES_DAILY_CLAUDE_CALL_CAP"


class ClaudeBudgetExceeded(RuntimeError):
    """Raised when today's UTC call cap has already been reached (or the
    cap is configured to 0 — a deliberate kill switch). Maps to
    429 `daily_cap_reached` (app/errors.py)."""

    def __init__(self, day: str, cap: int):
        self.day = day
        self.cap = cap
        super().__init__(f"the daily Claude call cap of {cap} has been reached for {day}")


class BudgetUnavailable(RuntimeError):
    """Raised when the local budget store could not be reached — the
    request is refused rather than letting an uncounted paid call through
    (fail-closed; AC10). Maps to 503 `budget_unavailable` (app/errors.py)."""


def _daily_cap() -> int:
    """Resolve the configured daily call cap, failing closed.

    A missing, unparseable, or negative value all fall back to
    `DEFAULT_DAILY_CAP` and (for the latter two) log an `error` — this is
    ordinary non-secret config, not a credential, so it is read directly
    from the environment rather than through `app/config/secrets.py`
    (mirrors the existing `ALLOWED_ORIGINS` precedent). An explicit,
    well-formed `0` is honored literally: it is a deliberate kill switch,
    not "unset".
    """
    raw = os.environ.get(_ENV_VAR)
    if raw is None:
        return DEFAULT_DAILY_CAP
    try:
        value = int(raw)
    except ValueError:
        log.error(
            "malformed daily cap config, falling back to default",
            operation="claude.budget.error",
            error_type="ValueError",
        )
        return DEFAULT_DAILY_CAP
    if value < 0:
        log.error(
            "negative daily cap config, falling back to default",
            operation="claude.budget.error",
            error_type="ValueError",
        )
        return DEFAULT_DAILY_CAP
    return value


def _today_utc() -> str:
    """Return today's UTC date as ``YYYY-MM-DD`` — the budget table's key,
    so the cap resets at UTC midnight regardless of the operator's locale.
    """
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


def reserve_daily_call() -> None:
    """Atomically reserve one Claude call against today's cap, or raise.

    Must be called exactly once per attempted paid call, and BEFORE the SDK
    is invoked — the sole caller is
    `app/services/anthropic_client.py:generate_recipe`, so every path that
    can trigger a paid call is covered by construction (AC9), a property a
    tree-scan test (AC37) enforces rather than leaves to convention.

    This counts attempts, not successes: the counter is never decremented
    if the Claude call that follows fails, because (a) a failed call still
    incurs cost, and (b) refunding on failure would let a reliably-failing
    loop bypass the cap entirely (AC11).

    Implementation note — this deliberately differs from the single-
    statement upsert sketched in plan.md's "Spend control" section
    (``INSERT ... ON CONFLICT DO UPDATE ... WHERE calls < ? RETURNING``):
    that statement has no ``WHERE``-gated path for the plain-INSERT branch,
    so it wrongly *allows* the very first call of a brand-new day even when
    the cap is configured to 0 (verified empirically — a fresh PRIMARY KEY
    row is inserted unconditionally, since the ``WHERE`` clause only gates
    the UPDATE side of an upsert). The two-statement form below seeds
    today's row at 0 calls first (a no-op if it already exists), THEN does
    the conditional increment — so a cap of 0 refuses unconditionally,
    including the first call of the day. Both statements run inside the
    same `app.db.transaction()`, which this app's single-writer-process
    model (see plan.md's DDIA rationale) serializes with one process-wide
    lock, so this remains a genuine atomic reservation with no read-then-
    write race window for two concurrent requests.

    Raises:
        ClaudeBudgetExceeded: today's cap has already been reached.
        BudgetUnavailable: the local budget store could not be reached —
            fails closed; no Claude call is made when this fires.
    """
    # Logging for both failure modes below happens in app/errors.py's
    # exception handlers (claude.budget.error / claude.budget.exceeded),
    # not here — this module only raises; the envelope facade owns
    # translating a domain exception into a logged, client-safe response,
    # matching the rest of this codebase's error-handling convention
    # (see AnalysisUnavailable in app/errors.py).
    cap = _daily_cap()
    today = _today_utc()
    try:
        with transaction() as connection:
            connection.execute(
                "INSERT INTO claude_call_budget(day, calls) VALUES (?, 0) "
                "ON CONFLICT(day) DO NOTHING",
                (today,),
            )
            row = connection.execute(
                "UPDATE claude_call_budget SET calls = calls + 1 "
                "WHERE day = ? AND calls < ? "
                "RETURNING calls",
                (today, cap),
            ).fetchone()
    except (sqlite3.Error, DatabaseUnavailableError) as exc:
        raise BudgetUnavailable("the local call budget could not be reached") from exc

    if row is None:
        raise ClaudeBudgetExceeded(today, cap)
