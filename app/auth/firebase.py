"""The sole `firebase_admin` importer — every other module reaches Firebase
Auth only through `verify_id_token()` below (the `auth-patterns` portability
seam: nothing outside this file ever sees a Firebase-shaped type).

Runs entirely against the local Firebase Auth **emulator** (plan.md "Auth").
`FIREBASE_PROJECT_ID` is consumed **only here** — it is the value the verified
token's `aud`/`iss` claims are checked against, which matters because in
emulator mode `firebase-admin` skips signature verification by design: those
two claims are what actually carries the auth boundary (see this module's
`verify_id_token` docstring).
"""

import os
import threading
import time

import firebase_admin
from firebase_admin import auth as firebase_auth

# Emulator-only project id — the `demo-` prefix is load-bearing (Firebase
# treats `demo-*` ids as emulator-only, so a stray call can never reach a
# real, billed project). Ordinary non-secret config, so it is read directly
# from the environment rather than through app/config/secrets.py (mirrors the
# existing ALLOWED_ORIGINS / LIGHTNOTES_DB_PATH precedent).
_DEFAULT_PROJECT_ID = "demo-lightnotes"
_ENV_VAR = "FIREBASE_PROJECT_ID"

# A named (non-default) Admin app, so this module never collides with a
# `[DEFAULT]` app some other part of a larger process might initialize.
_APP_NAME = "lightnotes"

_lock = threading.Lock()
_app: firebase_admin.App | None = None


class Claims:
    """Normalized identity claims from a verified ID token — the one shape
    every guard and route sees, regardless of which auth provider issued the
    token (the `auth-patterns` portability seam). `mfa_verified`/`roles` are
    carried but unused: MFA and roles are out of scope for this feature
    (no `require_mfa`/`require_role` guard exists yet), kept here rather than
    dropped so a later feature adds a guard, not a claim-shape migration.
    """

    __slots__ = ("uid", "mfa_verified", "roles")

    def __init__(self, uid: str, mfa_verified: bool = False, roles: list[str] | None = None):
        self.uid = uid
        self.mfa_verified = mfa_verified
        self.roles = list(roles) if roles else []

    def __repr__(self) -> str:  # pragma: no cover - debug convenience only
        return f"Claims(uid={self.uid!r}, mfa_verified={self.mfa_verified!r}, roles={self.roles!r})"


class InvalidTokenError(RuntimeError):
    """Raised when a bearer token fails verification for any reason —
    malformed, expired, or scoped to the wrong project/issuer.

    Deliberately a single exception TYPE covering every rejection case:
    `app/auth/guards.py` maps all of them to the same 401, and the
    exception's `message` is never echoed to the client (an attacker
    learning *why* a token was rejected is an oracle, not a courtesy). The
    `reason` attribute (one of `REASON_EXPIRED`, `REASON_WRONG_AUDIENCE`,
    `REASON_WRONG_ISSUER`, `REASON_INVALID` — `"missing"` is assigned by
    `app/auth/guards.py` itself, before a token even reaches this module)
    is for SERVER-SIDE logging only (plan.md "Logging", `auth.verify`'s
    reason enum — AC35).
    """

    def __init__(self, message: str, reason: str = "invalid"):
        self.reason = reason
        super().__init__(message)


REASON_EXPIRED = "expired"
REASON_WRONG_AUDIENCE = "wrong_audience"
REASON_WRONG_ISSUER = "wrong_issuer"
REASON_INVALID = "invalid"


def _classify_sdk_rejection_reason(error: Exception) -> str:
    """Classify WHY `firebase_admin.auth.verify_id_token` rejected a
    token, for server-side logging only (AC35) — never echoed to the
    client either way (`InvalidTokenError`'s own docstring).

    firebase-admin has no distinct exception SUBCLASS for a wrong-`aud` vs
    wrong-`iss` vs any other generically-invalid token — verified this
    session by enumerating every exception type `firebase_admin.auth`
    exposes (`ExpiredIdTokenError`/`RevokedIdTokenError`/etc. exist, but
    none for audience/issuer mismatch specifically). The only signal
    available is the exception's own message text, which
    `_JWTVerifier.verify` constructs with a literal `"aud"`/`"iss"`
    substring for exactly those two cases — confirmed empirically against
    the installed `firebase-admin==7.4.0`. Falls back to REASON_INVALID
    for anything else (garbage, wrong algorithm, unparseable, etc.).
    """
    message = str(error)
    if '"aud"' in message:
        return REASON_WRONG_AUDIENCE
    if '"iss"' in message:
        return REASON_WRONG_ISSUER
    return REASON_INVALID


def _project_id() -> str:
    """Resolve the configured Firebase project id.

    This is the ONLY place `FIREBASE_PROJECT_ID` is read — the value
    `verify_id_token`'s `aud`/`iss` checks are anchored to (plan.md "Auth").
    Defaults to the emulator-only `demo-lightnotes` id so the documented
    zero-config run path (`make auth` + start the app) works with no `.env`
    at all.
    """
    return os.environ.get(_ENV_VAR, _DEFAULT_PROJECT_ID)


def _get_app() -> firebase_admin.App:
    """Return this process's Firebase Admin app, initializing it lazily on
    first use — never at import or app startup (AC1's constraint: `GET
    /health` must boot with no Firebase initialization happening at all).

    No credential is passed explicitly: `firebase_admin.initialize_app`
    defaults to `credentials.ApplicationDefault()`, which is itself lazy
    (resolved only when a credential is actually needed). `verify_id_token`
    in emulator mode never touches it — the project id is supplied directly
    via `options`, and emulator verification is entirely local — so this
    never makes a network call and never requires
    `GOOGLE_APPLICATION_CREDENTIALS` to be set anywhere (AC13: no
    service-account key file exists in this tree).
    """
    global _app
    with _lock:
        if _app is None:
            _app = firebase_admin.initialize_app(
                options={"projectId": _project_id()}, name=_APP_NAME
            )
        return _app


def verify_id_token(raw_token: str) -> Claims:
    """Verify a raw Firebase ID token and return its normalized `Claims`.

    Checks, in order: token well-formedness, `aud` (must equal the
    configured project id), `iss` (must equal the matching
    `securetoken.google.com` issuer for that project), and `exp`. All of
    this happens **locally**, from the token's own claims, with no network
    call — which is what makes AC12's wrong-`aud`/wrong-`iss`/expired cases
    testable with the emulator down (AC34).

    **The load-bearing sentence (plan.md "Auth"):** in emulator mode
    `firebase-admin` skips signature verification by design, so `aud`/`iss`
    are the only thing standing between a foreign token and an authenticated
    session — a token is accepted only if it says it was minted *for this
    project* by *this issuer*.

    **A real gap this facade closes, found empirically rather than assumed
    from the library's docs:** `firebase-admin==7.4.0`'s emulator-mode path
    returns the token's raw payload as `verified_claims` WITHOUT checking
    `exp` at all (confirmed by reading `firebase_admin._token_gen._JWTVerifier
    .verify` — the `emulated` branch skips straight to
    `google.oauth2.id_token.verify_token`, which is what performs `exp`
    validation, and takes `verified_claims = payload` instead; also confirmed
    empirically with a hand-crafted expired-but-otherwise-valid token, which
    the SDK call alone accepted). Plan.md's Auth section states "`exp`/`iat`
    are checked as normal" — true for a real, non-emulated deployment, but
    NOT true for this one. This function therefore checks `exp` itself,
    after the SDK call, so AC12's expired-token case is actually enforced
    rather than resting on an incorrect assumption about the library.

    Raises:
        InvalidTokenError: the token is missing, malformed, expired, or
            scoped to a different project/issuer.
    """
    app = _get_app()
    try:
        # check_revoked=False is the library default; passed explicitly so a
        # future firebase-admin release changing that default can't silently
        # add a network call to this locally-verified, offline-testable path.
        decoded = firebase_auth.verify_id_token(raw_token, app=app, check_revoked=False)
    except Exception as exc:
        raise InvalidTokenError(
            "the bearer token failed verification",
            reason=_classify_sdk_rejection_reason(exc),
        ) from exc

    # In emulator mode the SDK skips exp validation entirely (see this
    # function's docstring), so this facade must validate it — AND must not
    # trust its TYPE. A hand-crafted token can present a missing exp or a
    # NON-NUMERIC one (e.g. the JSON string "9999999999"); feeding a str to
    # the `< time.time()` comparison below raises TypeError, which
    # `require_auth` (catches only InvalidTokenError) would let escape as a
    # 500 — a crash-oracle. A missing OR non-numeric exp is therefore an
    # `invalid` token (uniform 401), and only a genuine number reaches the
    # expiry comparison. bool is excluded explicitly: it is an int subclass,
    # but a boolean exp is malformed, not a Unix timestamp.
    expires_at = decoded.get("exp")
    if not isinstance(expires_at, (int, float)) or isinstance(expires_at, bool):
        raise InvalidTokenError("the bearer token has a missing or non-numeric exp", reason=REASON_INVALID)
    if expires_at < time.time():
        raise InvalidTokenError("the bearer token has expired", reason=REASON_EXPIRED)

    # `uid` is guaranteed present on a successful call: firebase-admin
    # itself sets `verified_claims['uid'] = verified_claims['sub']` after
    # its own mandatory (non-empty, <=128 char) `sub` claim check — so no
    # defensive fallback/None-check is needed here (a check that could never
    # fail is untested liability, not safety).
    return Claims(
        uid=decoded["uid"],
        mfa_verified=bool(decoded.get("mfa_verified", False)),
        roles=list(decoded.get("roles") or []),
    )


def delete_user(uid: str) -> None:
    """Delete the emulator's user record for `uid` — the last step of the
    delete-account cascade (plan.md "Deletion cascade": "without it the
    fake account survives its own deletion").

    Unlike `verify_id_token`, this is a genuine Admin API call — routed to
    the emulator via `FIREBASE_AUTH_EMULATOR_HOST`, not verified locally —
    so it needs the emulator actually running. Integration tests mock this
    function at its call site (`app/routes/account.py`) rather than
    exercising it against a live emulator (AC34: no test starts one).

    Idempotent: if `uid` no longer exists in the emulator (e.g. a retried
    delete-account request after a successful-but-unacknowledged first
    attempt), this is a silent no-op rather than a raised error — matching
    plan.md's "the retry is idempotent" requirement for the whole cascade.
    """
    app = _get_app()
    try:
        firebase_auth.delete_user(uid, app=app)
    except firebase_auth.UserNotFoundError:
        pass


def reset_for_tests() -> None:
    """Discard the cached Admin app so the next call re-initializes it.

    Test-only escape hatch, mirroring `app.db.reset_for_tests()`: without
    it, a test that changes `FIREBASE_PROJECT_ID` after this module has
    already initialized its app would silently keep verifying against the
    stale project id, since `firebase_admin.App` resolves and caches
    `project_id` from its own `options` at construction time.
    """
    global _app
    with _lock:
        if _app is not None:
            firebase_admin.delete_app(_app)
            _app = None
