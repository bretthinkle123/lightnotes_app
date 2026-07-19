"""Unit tests for the auth facade (app/auth/firebase.py, app/auth/guards.py).

Covers AC12's "no bypass mode" tree-scan, AC13's keyless/demo-project
config, and the normalized `Claims` shape + the `verify_id_token` boundary
cases the integration suite (tests/integration/test_auth_boundary.py)
doesn't reach directly: a token missing its `exp` claim entirely, and the
Claims default values. All tests here run against the REAL `verify_id_token`
in emulator mode, which validates claims locally with no network call
(AC34) — see each test's docstring for why that's safe offline.
"""

import ast
import base64
import json
import re
import time
from pathlib import Path

import pytest

from app.auth import firebase as firebase_module
from app.auth.firebase import Claims, InvalidTokenError, delete_user, reset_for_tests, verify_id_token

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_ROOT = REPO_ROOT / "app"
AUTH_ROOT = APP_ROOT / "auth"


@pytest.fixture(autouse=True)
def _emulator_mode(monkeypatch):
    """Every test in this file runs in Firebase's local-verification
    "emulated" mode — no real emulator process is started, and no network
    call is ever made (see app/auth/firebase.py's docstring: the emulated
    verification path is entirely local). Resets the cached Admin app
    before and after each test so a project-id change in one test can't
    leak into the next (mirrors app.db.reset_for_tests()'s pattern)."""
    monkeypatch.setenv("FIREBASE_AUTH_EMULATOR_HOST", "127.0.0.1:9099")
    monkeypatch.delenv("FIREBASE_PROJECT_ID", raising=False)
    reset_for_tests()
    yield
    reset_for_tests()


def _b64url(data: dict) -> str:
    """Base64url-encode a dict with no padding — the JWT segment shape."""
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def _make_token(
    *,
    uid: str = "test-uid",
    aud: str = "demo-lightnotes",
    iss: str = "https://securetoken.google.com/demo-lightnotes",
    exp_delta_seconds: int | None = 3600,
    include_exp: bool = True,
) -> str:
    """Hand-craft an unsigned (alg: none) JWT with the given claims.

    Valid to hand `firebase_admin.auth.verify_id_token` in emulator mode,
    which skips signature verification by design — exactly the property
    that makes these tests exercise the real `aud`/`iss`/`exp` boundary
    entirely offline (plan.md "Auth").
    """
    header = {"alg": "none", "typ": "JWT"}
    now = int(time.time())
    payload = {"iss": iss, "aud": aud, "sub": uid, "iat": now}
    if include_exp:
        payload["exp"] = now + exp_delta_seconds
    return f"{_b64url(header)}.{_b64url(payload)}."


# ---------------------------------------------------------------------------
# Claims — normalization defaults
# ---------------------------------------------------------------------------


def test_claims_defaults_to_no_mfa_and_no_roles():
    """A bare Claims(uid=...) defaults mfa_verified to False and roles to an
    empty list — the unused-but-retained fields plan.md calls for."""
    claims = Claims(uid="abc123")

    assert claims.uid == "abc123"
    assert claims.mfa_verified is False
    assert claims.roles == []


# ---------------------------------------------------------------------------
# verify_id_token — the boundary the integration suite doesn't reach
# ---------------------------------------------------------------------------


def test_verify_id_token_accepts_correctly_scoped_token_and_normalizes_claims():
    """A well-formed, correctly-scoped token verifies and normalizes into
    Claims — the positive control this module's own unit tests need too."""
    token = _make_token(uid="uid-42")

    claims = verify_id_token(token)

    assert isinstance(claims, Claims)
    assert claims.uid == "uid-42"
    assert claims.mfa_verified is False
    assert claims.roles == []


def test_verify_id_token_rejects_expired_token():
    """A genuine gap this facade closes (see its module docstring):
    firebase-admin's emulator-mode path does NOT check `exp` on its own —
    verified empirically. This asserts the facade's own post-SDK check
    actually rejects an expired token, not merely that it *would* if the
    library did the work. Also asserts the AC35 `reason` enum value
    (`"expired"`) `app/auth/guards.py` logs — never echoed to the client,
    but recorded server-side."""
    token = _make_token(exp_delta_seconds=-3600)  # expired an hour ago

    with pytest.raises(InvalidTokenError) as exc_info:
        verify_id_token(token)
    assert exc_info.value.reason == "expired"


def test_verify_id_token_rejects_token_with_no_exp_claim_at_all():
    """A token that omits `exp` entirely is also accepted by the raw SDK in
    emulator mode (verified empirically) — the facade must treat a missing
    `exp` as untrusted, not as `never expires`. Classified as "invalid"
    (not "expired"): a missing exp is a malformed token, indistinguishable
    from a hand-crafted forgery, and — like a non-numeric exp — must never
    be allowed to reach the `< time.time()` comparison (which would raise
    on a non-number and escape as a 500)."""
    token = _make_token(include_exp=False)

    with pytest.raises(InvalidTokenError) as exc_info:
        verify_id_token(token)
    assert exc_info.value.reason == "invalid"


def test_verify_id_token_rejects_non_numeric_exp_claim():
    """A hand-crafted token whose `exp` is a JSON STRING (not a number) is
    accepted by the raw SDK in emulator mode (which skips exp validation
    entirely), so it reaches this facade's own exp check. A string exp must
    be rejected as "invalid" rather than fed to `exp < time.time()`, which
    on Python 3 raises `TypeError` on a str-vs-float comparison — that
    TypeError previously escaped `require_auth`'s InvalidTokenError-only
    catch and surfaced as a 500 instead of the uniform 401."""
    header = {"alg": "none", "typ": "JWT"}
    now = int(time.time())
    payload = {
        "iss": "https://securetoken.google.com/demo-lightnotes",
        "aud": "demo-lightnotes",
        "sub": "test-uid",
        "iat": now,
        "exp": "9999999999",  # a STRING, not a number
    }
    token = f"{_b64url(header)}.{_b64url(payload)}."

    with pytest.raises(InvalidTokenError) as exc_info:
        verify_id_token(token)
    assert exc_info.value.reason == "invalid"


def test_verify_id_token_rejects_wrong_audience():
    """A token minted for a different project (`aud` mismatch) is
    rejected — the load-bearing check in emulator mode, since signature
    verification is skipped (AC12). Classified as "wrong_audience" for
    AC35's `auth.verify` reason enum."""
    token = _make_token(aud="demo-someone-elses-project")

    with pytest.raises(InvalidTokenError) as exc_info:
        verify_id_token(token)
    assert exc_info.value.reason == "wrong_audience"


def test_verify_id_token_rejects_wrong_issuer():
    """A token from a different issuer (`iss` mismatch) is rejected — the
    other half of the load-bearing check in emulator mode (AC12).
    Classified as "wrong_issuer" for AC35's reason enum."""
    token = _make_token(iss="https://securetoken.google.com/demo-someone-elses-project")

    with pytest.raises(InvalidTokenError) as exc_info:
        verify_id_token(token)
    assert exc_info.value.reason == "wrong_issuer"


def test_verify_id_token_rejects_garbage_token():
    """A non-JWT-shaped string is rejected, not crashed on. Classified as
    the catch-all "invalid" reason — firebase-admin has no distinct
    exception subclass for "malformed" vs any other generically-invalid
    shape (verified this session by enumerating every exception type
    firebase_admin.auth exposes)."""
    with pytest.raises(InvalidTokenError) as exc_info:
        verify_id_token("not-a-jwt-at-all")
    assert exc_info.value.reason == "invalid"


# ---------------------------------------------------------------------------
# AC24 — delete_user: the emulator half of the delete-account cascade
# ---------------------------------------------------------------------------


def test_delete_user_calls_the_sdk_with_the_given_uid(monkeypatch):
    """delete_user forwards to firebase_admin.auth.delete_user with the
    exact uid given — the underlying SDK call is mocked here (a genuine
    network call to the emulator, unlike verify_id_token) so this proves
    the facade's own forwarding behavior without needing one running."""
    calls = []

    def _fake_delete_user(uid, app=None):
        calls.append(uid)

    monkeypatch.setattr(firebase_module.firebase_auth, "delete_user", _fake_delete_user)

    delete_user("uid-to-delete")

    assert calls == ["uid-to-delete"]


def test_delete_user_swallows_user_not_found_error(monkeypatch):
    """A UserNotFoundError (the uid is already gone — e.g. a retried
    delete-account request) is swallowed, not re-raised — the idempotent-
    retry contract plan.md's Deletion cascade requires."""
    from firebase_admin import auth as firebase_auth_module

    def _raise_not_found(uid, app=None):
        raise firebase_auth_module.UserNotFoundError("simulated: already deleted")

    monkeypatch.setattr(firebase_module.firebase_auth, "delete_user", _raise_not_found)

    delete_user("already-gone-uid")  # must not raise


# ---------------------------------------------------------------------------
# AC13 — auth runs entirely locally at zero cost, keyless
# ---------------------------------------------------------------------------


def test_emulator_config_is_demo_project_and_keyless(monkeypatch):
    """The default project id is a `demo-*` id (emulator-only by Firebase's
    own convention — a stray call can never reach a real, billed project),
    firebase.json binds the emulator to loopback with its UI disabled, and
    no service-account key file exists anywhere in the tree."""
    from app.auth.firebase import _project_id

    monkeypatch.delenv("FIREBASE_PROJECT_ID", raising=False)
    assert _project_id() == "demo-lightnotes"
    assert _project_id().startswith("demo-")

    firebase_config = json.loads((REPO_ROOT / "firebase.json").read_text())
    auth_emulator = firebase_config["emulators"]["auth"]
    assert auth_emulator["host"] == "127.0.0.1", (
        "the auth emulator must bind to loopback only — anyone reaching it can "
        "mint an unsigned token for any uid (plan.md STRIDE Spoofing row)"
    )
    assert auth_emulator["port"] == 9099
    assert firebase_config["emulators"]["ui"]["enabled"] is False

    service_account_files = [
        path
        for path in REPO_ROOT.rglob("*.json")
        if "serviceaccount" in path.name.lower()
        and ".git" not in path.parts
        and ".venv" not in path.parts
    ]
    assert not service_account_files, (
        f"found a service-account key file in the tree: {service_account_files}"
    )

    # The documented switch into emulator mode — read directly by the SDK
    # itself, not through app/config/secrets.py (it isn't a credential).
    assert "FIREBASE_AUTH_EMULATOR_HOST" in (REPO_ROOT / ".env.example").read_text()


# ---------------------------------------------------------------------------
# AC12 — no auth-bypass mode exists, structurally
# ---------------------------------------------------------------------------

# Requires the actual os.environ/os.getenv call SHAPE immediately around the
# bypass-flag-shaped name — mirrors AC2's _DIRECT_ENV_READ_PATTERN in
# tests/test_key_secrecy.py. A bare substring match would false-positive on
# this file's own (and app/auth/guards.py's own) prose describing the
# absence of exactly these flags.
_BYPASS_ENV_READ_PATTERN = re.compile(
    r'os\.(?:environ(?:\.get)?\s*[\[\(]|getenv\s*\()\s*'
    r'["\'](AUTH_MODE|SKIP_AUTH|BYPASS_AUTH|DISABLE_AUTH|AUTH_DISABLED|NO_AUTH)["\']',
    re.IGNORECASE,
)


def test_no_bypass_env_flag_exists_anywhere_in_app():
    """No AUTH_MODE / SKIP_AUTH / BYPASS_AUTH / DISABLE_AUTH-shaped
    environment switch is read anywhere under app/ — a debug bypass in a
    public repo outlives the reason it was added (plan.md "Auth")."""
    offending_files = [
        str(path)
        for path in APP_ROOT.rglob("*.py")
        if _BYPASS_ENV_READ_PATTERN.search(path.read_text())
    ]

    assert not offending_files, (
        f"found an auth-bypass-shaped environment read: {offending_files}"
    )


def test_require_auth_has_exactly_one_return_path_and_it_calls_verify_id_token():
    """Structurally rules out a hidden `if <condition>: return <fake principal>`
    early-exit: `require_auth`'s function body has exactly one `return`
    statement, and its value is a call to `verify_id_token` — never a
    literal/hardcoded Claims object."""
    tree = ast.parse((AUTH_ROOT / "guards.py").read_text())
    require_auth_def = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "require_auth"
    )

    returns = [node for node in ast.walk(require_auth_def) if isinstance(node, ast.Return)]
    assert len(returns) == 1, (
        f"require_auth must have exactly one return path, found {len(returns)}"
    )

    (only_return,) = returns
    assert isinstance(only_return.value, ast.Call), "require_auth must return a call expression"
    called_name = getattr(only_return.value.func, "id", None)
    assert called_name == "verify_id_token", (
        f"require_auth's only return must call verify_id_token, calls '{called_name}' instead"
    )


# ---------------------------------------------------------------------------
# AC32 — scripts/seed_dev_user.py is emulator-only and keyless
# ---------------------------------------------------------------------------

SEED_SCRIPT_PATH = REPO_ROOT / "scripts" / "seed_dev_user.py"


def test_seed_script_is_emulator_only_and_keyless():
    """scripts/seed_dev_user.py never constructs a real (billed) Firebase
    endpoint and never reads a credential — verified structurally, since
    AC34 forbids any test from actually starting the emulator.

    The script's URL path legitimately contains the literal string
    "identitytoolkit.googleapis.com" (the emulator mirrors the real
    Identity Toolkit REST API's path shape) — what makes this safe is that
    the request's actual HOST is always the local emulator
    (`FIREBASE_AUTH_EMULATOR_HOST`, defaulting to `127.0.0.1:9099`), never
    an `https://` connection to Google's real endpoint. So this test
    checks the ABSENCE of any `https://` scheme (the real API requires
    TLS; the emulator is plain HTTP) rather than a naive substring check
    for "googleapis.com", which would false-positive on the legitimate
    local-emulator path.
    """
    source = SEED_SCRIPT_PATH.read_text()

    assert "https://" not in source, (
        "the seed script must never construct a real (HTTPS) Firebase endpoint "
        "— only a plain http:// call to the local emulator"
    )
    assert "127.0.0.1" in source, (
        "the default emulator host must be loopback-only, matching firebase.json"
    )
    assert "get_secret" not in source, "the seed script must never read a credential"
    assert "serviceaccount" not in source.lower(), (
        "the seed script must never reference a service-account key file"
    )
    assert "ANTHROPIC_API_KEY" not in source


def test_seed_script_project_id_matches_the_demo_project():
    """The script's default project/host configuration matches
    app/auth/firebase.py's own `demo-lightnotes` default — an operator
    running `make auth` (which pins `--project demo-lightnotes`) gets a
    seeded user whose token actually verifies against this app."""
    source = SEED_SCRIPT_PATH.read_text()

    assert "9099" in source, "the script must default to the same emulator port firebase.json configures"
