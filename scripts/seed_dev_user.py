#!/usr/bin/env python3
"""Create one low-privilege test principal in the local Firebase Auth
emulator and print its uid + a ready-to-use `Authorization: Bearer <jwt>`
header — so a human (or a DAST scanner, AC32) can exercise a protected
route with `curl` without hand-crafting a JWT.

**Emulator-only, keyless, by construction** (AC32 — "no real-project code
path"): every request this script makes goes to the LOCAL emulator host
(`FIREBASE_AUTH_EMULATOR_HOST`, defaulting to the same `127.0.0.1:9099`
`firebase.json`/`app/auth/firebase.py` already use), over plain HTTP. The
`key=` query parameter below is the SAME kind of placeholder plan.md's
Auth section documents for the frontend's `apiKey: "demo-api-key"` — a
public project identifier the emulator never validates, not a credential
— so there is no code path here that could ever reach a real, billed
Firebase project. This script imports no Admin SDK and never touches the
app's runtime secrets facade.

Usage:
    make auth                        # in one terminal
    python scripts/seed_dev_user.py  # in another

Then use the printed header directly:
    curl -H "Authorization: Bearer <token>" http://localhost:8000/api/photos
"""

import json
import os
import sys
import urllib.error
import urllib.request

_DEFAULT_EMULATOR_HOST = "127.0.0.1:9099"

# A public, non-secret placeholder — the emulator's Identity Toolkit REST
# API requires a `key=` query parameter to be PRESENT (matching the real
# API's URL shape) but never validates its value. Never a credential.
_PLACEHOLDER_API_KEY = "demo-api-key"


def _emulator_host() -> str:
    """Resolve the local emulator host:port — the SAME environment
    variable `firebase-admin` itself reads (see
    app/auth/firebase.py::_get_app's docstring). Never anything but a
    loopback address by default."""
    return os.environ.get("FIREBASE_AUTH_EMULATOR_HOST", _DEFAULT_EMULATOR_HOST)


def create_anonymous_test_user() -> dict[str, str]:
    """Sign up one new anonymous user against the local emulator and
    return `{"uid": ..., "id_token": ...}`.

    No email or password is ever sent — an anonymous sign-up is the
    smallest-privilege principal the emulator can mint, existing only in
    its in-memory state for the lifetime of this emulator process. The
    returned ID token is genuinely verifiable by this app's own
    `app/auth/firebase.py::verify_id_token` (its `aud`/`iss` claims match
    the `demo-lightnotes` project `make auth` starts the emulator with).
    """
    url = (
        f"http://{_emulator_host()}/identitytoolkit.googleapis.com/v1/"
        f"accounts:signUp?key={_PLACEHOLDER_API_KEY}"
    )
    request = urllib.request.Request(
        url,
        data=json.dumps({"returnSecureToken": True}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected -- false positive: dev-only seed script (not app runtime); the URL host is the loopback Firebase Auth emulator from FIREBASE_AUTH_EMULATOR_HOST (default 127.0.0.1:9099), not attacker-controlled.
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
        body = json.loads(response.read())
    return {"uid": body["localId"], "id_token": body["idToken"]}


def main() -> None:
    """Print the seeded principal's uid and a ready-to-paste bearer header."""
    try:
        user = create_anonymous_test_user()
    except (urllib.error.URLError, TimeoutError, KeyError) as error:
        print(
            f"Could not reach the Firebase Auth emulator at {_emulator_host()} "
            f"— is it running? Start it with 'make auth' first.\n"
            f"({type(error).__name__}: {error})",
            file=sys.stderr,
        )
        raise SystemExit(1) from error

    print(f"uid: {user['uid']}")
    print(f"Authorization: Bearer {user['id_token']}")


if __name__ == "__main__":
    main()
