"""Unit tests for app/services/budget.py — the daily Claude call cap
(plan.md "Spend control", Layer 3: the operator's hard bill-protection
requirement).

Covers the fail-closed config parse and the atomic reservation itself
(AC8, AC10, AC11), plus the AC37 structural guarantee that
`generate_recipe()` is the sole SDK chokepoint every one of these
protections actually gates.
"""

import ast
import sqlite3
from pathlib import Path

import pytest

from app import db
from app.services import budget

APP_ROOT = Path(__file__).resolve().parent.parent / "app"


# ---------------------------------------------------------------------------
# Config parsing — fail closed, never "unlimited" (AC10)
# ---------------------------------------------------------------------------


def test_malformed_cap_falls_back_to_default_never_unlimited(monkeypatch):
    """An unparseable LIGHTNOTES_DAILY_CLAUDE_CALL_CAP falls back to the
    documented default rather than ever being treated as unlimited."""
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "banana")

    assert budget._daily_cap() == budget.DEFAULT_DAILY_CAP


def test_negative_cap_falls_back_to_default(monkeypatch):
    """A negative cap is nonsensical config, not a valid narrower cap — it
    must not be honored literally."""
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "-5")

    assert budget._daily_cap() == budget.DEFAULT_DAILY_CAP


def test_unset_cap_uses_default(monkeypatch):
    """No configured cap at all resolves to the documented default (50)."""
    monkeypatch.delenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", raising=False)

    assert budget._daily_cap() == 50


def test_explicit_zero_cap_is_honored_literally(monkeypatch):
    """0 is a deliberate kill switch, not "unset" — it must resolve to
    exactly 0, never silently upgraded to the default."""
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "0")

    assert budget._daily_cap() == 0


def test_explicit_positive_cap_is_honored(monkeypatch):
    """An ordinary well-formed cap is used as configured."""
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "3")

    assert budget._daily_cap() == 3


# ---------------------------------------------------------------------------
# The atomic reservation itself (AC8, AC10, AC11)
# ---------------------------------------------------------------------------


def test_reserve_daily_call_allows_up_to_the_cap_then_raises(monkeypatch):
    """Exactly `cap` reservations succeed; the next one raises."""
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "2")

    budget.reserve_daily_call()
    budget.reserve_daily_call()
    with pytest.raises(budget.ClaudeBudgetExceeded):
        budget.reserve_daily_call()


def test_reserve_daily_call_with_cap_zero_refuses_the_first_call(monkeypatch):
    """The single-statement upsert sketched in plan.md's "Spend control"
    section would wrongly *allow* the very first call of a brand-new day
    even with cap=0 — a plain INSERT has no WHERE-gated path when there is
    no existing conflicting row (verified empirically before writing this
    module; see budget.py's reserve_daily_call docstring). This pins the
    fix: today's row is seeded at 0 calls before the conditional increment,
    so cap=0 refuses unconditionally, including the first call of the day.
    """
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "0")

    with pytest.raises(budget.ClaudeBudgetExceeded):
        budget.reserve_daily_call()


def test_reserve_daily_call_counts_repeated_attempts(monkeypatch):
    """The reservation's own counter increments correctly across repeated
    calls within the cap — the durable, attempts-based tally AC11 relies on."""
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "5")

    for _ in range(3):
        budget.reserve_daily_call()

    today = budget._today_utc()
    row = db.get_connection().execute(
        "SELECT calls FROM claude_call_budget WHERE day = ?", (today,)
    ).fetchone()
    assert row["calls"] == 3


def test_reserve_daily_call_fails_closed_on_store_error(monkeypatch):
    """A budget-store error is refused (maps to 503), never silently
    treated as "allowed" just because the store couldn't be reached."""

    def _broken_transaction():
        raise sqlite3.OperationalError("simulated store failure")

    monkeypatch.setattr(budget, "transaction", _broken_transaction)

    with pytest.raises(budget.BudgetUnavailable):
        budget.reserve_daily_call()


# ---------------------------------------------------------------------------
# AC37 — the SDK chokepoint is structurally enforced, not just claimed
# ---------------------------------------------------------------------------


def _iter_app_python_files():
    """Every .py file under app/ — the tree this AST scan covers."""
    return APP_ROOT.rglob("*.py")


def _root_module_names(node: ast.AST) -> list[str]:
    """Return the root module name(s) an Import/ImportFrom node references.

    Matching the import's ROOT module — not a substring of the source
    text — is what distinguishes the third-party `anthropic` package from
    the local `app.services.anthropic_client` facade module: a naive
    `grep -r anthropic app/` would false-positive on the legitimate
    `from app.services import anthropic_client` import in recipe.py.
    """
    if isinstance(node, ast.Import):
        return [alias.name.split(".")[0] for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.module:
        return [node.module.split(".")[0]]
    return []


def test_anthropic_sdk_is_only_called_at_the_capped_chokepoint():
    """AC37: (a) app/services/anthropic_client.py is the only file under
    app/**/*.py that imports the `anthropic` package (root-module match);
    (b) every `anthropic.Anthropic(...)` construction and every
    `client.messages.*` call in that file is lexically inside
    `generate_recipe`'s body — so no sibling function sharing the module
    could skip the budget reservation. Together these mean every paid
    call in the tree passes through the one function that holds the
    reservation, including from paths that do not exist yet.
    """
    importer_files = set()
    for path in _iter_app_python_files():
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if "anthropic" in _root_module_names(node):
                    importer_files.add(path)

    expected_sole_importer = APP_ROOT / "services" / "anthropic_client.py"
    assert importer_files, "no module imports the anthropic SDK at all — has it been removed?"
    assert importer_files == {expected_sole_importer}, (
        "app/services/anthropic_client.py must be the ONLY importer of the "
        f"anthropic package under app/; found also: "
        f"{importer_files - {expected_sole_importer}}"
    )

    module_tree = ast.parse(
        expected_sole_importer.read_text(), filename=str(expected_sole_importer)
    )
    generate_recipe_node = next(
        node
        for node in ast.walk(module_tree)
        if isinstance(node, ast.FunctionDef) and node.name == "generate_recipe"
    )
    nodes_inside_generate_recipe = set(ast.walk(generate_recipe_node))

    def _is_anthropic_construction_or_call(node: ast.AST) -> bool:
        """True for `anthropic.Anthropic(...)` or any `<x>.messages.<y>(...)`
        call node — the two SDK access shapes this facade uses."""
        if not isinstance(node, ast.Call):
            return False
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and func.attr == "Anthropic"
            and isinstance(func.value, ast.Name)
            and func.value.id == "anthropic"
        ):
            return True
        return bool(
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Attribute)
            and func.value.attr == "messages"
        )

    offending_nodes = [
        node
        for node in ast.walk(module_tree)
        if _is_anthropic_construction_or_call(node) and node not in nodes_inside_generate_recipe
    ]
    assert not offending_nodes, (
        "found an anthropic SDK construction/call OUTSIDE generate_recipe() in "
        f"{expected_sole_importer} — every paid call must go through the one "
        "function that holds the budget reservation"
    )
