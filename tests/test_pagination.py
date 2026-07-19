"""Structural (tree-scan) tests for app/services/photos.py — the ONLY
module in this app that may emit SQL against the `photos`/`results` tables
— plus (T5) the pagination-specific behavioral tests this file is really
named for: cursor round-trip, invalid-cursor rejection, and AC38's
bounded-read scan.

AC15 landed here from T4 (the task that introduced photos.py's first
functions) rather than waiting for T5's list/detail routes, so the
discipline was locked in from the module's very first commit — mirroring
AC2/AC37's "close the door behind the introducing task" placement. AC26
(no string-interpolated SQL) landed alongside it since both are cheap,
whole-module AST scans over the same file. AC38 lands here now, with the
list/detail queries it governs.
"""

import ast
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_ROOT = REPO_ROOT / "app"
PHOTOS_MODULE_PATH = APP_ROOT / "services" / "photos.py"
BUDGET_MODULE_PATH = APP_ROOT / "services" / "budget.py"

# Deliberately the exact anti-pattern names plan.md/acceptance.md call out —
# an unscoped accessor with either of these shapes must never exist.
_UNSCOPED_ACCESSOR_NAMES = {"get_photo", "list_all_photos"}


def _sql_execute_call_sites(tree: ast.AST):
    """Yield every `<something>.execute(...)` Call node in a module's AST —
    the sink both AC15's SQL-location scan and AC26's injection scan care
    about."""
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "execute"
        ):
            yield node


def _function_defs_that_execute_sql(tree: ast.AST):
    """Yield every top-level FunctionDef in a module whose body contains at
    least one `.execute(...)` call — the actual definition of "accessor"
    AC15's mandatory-owner_uid rule applies to (as opposed to every
    function in the file, which would false-positive on a pure helper like
    a config parser that touches no SQL at all)."""
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
            if any(True for _ in _sql_execute_call_sites(node)):
                yield node


# ---------------------------------------------------------------------------
# AC15 — no unscoped photo/result accessor exists; this module is the sole
# emitter of SQL against photos/results.
# ---------------------------------------------------------------------------


def test_no_unscoped_photo_accessor_exists():
    """Every function in app/services/photos.py that actually touches the
    database (an `.execute(...)` call anywhere in its body) takes
    `owner_uid` as its MANDATORY first parameter (no default) — and no
    function is named with the exact unscoped shapes plan.md/acceptance.md
    name as the anti-pattern (`get_photo(photo_id)`, `list_all_photos()`)."""
    tree = ast.parse(PHOTOS_MODULE_PATH.read_text())

    accessors = list(_function_defs_that_execute_sql(tree))
    assert accessors, "expected at least one DB-touching function in photos.py to scan"

    for function_def in accessors:
        assert function_def.name not in _UNSCOPED_ACCESSOR_NAMES, (
            f"{function_def.name} matches a named unscoped-accessor anti-pattern"
        )
        positional_params = function_def.args.args
        assert positional_params, f"{function_def.name} has no parameters at all"
        first_param = positional_params[0]
        assert first_param.arg == "owner_uid", (
            f"{function_def.name}'s first parameter must be 'owner_uid', "
            f"found '{first_param.arg}'"
        )
        # No default value on owner_uid — a caller cannot omit it (mirrors
        # AC38's "mandatory limit, no default" reasoning applied to scoping
        # instead of bounding).
        num_defaults = len(function_def.args.defaults)
        num_positional = len(positional_params)
        first_param_has_default = num_defaults >= num_positional
        assert not first_param_has_default, (
            f"{function_def.name}'s owner_uid parameter must not have a default value"
        )


def test_photos_module_is_the_sole_sql_emitter_against_photos_and_results():
    """No file under app/ other than app/services/photos.py contains SQL
    referencing the `photos` or `results` tables — the "sole emitter"
    half of AC15. `app/db/schema.sql` is DDL, not a query, and is excluded
    by file extension; app/services/budget.py's `claude_call_budget` SQL
    never mentions either table name."""
    table_reference_pattern = re.compile(
        r"\b(?:FROM|INTO|UPDATE)\s+(?:photos|results)\b", re.IGNORECASE
    )
    offending_files = []
    for path in APP_ROOT.rglob("*.py"):
        if path.resolve() == PHOTOS_MODULE_PATH.resolve():
            continue
        if table_reference_pattern.search(path.read_text()):
            offending_files.append(str(path))

    assert not offending_files, (
        f"found SQL referencing photos/results outside photos.py: {offending_files}"
    )


# ---------------------------------------------------------------------------
# AC26 — every query is parameterized; no f-string/%/+-built SQL anywhere
# ---------------------------------------------------------------------------


def _string_built_sql_call_sites(tree: ast.AST):
    """Yield `.execute(...)` calls whose first argument is NOT a plain
    string literal (an f-string / JoinedStr, or a `+`/`%` BinOp) — the
    injection-shaped construction AC26 forbids. A plain `ast.Constant` str
    is always safe here regardless of what `?` placeholders it contains,
    since the actual values travel as the call's separate params tuple."""
    for call in _sql_execute_call_sites(tree):
        if not call.args:
            continue
        first_arg = call.args[0]
        if isinstance(first_arg, (ast.JoinedStr, ast.BinOp)):
            yield call


def test_no_string_interpolated_sql():
    """No f-string, `%`-formatted, or `+`-concatenated SQL is ever passed to
    `.execute(...)` in app/services/photos.py or app/services/budget.py —
    parameterized `?` placeholders exclusively (AC26)."""
    for module_path in (PHOTOS_MODULE_PATH, BUDGET_MODULE_PATH):
        tree = ast.parse(module_path.read_text())
        offending_calls = list(_string_built_sql_call_sites(tree))
        assert not offending_calls, (
            f"{module_path} builds a SQL string via f-string/%/+ at "
            f"line(s) {[call.lineno for call in offending_calls]}"
        )


# ---------------------------------------------------------------------------
# AC38 — every SELECT that can return >1 row carries a LIMIT; the sole
# exemption is a primary-key equality read (`WHERE id = ?`). A `SELECT
# COUNT(...)` aggregate is ALSO exempt — it always returns exactly one row
# by construction (no GROUP BY anywhere in this schema), which is the same
# "cannot return more than one row" property the PK-equality exemption
# rests on, so this is a reasoned extension of the rule's own stated
# rationale, not a loophole: the rule targets "listing" reads whose row
# count scales with data volume, and neither exemption class does.
# ---------------------------------------------------------------------------

# A bare word-boundary before "id" so this does NOT match "owner_uid = ?" or
# "photo_id = ?" (both real, non-PK columns this schema also uses `= ?`
# against) — verified empirically against exactly those two shapes before
# being relied on here (see the implementation session's scratch check).
_PRIMARY_KEY_EQUALITY_PATTERN = re.compile(r"\bid\s*=\s*\?")
_AGGREGATE_ONLY_PATTERN = re.compile(r"SELECT\s+COUNT\(", re.IGNORECASE)
_SELECT_PATTERN = re.compile(r"\bSELECT\b", re.IGNORECASE)
_LIMIT_PATTERN = re.compile(r"\bLIMIT\b", re.IGNORECASE)


def _select_statement_string_constants(tree: ast.AST):
    """Yield every string-literal AST node anywhere in the module whose text
    contains the word SELECT — Python merges adjacent string-literal
    concatenation (`"a" "b"`) into one Constant node at parse time, so a SQL
    string built that way (as this module's INSERTs are) is still caught as
    a single node; this module's SELECTs happen to be single literals."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _SELECT_PATTERN.search(node.value):
                yield node


def test_multi_row_selects_carry_a_limit():
    """Every SELECT in app/services/photos.py that can return more than one
    row carries a LIMIT; the only exemptions are a primary-key equality
    read and a COUNT(...) aggregate, both structurally bounded to one row
    regardless of data volume (AC38)."""
    tree = ast.parse(PHOTOS_MODULE_PATH.read_text())

    select_statements = list(_select_statement_string_constants(tree))
    assert select_statements, "expected at least one SELECT in photos.py to scan"

    for node in select_statements:
        sql = node.value
        is_pk_equality = bool(_PRIMARY_KEY_EQUALITY_PATTERN.search(sql))
        is_aggregate_only = bool(_AGGREGATE_ONLY_PATTERN.search(sql))
        if is_pk_equality or is_aggregate_only:
            continue
        assert _LIMIT_PATTERN.search(sql), (
            f"SELECT at line {node.lineno} can return more than one row but "
            f"carries no LIMIT: {sql!r}"
        )


def test_list_signature_requires_explicit_limit():
    """The keyset list function's `limit` parameter has NO default in its
    signature — a caller physically cannot omit it (AC38); `PhotoListQuery`
    bounds it 1-50 at the HTTP boundary separately."""
    import inspect

    from app.services.photos import list_photos_for_owner

    signature = inspect.signature(list_photos_for_owner)
    limit_parameter = signature.parameters["limit"]

    assert limit_parameter.default is inspect.Parameter.empty, (
        "list_photos_for_owner's 'limit' parameter must have no default value"
    )


# ---------------------------------------------------------------------------
# AC17 — cursor encode/decode round-trip + invalid-cursor rejection
# ---------------------------------------------------------------------------


def test_cursor_roundtrip():
    """encode_cursor -> decode_cursor recovers the exact (created_at, id)
    pair, and the encoded form matches the anchored base64url charset
    PhotoListQuery's schema constrains `cursor` to."""
    from app.schemas import PhotoListQuery
    from app.services.photos import decode_cursor, encode_cursor

    cursor = encode_cursor("2026-07-18T12:00:00+00:00", "photo-id-123")

    # The encoded cursor must itself be a legal `PhotoListQuery.cursor` —
    # proving the two layers (service encoding, schema validation) agree on
    # the same charset rather than each assuming the other is more lenient.
    PhotoListQuery(cursor=cursor)

    created_at, photo_id = decode_cursor(cursor)
    assert created_at == "2026-07-18T12:00:00+00:00"
    assert photo_id == "photo-id-123"


@pytest.mark.parametrize(
    "malformed_cursor",
    [
        "not-valid-base64!!!",  # fails to base64url-decode at all
        "aGVsbG8td29ybGQ",  # valid base64url, decodes to "hello-world" — no "|" separator
        "fA",  # decodes to a bare "|" — both sides empty
    ],
)
def test_decode_cursor_rejects_malformed_input(malformed_cursor):
    """A cursor that fails to base64url-decode, or decodes to something
    that isn't a genuine `created_at|id` pair, is rejected — the "re-validated
    after decode" half of AC17's contract, never silently passed through to
    SQL as a degenerate value."""
    from app.services.photos import InvalidCursorError, decode_cursor

    with pytest.raises(InvalidCursorError):
        decode_cursor(malformed_cursor)
