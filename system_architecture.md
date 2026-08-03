# System architecture

## Overview

LightNotes is a single FastAPI process that serves both the API and the static
frontend. There is still no cloud infrastructure — the backend's own outbound
network integrations are one call per analysis to the Anthropic Claude API and
calls to a **local** Firebase Auth emulator. The one exception to "everything
stays local" is browser-side, not backend: signing in loads Google's `gapi`
helper script from `https://apis.google.com` to drive Firebase's
`signInWithPopup` flow, so sign-in itself needs internet even though accounts,
photos, and history all stay local (see External integrations below). As of
Feature 2 (accounts + private
photo history) the app is no longer stateless: every protected route requires a
verified Firebase identity, and a successful `/analyze` (or re-run) persists a
blob on the local filesystem plus `photos`/`results` rows in a local SQLite
database, both scoped to the caller's own uid. `GET /health` remains
dependency-free (no auth, no DB, no Claude) so the smoke check still boots green
with nothing configured.

## Components

- **Static SPA** (`app/static/`) — served by the same FastAPI app at `/` and
  `/static/*`. Build-free `React.createElement` UI (vendored React/ReactDOM UMD, no
  JSX/build step). Drives the `idle → analyzing → done` analyze machine plus a
  top-level `view` machine (`loading|signin|home|history|detail|account`) added in
  Feature 2. Vendored Firebase Auth JS (compat build) signs the user in against the
  local emulator; `authorizedFetch()` attaches `Authorization: Bearer <idToken>` to
  every backend call.
- **`GET /health`** (`app/routes/health.py`) — liveness probe, no dependency on the
  secrets facade, auth, the DB, or Claude; always `200`.
- **`POST /analyze`** (`app/routes/analyze.py`) — `Depends(require_auth)` +
  `Depends(require_user_quota)`. Validates the request, resolves the Anthropic API
  key up front (fail-closed if unset), enforces the per-user photo cap, decodes the
  image, computes metrics, calls the recipe service, then persists the blob and DB
  rows under the caller's uid.
- **`GET/POST/DELETE /api/photos*`** (`app/routes/photos.py`) — `list_photos`
  (keyset-paginated history), `get_photo_detail`, `get_photo_image`, `rerun_photo`
  (`Depends(require_auth)` + `Depends(require_user_quota)`, synchronous re-analysis
  with a 30s Claude timeout and transactional 2-version eviction), `delete_photo`
  (`Depends(require_user_quota)`). All owner-scoped through `app/services/photos.py`;
  a cross-owner or nonexistent id returns 404, never 403.
- **`DELETE /api/account`** (`app/routes/account.py`) — the delete-account cascade:
  the `users` row (FK-cascades to `photos`/`results`), the caller's blob directory,
  then the emulator user record.
- **Auth facade** (`app/auth/`) — `require_auth` (`app/auth/guards.py`), the FastAPI
  dependency every protected route mounts; `verify_id_token`/`delete_user`
  (`app/auth/firebase.py`), the only `firebase_admin` importer. Runs against the
  local Firebase Auth emulator only (`firebase.json`, `127.0.0.1:9099`) — no billed
  project.
- **DB layer** (`app/db/`) — `get_connection()`/`transaction()`/`bootstrap_schema()`
  (`app/db/__init__.py`), the only place this app opens a SQLite connection or
  applies `app/db/schema.sql` (`users`, `photos`, `results`, `claude_call_budget`,
  `PRAGMA foreign_keys = ON` reissued on every connection). Local file
  `var/lightnotes.db`, gitignored; `:memory:` in tests.
- **Decode** (`app/services/decode.py`) — the only module that hands untrusted
  upload bytes to a native decoder (Pillow for JPEG/PNG, rawpy/LibRaw for RAW).
  Enforces the byte-size and pixel-count caps **before** the expensive decode step,
  sanitizes the filename, and downscales to a bounded resolution. As of feature-4,
  `decode_image` also calls `metrics.compute_full_res_metrics()` on the full-resolution
  array **before** discarding it to the downscale — a separately-bounded pass (see
  Metrics below) whose three numbers travel forward on `DecodedImage.full_res`; the
  full-res pixels themselves never escape the function.
- **Metrics** (`app/services/metrics.py`) — computes the objective metrics (exposure,
  contrast, white balance) from the **downscaled** RGB array, once, locally, via
  `compute_metrics(rgb, full_res=...)`. Sharpness (`lap_var`) and the two clipping
  percentages now come from a separate full-resolution pass computed in `decode.py`
  (feature-4): sharpness from a bounded 3x3 grid of 512px tiles combined by maximum
  (a full-frame downscale destroys the high-frequency signal focus depends on);
  clipping from an exact whole-frame census accumulated in bounded row/column blocks
  (a downscale averages away small blown highlights). Both passes are bounded to a
  constant peak memory footprint independent of source image size — the mitigation
  for a High-severity DoS threat (`.pipeline/plan.md` threat D1). The retired
  `sharpness_index` field is gone; `ImageMetrics` now carries 12 fields. Its output —
  plain numbers — is the only thing that ever leaves the device.
- **Recipe** (`app/services/recipe.py`) — builds the Claude prompt from the metrics
  plus allowlisted shot context (never the image bytes, never the filename), and
  assembles the final `AnalysisResult` by adding server-controlled `file`/`date`
  fields Claude never sees.
- **Anthropic client** (`app/services/anthropic_client.py`) — the sole module that
  imports the `anthropic` SDK. One structured-output call
  (`client.messages.parse()`, model `claude-sonnet-5`) returns all four vibes in one
  response, so they stay coherent re-voicings of the same analysis; reserves against
  `app/services/budget.py`'s daily call cap inside the same call.
- **Budget** (`app/services/budget.py`) — the Claude daily-call cap (bill
  protection), held in `claude_call_budget`; fail-closed on a store error, still
  consumes budget on a failed Claude call.
- **Blobs** (`app/services/blobs.py`) — the only module that builds or writes a
  filesystem path for a stored photo (`blob_path()`, `write_blob()`,
  `delete_blob()`, `delete_owner_directory()`); every path component is
  server-controlled (verified `owner_uid`, a server-generated UUID4 `photo_id`, an
  allowlisted extension).
- **Photos persistence** (`app/services/photos.py`) — the ONLY module that emits
  SQL against `photos`/`results`; every DB-touching function takes `owner_uid` as a
  mandatory first parameter (no unscoped accessor exists). Backs the photo cap,
  `persist_analysis`, the keyset history reads, `add_result_version_evicting_oldest`
  (re-run's 2-version eviction), and the deletion cascade.
- **Rerun orchestration** (`app/services/rerun.py`) — re-reads the stored blob,
  decodes, computes metrics, calls the same `recipe.generate_analysis` orchestration
  `/analyze` uses (so the daily cap covers re-run with no second reservation call
  site), then persists via `photos.add_result_version_evicting_oldest`.
- **Cross-cutting facades** (`app/config/secrets.py`, `app/logging/__init__.py`,
  `app/errors.py`, `app/middleware.py`) — the single reader of
  `ANTHROPIC_API_KEY`, the single structlog configuration point (with central
  redaction), the single error-envelope shape, and the edge middleware stack
  (request id/trace, security headers, CORS, the IP-keyed Tier-1 rate limit on
  `/analyze` + the parameterized rerun path, and `require_user_quota` — the Tier-2
  per-uid throttle, declared `Depends(require_auth)`-after), respectively.

## Request / data flow

The frontend renders both the letter card and the clipboard text from the same
`AnalysisResult` object returned by `/analyze` (`renderLetter`/`recipeText` in
`app/static/app.js` both read `result.vibes[vibe].sections`), so switching vibe tabs
never re-fetches or recomputes anything. As of Feature 2, `/analyze` (and re-run)
sit behind auth + the Tier-2 per-uid throttle, and a successful call persists a blob
plus DB rows scoped to the caller's uid before responding.

```mermaid
flowchart TD
  user[User / Browser]
  subgraph client_boundary[Client trust boundary]
    ui[(Static SPA — served by app)]
  end
  subgraph server_boundary[FastAPI app — server trust boundary]
    health(GET /health)
    auth{{require_auth — app/auth/guards.py}}
    quota{{require_user_quota — Tier-2, app/middleware.py}}
    analyze(POST /analyze)
    decode(Decode + caps — app/services/decode.py)
    fullres(Bounded full-res pass — sharpness tiles + clipping census — before downscale)
    metrics(Metrics — downscaled aggregates — app/services/metrics.py)
    recipe(Recipe service — app/services/recipe.py)
    budget[(Daily call budget — app/services/budget.py)]
    secrets[(Secrets facade — app/config/secrets.py)]
    blobs[(Blob storage — app/services/blobs.py — var/photos/)]
    photosdb[(photos/results — app/services/photos.py — var/lightnotes.db)]
    logs[(structlog stdout, redacted — app/logging)]
  end
  emulator[[Firebase Auth emulator — 127.0.0.1:9099]]
  anthropic[Anthropic API — claude-sonnet-5]

  user -- HTTP GET / --> ui
  ui -- "GET /health (no key/auth needed)" --> health
  ui -- "sign in (idToken)" --> emulator
  ui -- "multipart: file + focal + light + photo_type, Authorization: Bearer idToken" --> analyze
  analyze -- verify token --> auth
  auth -- "aud/iss/exp checked (emulator: signature NOT verified — 9.2.1, waived)" --> emulator
  analyze -- "principal (uid)" --> quota
  analyze -- bytes --> decode
  decode -- "full-res RGB array, transient" --> fullres
  fullres -- "lap_var + 2 clipping %, bounded constant memory" --> decode
  decode -- "RGB array (downscaled, capped) + full_res numbers" --> metrics
  metrics -- "numbers only" --> recipe
  secrets -- "ANTHROPIC_API_KEY" --> recipe
  recipe -- "reserve one call" --> budget
  recipe -- "metrics + allowlisted shot context incl. photo_type (TLS)" --> anthropic
  anthropic -- "structured 4-vibe recipe (one call)" --> recipe
  recipe -- AnalysisResult --> analyze
  analyze -- "write blob (owner_uid, photo_id)" --> blobs
  analyze -- "commit photos + results row (owner_uid)" --> photosdb
  analyze -- "JSON recipe, or a safe error envelope" --> ui
  analyze -. "requestId, uid, metrics summary — never bytes/key/token" .-> logs
```

**Bounded full-res pass (feature-4):** `decode_image` runs `compute_full_res_metrics()`
on the full-resolution pixel array *before* downscaling — sharpness sampled from a
deduplicated 3x3 grid of 512px tiles (max across tiles), clipping an exact whole-frame
census accumulated in row/column blocks of at most 1,000,000px. Both bounds hold on
every axis (a security finding, `.pipeline/security-report.md` F1, caught and fixed a
version where the clipping bound held only on the row axis, allowing an extreme-aspect
image to build a buffer proportional to frame width). Peak additional memory is a
constant, independent of source image size; the full-res pixels are discarded when
`decode_image` returns and never persist. This is the same route used by
`POST /api/photos/{id}/rerun`, which re-decodes the stored blob (see the sequence
diagram below) so it recomputes sharpness/clipping the new way for free.

**Privacy property (stated in the plan, verified by security):** only the twelve
derived metrics and the allowlisted `focal`/`light`/`photo_type` enums cross the
outbound boundary to Claude — the image bytes and the raw filename never do. The
filename is used solely for the header echo in the response, sanitized to an
anchored charset before it ever reaches the client or a log line. `photo_type`
(feature-3, `app/schemas.py::PhotoTypeHint`) is request-scoped only — it is threaded
into `app/services/recipe.py::_build_user_prompt`/`_describe_shot_context` and the
Claude call, but never written to `photosdb`; a re-run (`app/services/rerun.py`) has
no stored `photo_type` to recover and always falls back to `"auto"`.

### Photo history, re-run, and delete (Feature 2)

Every `/api/photos*` and `/api/account` route is owner-scoped: `require_auth`
resolves the caller's uid, then every downstream call into `app/services/photos.py`
takes that uid as its first argument, so a cross-owner or nonexistent id returns 404
(never 403) without a second SQL round trip to check ownership separately.

```mermaid
sequenceDiagram
  participant UI as Static SPA
  participant Photos as app/routes/photos.py
  participant Guard as require_auth / require_user_quota
  participant Svc as app/services/photos.py
  participant Blobs as app/services/blobs.py
  participant DB as SQLite (var/lightnotes.db)
  participant Rerun as app/services/rerun.py
  participant Claude as Anthropic API

  UI->>Photos: GET /api/photos?cursor=... (Bearer idToken)
  Photos->>Guard: require_auth
  Guard-->>Photos: Claims(uid)
  Photos->>Svc: list_photos_for_owner(uid, cursor)
  Svc->>DB: SELECT ... WHERE owner_uid = ? (keyset)
  DB-->>Svc: page + next cursor
  Svc-->>Photos: PhotoListResponse
  Photos-->>UI: 200 JSON

  UI->>Photos: POST /api/photos/{id}/rerun (Bearer idToken)
  Photos->>Guard: require_auth then require_user_quota
  Guard-->>Photos: Claims(uid)
  Photos->>Svc: get_photo_for_owner(uid, id)  (404 if not owner/missing)
  Svc-->>Photos: photo row
  Photos->>Rerun: rerun_analysis(photo, timeout=30s)
  Rerun->>Blobs: read stored blob
  Rerun->>Claude: generate_analysis (reserves against budget.py)
  Claude-->>Rerun: AnalysisResult
  Rerun->>Svc: add_result_version_evicting_oldest(uid, id, result)
  Svc->>DB: INSERT result + evict 3rd version (one transaction)
  Photos-->>UI: 200 AnalysisResult

  UI->>Photos: DELETE /api/photos/{id} (Bearer idToken)
  Photos->>Guard: require_auth then require_user_quota
  Photos->>Svc: delete_photo_for_owner(uid, id)
  Svc->>DB: DELETE photos row (results cascade via FK)
  Photos->>Blobs: delete_blob(path captured before the DB delete)
  Photos-->>UI: 204
```

## External integrations

- **Anthropic Claude** (`claude-sonnet-5`, via `app/services/anthropic_client.py`) —
  one structured-output call per `/analyze` or rerun request, bounded by an explicit
  timeout (~60s for `/analyze`, 30s for rerun).
- **Firebase Auth emulator** (`127.0.0.1:9099`, `firebase.json`, project
  `demo-lightnotes`) — the backend-side auth integration; loopback-only, no billed
  Firebase project, no backend-initiated Google network call. `app/auth/firebase.py`
  is the sole `firebase_admin` importer; the frontend's vendored Firebase compat JS
  is pointed at the same emulator via `auth.useEmulator(...)`.
- **Google `gapi` helper script** (`https://apis.google.com`, browser-side only) —
  Firebase's `signInWithPopup` loads this script to drive the sign-in popup/iframe
  handshake; `app/middleware.py`'s CSP allowlists it explicitly
  (`script-src`/`frame-src`, plus the emulator origins for the popup's own iframe).
  This is the one point where the app is not "entirely offline": sign-in needs
  internet even though accounts, photos, and history all stay local once signed in
  (see the root `README.md`'s "Run locally" and "Auth" notes). Assessed and
  formalized in `.pipeline/security-report.md` (branch `fix/feature-2-live-findings`)
  as within the already-modeled Firebase Auth trust boundary — not a new attack
  surface.

These are the three outbound network integrations the app (backend + browser
sign-in) makes.

## Not in scope for this feature

No cloud infrastructure (no `infra/`, no container image, no IaC), no managed
database or object store, no field-level encryption or at-rest KMS scheme for the
local SQLite file or the local blob directory (`var/`, gitignored, single-user
local tool). See `.pipeline/plan.md`'s Threat Model for the full STRIDE analysis
(including the human-waived ASVS 9.2.1 — emulator tokens are not signature-verified,
mitigated by loopback binding, see `.pipeline/security-report.md`) and
`docs/decisions/` for the retained design record.
