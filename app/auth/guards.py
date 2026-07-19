"""`require_auth` — the one FastAPI dependency every protected route mounts
to get an authenticated principal. No route calls `app/auth/firebase.py`
directly (the `auth-patterns` facade rule); a route that needs auth depends
on `require_auth`, never on the token-verification internals.

Per `auth-patterns`' guard ordering (`require_auth` -> `require_mfa` ->
`require_role`), only `require_auth` is built here: MFA is out of scope for
this feature and there is no role above "owner", so `require_mfa`/
`require_role` are deliberately not built rather than stubbed.

**No auth-bypass mode exists, by design** — no `AUTH_MODE=off`, no
`SKIP_AUTH`, no `if DEBUG: return fake_user()`. `/health` never depends on
this module (AC1), so the absence of a bypass never conflicts with the
smoke check staying green with no emulator running; every other protected
route fails closed (401) instead. `tests/test_auth_guards.py` asserts this
absence by scanning this module's own source for such a flag.
"""

from fastapi import Request

from app.auth.firebase import Claims, InvalidTokenError, verify_id_token
from app.errors import Unauthorized
from app.logging import get_logger

log = get_logger()

_BEARER_PREFIX = "Bearer "

# A single, safe, non-distinguishing message for every rejection reason
# (missing / malformed / expired / wrong-audience / wrong-issuer) — telling
# a caller WHY a token was rejected is an oracle an attacker can use to
# calibrate a forgery attempt, not a courtesy. The distinguishing `reason`
# is recorded server-side only, via the `auth.verify` log line below
# (plan.md "Logging" — AC35).
_UNAUTHORIZED_MESSAGE = "Missing or invalid authentication token."


def _extract_bearer_token(request: Request) -> str | None:
    """Pull the raw token out of `Authorization: Bearer <jwt>`, or None if
    the header is absent, empty, or not Bearer-shaped."""
    header_value = request.headers.get("authorization")
    if not header_value or not header_value.startswith(_BEARER_PREFIX):
        return None
    token = header_value[len(_BEARER_PREFIX) :].strip()
    return token or None


async def require_auth(request: Request) -> Claims:
    """FastAPI dependency: verify the bearer token and return its `Claims`.

    Raises `app.errors.Unauthorized` — mapped centrally to the one safe 401
    envelope (AC29) — on a missing, malformed, expired, wrong-audience, or
    wrong-issuer token (AC12). This is the ONLY function any route calls to
    get an authenticated principal.
    """
    raw_token = _extract_bearer_token(request)
    if raw_token is None:
        log.warning("bearer token rejected", operation="auth.verify", reason="missing")
        raise Unauthorized(_UNAUTHORIZED_MESSAGE)

    try:
        return verify_id_token(raw_token)
    except InvalidTokenError as exc:
        log.warning("bearer token rejected", operation="auth.verify", reason=exc.reason)
        raise Unauthorized(_UNAUTHORIZED_MESSAGE) from exc
