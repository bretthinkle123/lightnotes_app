# app/routes/

The HTTP routes this app exposes.

## Modules

| File / module | Responsibility |
|---|---|
| `health.py` | `GET /health` — the liveness probe / smoke-check target. Key-independent: no secrets facade call, no Claude call, always `200 {"status":"ok"}`. |
| `analyze.py` | `POST /analyze` — the core endpoint. Requires auth + the Tier-2 throttle, validates the request (unknown query params, allowlisted `focal`/`light`/`photo_type`, feature-3), resolves `ANTHROPIC_API_KEY` up front (fail-closed before any decode/metric work), enforces the per-user photo cap, decodes the upload, computes metrics, delegates to the recipe service, and persists the result. |
| `photos.py` | `GET /api/photos` (keyset-paginated history list), `GET /api/photos/{id}` (metadata + ≤2 result versions), `GET /api/photos/{id}/image` (the stored blob, `Cache-Control: no-store`), `POST /api/photos/{id}/rerun` (synchronous re-analysis, `Depends(require_auth)` + `Depends(require_user_quota)`, 30s Claude timeout, transactional 2-version eviction), `DELETE /api/photos/{id}` (removes the row + its results via FK cascade + its blob, `Depends(require_user_quota)` — a destructive write isn't covered by the read routes' rate-limit waiver). All owner-scoped through `app/services/photos.py`; a cross-owner or nonexistent id returns 404, never 403 (AC14). **(Feature 5)** `/rerun` now binds a `NoQueryParams` dependency (an undeclared query param on this route returns 422 rather than being silently ignored, matching the rest of this module's param-less routes) and its optional body's `photo_type` (same `PhotoTypeHint` `AnalyzeForm` uses) is now forwarded into `rerun_analysis`/`generate_analysis` — a keyword-only-argument fix in `app/services/rerun.py` closes a prior bug where the genre hint always silently defaulted to `"auto"` on re-run. |
| `account.py` | `DELETE /api/account` — the full delete-account cascade: the `users` row (FK-cascades to `photos`/`results`), the caller's blob directory, and the emulator user record, in that order (plan.md "Deletion cascade" — each step is independently idempotent, so a retry after a partial failure succeeds). Typed `confirm: Literal["DELETE MY ACCOUNT"]` body; `Depends(require_auth)` + `Depends(require_user_quota)`. |

## Relationships

Every router is included on the app in `app/main.py`; no route builds its own
error responses or middleware — failures raise a domain error (from
`app/services/decode.py`, `app/errors.py`'s `AnalysisUnavailable`, or a plain
`HTTPException`) that the app-wide handlers registered in `app/errors.py` convert
into the single envelope shape. `analyze.py` is the orchestrator for the
request-scoped call sequence into `app/services/`: `decode.decode_image` →
`metrics.compute_metrics` → `recipe.generate_analysis` → `blobs.write_blob` →
`photos.persist_analysis`, in that fixed order — the API key is resolved before
decode/metrics so a missing key never triggers wasted work, and persistence only
ever runs after a successful Claude call.

**`photos.py`'s own discipline:** every route depends on `require_auth` and passes
`claims.uid` as the first argument to every `app/services/photos.py` call — there is
no code path in this module that reads or serves a photo without that scope. The
image route rebuilds its filesystem path entirely from the DB row (never from the
path parameter) and checks ownership BEFORE ever touching the filesystem, so a
cross-owner request never causes a file-existence probe to run at all. The rerun
route checks ownership the same way, BEFORE any decode/Claude work, then delegates
the actual pipeline to `app/services/rerun.py::rerun_analysis` — it never imports
the Anthropic SDK or reserves budget itself; `app/middleware.py`'s Tier-1 IP throttle
already matches this path's shape (added in T2 specifically for it), so only the
Tier-2 per-uid dependency needs to be declared here. Delete-photo captures the blob
path from the row BEFORE deleting it (the row's `extension` is needed to rebuild the
path, and can't be recovered once the row is gone) and unlinks the blob only after
the DB delete commits.

**`account.py` is a separate resource/router from `photos.py`** (a different prefix,
`/api/account`, not nested under `/api/photos`) even though plan.md groups both
under one "History, detail, image, re-run, delete" narrative — account deletion
touches three subsystems (DB, blobs, the auth facade) that no single photo route
needs, so it earns its own file rather than growing `photos.py` past its own
resource's boundary.
