# app/auth/

The Firebase Auth facade — every protected route gets its principal through
`require_auth`, and nothing outside this package ever imports `firebase_admin`
or sees a Firebase-shaped type. Runs entirely against the local emulator; see
plan.md's "Auth" section for the full design rationale.

## Modules

| File / module | Responsibility |
|---|---|
| `firebase.py` | The **only** `firebase_admin` importer. Lazily initializes a named Admin app on first use (never at import — AC1), exposes `verify_id_token(raw) -> Claims`, and is the one consumer of `FIREBASE_PROJECT_ID` — the value a verified token's `aud`/`iss` claims are checked against. `delete_user(uid)` (T7) is the emulator half of the delete-account cascade — unlike `verify_id_token`, a genuine network call to the emulator, so idempotent on `UserNotFoundError` (a retried delete-account) and mocked at its call site by every integration test (AC34: no test starts the emulator). |
| `guards.py` | `require_auth` — the FastAPI dependency every protected route mounts. Extracts `Authorization: Bearer <jwt>`, calls the facade, and raises `app.errors.Unauthorized` (mapped centrally to 401, AC29) on any rejection (missing/malformed/expired/wrong-audience/wrong-issuer). Logs `auth.verify` at `warning` with the distinguishing `reason` (AC35) — never echoed to the client, recorded server-side only. No auth-bypass mode exists. |
| `__init__.py` | Re-exports `Claims` + `require_auth` — the only import surface routes use. |

## Relationships

`app/middleware.py`'s `require_user_quota` (the Tier-2 per-user throttle) is
declared `Depends(require_auth)` first, so the principal it keys on always
exists by the time it runs (`auth-patterns`' stated reason for making Tier-2 a
dependency rather than middleware: keying on identity pre-auth silently
degrades to IP). Every route depends on `require_auth` for its principal (and,
for paid/destructive endpoints, `require_user_quota` after it). `firebase_admin`
itself is still never imported outside this package — the one exception on the
CALL side is `app/routes/account.py`, which calls this module's own
`firebase.delete_user()` facade function directly (never `firebase_admin`
itself) as the last step of the delete-account cascade (AC24).

## Why the emulator, and what it does and doesn't buy

Firebase Auth runs entirely against the local emulator (`firebase.json`,
`127.0.0.1:9099`) — zero cost, offline, no billed project, using Google's own
tool speaking the real protocol. **In emulator mode `firebase-admin` skips
signature verification by design.** What's left standing between a foreign
token and an authenticated session is the `aud`/`iss` claim check: a token is
accepted only if it says it was minted *for this project*
(`aud = demo-lightnotes`) *by this issuer*
(`iss = https://securetoken.google.com/demo-lightnotes`). That defends
against a *foreign* token (wrong project, wrong issuer) but not a *locally
minted* one — anyone who can reach `127.0.0.1:9099` can mint a token with the
correct `aud`/`iss` for any uid. The mitigation for that attacker is the
loopback binding, not the token check; see plan.md's STRIDE Spoofing row.

## A library gap this facade closes

`firebase-admin==7.4.0`'s emulator-mode verification path does **not** check
`exp` at all (confirmed by reading `firebase_admin._token_gen._JWTVerifier
.verify` and by handing it a hand-crafted expired-but-otherwise-valid token,
which the raw SDK call alone accepted). `verify_id_token()` in `firebase.py`
checks `exp` itself after the SDK call returns, so an expired token is
actually rejected (AC12) rather than resting on an assumption about the
library that does not hold for this version.

## No bypass mode

There is no `AUTH_MODE=off`, no `SKIP_AUTH`, no debug branch that skips
`require_auth`. `/health` never depends on this package, so the smoke check
stays green with the emulator down; every other protected route fails closed
(401) instead of fail-open. `tests/test_auth_guards.py` scans `guards.py`'s
own source to assert this absence structurally, not just by convention.

## The `auth.verify` reason enum — another library gap this facade closes

`firebase-admin` has no distinct exception SUBCLASS for a wrong-`aud` vs
wrong-`iss` vs any other generically-invalid token — verified by
enumerating every exception type `firebase_admin.auth` exposes. The only
signal available is the exception's own message text, which
`_JWTVerifier.verify` constructs with a literal `"aud"`/`"iss"` substring
for exactly those two cases. `verify_id_token()`'s
`_classify_sdk_rejection_reason()` classifies on that basis (confirmed
empirically against the installed `firebase-admin==7.4.0`), attaching a
`reason` (`expired`/`wrong_audience`/`wrong_issuer`/`invalid`; `"missing"`
is assigned by `guards.py` itself, before a token even reaches this
module) to `InvalidTokenError` — logged by `guards.py`'s `auth.verify`
event, never echoed to the client.
