"""Unit tests for the app.main skeleton (T1).

T5 owns the full integration suite for /health (security headers, error
envelope, etc. — tests/integration/test_health.py). This file only covers
T1's own contract: the module imports cleanly and /health answers 200
without ANTHROPIC_API_KEY set, since main.py is the CI/smoke import target.

T12 adds the docs-honesty checks AC33 requires: README documents the exact
clone-and-run path (matched against .pipeline/smoke.env's own literals, not
a paraphrase that could silently drift) and the Makefile pins an exact
firebase-tools version rather than a floating `npx` invocation (O2).
"""

import importlib
import re
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_import_app_main_succeeds():
    """app.main must import without raising — the CI + smoke-check target."""
    module = importlib.import_module("app.main")
    assert hasattr(module, "app")


def test_health_returns_200_without_api_key(monkeypatch):
    """/health must be answerable with ANTHROPIC_API_KEY unset (smoke target)."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from app.main import app

    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readme_documents_run_path_and_byo_key():
    """AC33: README documents the whole clone-and-run path for a stranger —
    the EXACT start command, the one extra step (`make auth`), bring-your-own
    Anthropic key, the daily cap (and that a failed call still consumes it),
    "delete var/ to reset", and that history is stored locally and
    unencrypted.

    The start-command check has two honest modes:

    * On the pipeline host, `.pipeline/smoke.env` is the source of truth —
      README's start command must match its SMOKE_START_CMD literal exactly,
      so the docs can't silently drift from what the smoke check actually
      runs.
    * In CI (and any clean checkout) `.pipeline/smoke.env` is gitignored and
      absent, so there is nothing to sync against. Rather than skip the
      check, the test then asserts README documents the canonical run path
      literally — the venv-explicit `.venv/bin/python -m uvicorn app.main:app`
      invocation — so the documented run path is still verified.
    """
    readme = (REPO_ROOT / "README.md").read_text()

    smoke_env_path = REPO_ROOT / ".pipeline" / "smoke.env"
    if smoke_env_path.exists():
        smoke_env = smoke_env_path.read_text()
        start_cmd_match = re.search(r'SMOKE_START_CMD="([^"]+)"', smoke_env)
        assert start_cmd_match, "smoke.env's SMOKE_START_CMD is the source of truth for the documented start command"
        start_cmd = start_cmd_match.group(1)
        assert start_cmd in readme, (
            f"README's start command must match smoke.env's SMOKE_START_CMD exactly: {start_cmd!r}"
        )
    else:
        # CI / clean checkout: smoke.env is gitignored and absent, so there
        # is no source-of-truth literal to sync against. Assert the canonical
        # run path literally so this check never degrades to a silent no-op.
        assert ".venv/bin/python" in readme, "README must document the venv-explicit interpreter"
        assert "uvicorn app.main:app" in readme, "README must document the uvicorn app.main:app run command"
        assert ".venv/bin/python -m uvicorn app.main:app" in readme, (
            "README must document the canonical venv-explicit run command"
        )

    assert "make auth" in readme
    # The backend only accepts emulator-issued tokens with this env var set —
    # a fresh clone that skips it hits 401s on every signed-in request, so the
    # documented start sequence must pin it literally (live-session finding #2).
    assert "export FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099" in readme
    # The "entirely offline" claim is amended: sign-in loads one Google helper
    # script, so the docs must be honest that sign-in needs internet.
    assert "sign-in" in readme.lower() and "internet" in readme.lower()
    assert "bring your own" in readme.lower()
    assert "daily cap" in readme.lower()
    assert "consumes its share of the daily cap" in readme or "failed" in readme.lower()
    assert "delete `var/`" in readme or "delete var/" in readme.lower()
    assert "unencrypted" in readme.lower()


_LIVE_MODEL_DOCS = ("README.md", "system_architecture.md", "app/services/README.md")


def test_live_docs_name_the_current_model():
    """AC5: every LIVE doc naming the Claude model says claude-sonnet-5 and no
    longer mentions claude-opus-4-8 — README.md's "External integration" line,
    system_architecture.md's prose (x2) and Mermaid node label, and
    app/services/README.md's anthropic_client.py row."""
    for relative_path in _LIVE_MODEL_DOCS:
        text = (REPO_ROOT / relative_path).read_text()
        assert "claude-sonnet-5" in text, f"{relative_path} must name the current model"
        assert "claude-opus-4-8" not in text, f"{relative_path} must not still cite the retired model"


def test_decisions_history_is_not_rewritten():
    """Companion to the doc-sync check above: docs/decisions/** is a historical
    record of shipped features and must be left alone by a later model swap.
    Made real, not nominal — this walks the actual committed decision files and
    fails if claude-opus-4-8 has been silently scrubbed from any of them."""
    decisions_dir = REPO_ROOT / "docs" / "decisions"
    decision_files = sorted(decisions_dir.rglob("*.md"))
    assert decision_files, "expected at least one committed decision record under docs/decisions/"

    files_still_citing_opus = [
        path.relative_to(REPO_ROOT)
        for path in decision_files
        if "claude-opus-4-8" in path.read_text()
    ]
    assert files_still_citing_opus, (
        "expected at least one docs/decisions/** file to still cite claude-opus-4-8 — "
        "if none do, history may have been rewritten by the model swap"
    )
    # The specific feature-1 decision record the plan names as the historical
    # source of truth for the original model choice.
    feature_1_plan = decisions_dir / "feature-1-core-flow-ui" / "plan.md"
    assert feature_1_plan.exists()
    assert "claude-opus-4-8" in feature_1_plan.read_text()


def test_claude_md_drops_the_dangling_pipeline_citation():
    """CLAUDE.md's feature-3 deviation note cited `.pipeline/interventions.md`,
    but `.pipeline/` is gitignored and empty in any fresh clone. The dangling
    citation is dropped; the still-committed README.md pointer stays."""
    claude_md = (REPO_ROOT / "CLAUDE.md").read_text()

    assert ".pipeline/interventions.md" not in claude_md
    assert "feature-3 deviation (operator-directed)" in claude_md
    assert 'Scope & design decisions (Feature 3' in claude_md


def test_makefile_pins_firebase_tools_version():
    """AC33/O2: `make auth` invokes an EXACT `firebase-tools@MAJOR.MINOR.PATCH`
    — never a bare, floating `npx -y firebase-tools` — so clone-and-run stays
    reproducible over time regardless of whatever the newest firebase-tools
    happens to be on the day a stranger runs this."""
    makefile = (REPO_ROOT / "Makefile").read_text()

    version_match = re.search(r"^FIREBASE_TOOLS_VERSION\s*:=\s*(\d+\.\d+\.\d+)\s*$", makefile, re.MULTILINE)
    assert version_match, "Makefile must declare an exact MAJOR.MINOR.PATCH FIREBASE_TOOLS_VERSION"

    # The invocation must reference the pinned variable (Make expands this to
    # the exact MAJOR.MINOR.PATCH above at run time) — not a literal-string
    # duplicate, which could silently drift from the declared pin.
    assert "firebase-tools@$(FIREBASE_TOOLS_VERSION)" in makefile

    # No unpinned, floating invocation in an actual recipe line (a comment
    # is allowed to mention the floating form it deliberately avoided —
    # only tab-indented Make recipe lines are real commands that run).
    recipe_lines = [line for line in makefile.splitlines() if line.startswith("\t")]
    assert not any(re.search(r"npx\s+-y\s+firebase-tools(?!@)", line) for line in recipe_lines)
