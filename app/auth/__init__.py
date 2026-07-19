"""The auth facade's public surface — routes and other modules import
`Claims`/`require_auth` from here, never from `app.auth.firebase` or
`app.auth.guards` directly, so the internal split between "verify a token"
(`firebase.py`) and "extract + guard a request" (`guards.py`) stays free to
change without touching a call site.
"""

from app.auth.firebase import Claims
from app.auth.guards import require_auth

__all__ = ["Claims", "require_auth"]
