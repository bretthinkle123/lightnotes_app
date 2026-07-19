"""`DELETE /api/account` — the full delete-account cascade (AC24).

**Order, and why (plan.md "Deletion cascade"): DB transaction first → blob
directory → the emulator user.** The failure modes are asymmetric.
Blobs-first would mean a mid-way failure leaves DB rows pointing at
missing files — a broken UI every later read hits. DB-first means a
mid-way failure leaves an orphaned blob directory — invisible to the user
(their data is already unreachable through the app), costing only disk.
Crucially, the blob directory path is derivable from `uid` alone, so an
orphan is always recoverable: a retried delete removes
`var/photos/<uid>/` without needing the (already-gone) rows. Every step
below is independently idempotent for exactly this reason — a retried
request after a partial failure succeeds again rather than erroring.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.auth import Claims, firebase, require_auth
from app.middleware import require_user_quota
from app.schemas import DeleteConfirm, NoQueryParams
from app.services import blobs, photos

router = APIRouter(prefix="/api/account")


@router.delete("", status_code=204)
async def delete_account(
    body: DeleteConfirm,
    _no_params: Annotated[NoQueryParams, Query()],
    claims: Claims = Depends(require_auth),
    _quota: Claims = Depends(require_user_quota),
) -> Response:
    """Delete the caller's account and every trace of it this app stores.

    Args:
        claims: The caller's verified identity — every deletion target
            below is scoped to `claims.uid`.
        _quota: The Tier-2 per-uid throttle gate — this is the heaviest,
            most destructive cascade in the app (acceptance.md's
            Input-surface table).
        body: The typed confirmation (`{"confirm": "DELETE MY ACCOUNT"}`)
            — malformed or missing -> 422 before this function ever runs
            (FastAPI validates a required Pydantic body automatically).
        _no_params: NO query parameters are declared on this endpoint — any
            present is rejected with 422 (`extra='forbid'` bound via
            `Query()`; the validation-contracts table's NO-PARAMS row).

    Deletes, in order: the `users` row (cascading via `PRAGMA
    foreign_keys=ON` to every `photos` row and, from those, every
    `results` row — AC24's DB half), the caller's entire blob directory,
    and the emulator's user record. `claude_call_budget` is deliberately
    untouched — it holds no user reference at all.
    """
    photos.delete_all_data_for_owner(claims.uid)
    blobs.delete_owner_directory(claims.uid)
    firebase.delete_user(claims.uid)
    return Response(status_code=204)
