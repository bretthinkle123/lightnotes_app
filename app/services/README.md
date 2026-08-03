# app/services/

The business logic behind `POST /analyze`: decode an upload into pixels, compute
objective metrics from those pixels, turn the metrics into a Claude-written
four-vibe recipe, and (Feature 2) persist the blob + the recipe under the
caller's own uid.

## Modules

| File / module | Responsibility |
|---|---|
| `decode.py` | The only module that hands untrusted upload bytes to a native image decoder (Pillow for JPEG/PNG, rawpy/LibRaw for RAW). Enforces a read-time byte-size cap (`MAX_UPLOAD_BYTES`, 50 MB) and a pixel-count cap (`MAX_IMAGE_PIXELS`) **before** the expensive decode step, sanitizes the upload filename (`sanitize_filename`) to an anchored allowlist. `decode_image` now runs `metrics.compute_full_res_metrics` on the FULL-RESOLUTION decoded array (plan.md Part 3 — sharpness and small blown speculars are exactly what a downscale destroys) before downscaling the array to `TARGET_LONG_EDGE_PX` (1024 px) for the aggregate metric pass; the full-res pixels are discarded once `DecodedImage` is returned — only the derived `FullResMetrics` numbers survive. |
| `metrics.py` | `compute_metrics(rgb, full_res=None)` — the aggregate metric computations (exposure, contrast, white balance) over a decoded/downscaled RGB array, computed once from a shared luma array, plus the 12th-and-final field set assembled from `full_res` (a `FullResMetrics`: `lap_var`, `clipped_highlights_pct`, `clipped_shadows_pct`). `full_res` is normally supplied by `decode_image` (already measured pre-downscale); when omitted it is derived from the same `rgb` via `compute_full_res_metrics` — one formula, no second definition — which is what every pre-Part-3 test fixture (small, un-downscaled images) still relies on. `compute_full_res_metrics` is the bounded full-resolution sharpness/clipping engine itself: a ≤3×3 grid of 512px tiles combined by max (`lap_var`), and an exact whole-frame clipping census accumulated over bounded row bands — both under a constant memory bound, never a full-frame buffer (the DoS mitigation for threat D1). `ImageMetrics` is exactly 12 fields sent to Claude; `sharpness_index` was retired outright (plan.md Decision B — the tile-fixed sharpness pass made its normalization divisor functionally constant, so it had become a rescale of `lap_var` presented as a second measurement). Its output (`ImageMetrics`, plain finite numbers) is the only thing that ever leaves the device toward Claude. Carries the Q1/Part-3 deviation note: the reference implementation's exact formulas/constants were not retrievable, and the full-resolution pass is its own disclosed sampling scheme (sampled sharpness, exact clipping, `%.1f` prompt precision floor) — documented in the module docstring. |
| `recipe.py` | Builds the Claude prompt from `ImageMetrics` plus the allowlisted `focal`/`light`/`photo_type` shot context (never the image bytes or the raw filename), calls `anthropic_client.generate_recipe()` exactly once, and assembles the final `AnalysisResult` by adding the server-controlled `file`/`date` fields. The fixed `SYSTEM_PROMPT` also carries `EDITING_STYLE_CONTEXT` (feature-3) — an app-owned description of what each of the four vibes optimizes toward, so the model's four re-voicings land on the styles the UI names, not just their bare labels. |
| `anthropic_client.py` | The sole facade for the Anthropic SDK — the only module that imports `anthropic` or constructs an `anthropic.Anthropic` client. `generate_recipe()` makes one structured-output call (`client.messages.parse()`, model `claude-sonnet-5`, thinking explicitly disabled via `THINKING_CONFIG`, ~60 s timeout) constrained to the `RecipeResponse` schema, with the daily-cap reservation (`budget.py`) inside it. |
| `budget.py` | The Claude daily call cap (the operator's bill-protection control) — fail-closed config parse + the atomic per-UTC-day reservation, held in `claude_call_budget`. See its own module docstring for the deviation from plan.md's literal upsert SQL. |
| `blobs.py` | Local blob storage — the only module that builds or writes a filesystem path for a stored photo. `blob_path()` builds every path component from server-controlled values only (verified `owner_uid`, a server-generated UUID4 `photo_id`, an allowlisted extension); `write_blob()`/`delete_blob()` are the atomic-write/idempotent-delete primitives the persist and rollback paths use (AC27). |
| `photos.py` | The ONLY module that emits SQL against the `photos`/`results` tables. Every DB-touching function takes `owner_uid` as a mandatory first parameter — no unscoped accessor exists (AC15). `count_photos_for_owner`/`ensure_owner_has_capacity` back the per-user photo cap (AC22); `persist_analysis` commits the `users` upsert + `photos` row + `results` row in one transaction (AC16); the keyset cursor codec + history reads (T5); `add_result_version_evicting_oldest` commits a re-run's new result version + the 2-version eviction in one transaction (AC18); `delete_photo_for_owner` (AC23) and `delete_all_data_for_owner` (AC24's DB half, relying on the live `PRAGMA foreign_keys=ON` cascade) round out the deletion cascade. |
| `rerun.py` | Re-run orchestration for `POST /api/photos/{id}/rerun`: reads the stored blob, decodes it, computes metrics, calls `recipe.generate_analysis(timeout=30)` (below the 60s default — AC20), then persists via `photos.add_result_version_evicting_oldest`. Never imports `anthropic` or calls the SDK directly — reuses the SAME `generate_analysis` orchestration `/analyze` uses, so the daily call-budget cap (T2's chokepoint) covers re-run with no second reservation call site (AC9). |

## Relationships

Call order from `app/routes/analyze.py` is fixed: `decode.decode_image` →
`metrics.compute_metrics` → `recipe.generate_analysis` (which calls
`anthropic_client.generate_recipe` internally, itself reserving against
`budget.py`'s daily cap) → (Feature 2) `blobs.write_blob` → `photos.persist_analysis`.
Metrics are computed exactly once per request — all four vibes come from the one
Claude call inside `generate_analysis`, not four separate calls. `decode.py` and
`metrics.py` never import `anthropic_client.py`; only `recipe.py` sits at that
boundary, which is what makes "only derived metrics leave the device" a property of
a single, auditable module rather than something every caller has to remember.

**The full-res pass sits inside `decode_image`, before `compute_metrics` is ever
called (plan.md Part 3).** `decode_image` calls `metrics.compute_full_res_metrics`
on the full-resolution array it just decoded, THEN downscales, returning both on
`DecodedImage` (`.rgb` downscaled, `.full_res` a `FullResMetrics`). Both `app/`
call sites (`app/routes/analyze.py`, `app/services/rerun.py`) then call
`compute_metrics(decoded.rgb, full_res=decoded.full_res)` — carrying the
already-measured full-res numbers through rather than recomputing them a second
time from the (by-then-downscaled) array. `tests/integration/test_analyze.py`'s
AST tree-scan (AC24) asserts this is true of every `compute_metrics(...)` call
under `app/`, with no exception; `metrics.py`'s own `full_res=None` fallback
exists only for the ~16 test call sites that pass a small fixture directly and
legitimately mean "compute everything from this one array" — never reachable
from `app/` code. `decode.py` imports from `metrics.py` (`FullResMetrics`,
`compute_full_res_metrics`), not the reverse — no import cycle.

**`photo_type` is request-scoped, never persisted (feature-3).** `generate_analysis`
takes it as a keyword-defaulted parameter (`"auto"`), positioned so
`rerun.py`'s existing positional call is unaffected — a re-run has no stored
`photo_type` to recover, so it correctly falls back to `"auto"`. `_describe_shot_context`
folds it into the SAME user-prompt phrase `focal`/`light` already use; it is never
written to the `results` row (`photos.persist_analysis` still only takes `focal`/`light`).

**Persist order + fail-closed (AC16):** the blob is written first (atomic
temp-write + `os.replace`), then `photos.persist_analysis` commits the DB rows in
one transaction. A failed Claude call never reaches either step — nothing is
stored. A row-commit failure AFTER a successful blob write triggers
`blobs.delete_blob` on the just-written file before the error propagates, so a
storage fault never leaves an orphan blob with no owning row.

**Row-level security — not available, compensated structurally (same posture as
`app/db/README.md`):** SQLite has no roles/policies/session variables, so
`photos.py`'s "every accessor takes `owner_uid` first, no unscoped accessor exists"
discipline (enforced by `tests/test_pagination.py`'s AST tree-scan, not just
convention) is the actual isolation mechanism.

**Re-run's 2-version bound + preserve-on-failure (AC18/AC19):** `rerun.py` calls
`photos.add_result_version_evicting_oldest` ONLY after `generate_analysis` returns
successfully — a failed or timed-out Claude call never reaches that function at
all, so the prior result version(s) are preserved by call order, not by a rollback
path. The insert and the eviction happen in that ONE transaction, so a photo never
has more than 2 result rows visible at any point, including under a concurrent read.

**Deletion cascade — DB, blobs, and the emulator user, in that order (AC23/AC24;
`app/routes/photos.py` and `app/routes/account.py`).** Delete-photo captures the
blob path from the row BEFORE deleting the row (the path needs the row's
`extension`, unrecoverable once the row is gone) and unlinks the blob only after
the DB delete commits. Delete-account's DB step
(`photos.delete_all_data_for_owner`) deletes only the `users` row — `photos` and
`results` cascade away through the SAME live FK the rest of this module already
depends on — then `blobs.delete_owner_directory` removes the whole blob directory,
then `app/auth/firebase.py::delete_user` removes the emulator's user record. Every
step is independently idempotent (an empty DB delete, a missing directory, a
`UserNotFoundError`), so a retried delete-account after a partial failure succeeds
again rather than erroring — the whole point of the DB-first ordering: the blob
directory path is derivable from `uid` alone, so an orphan left by a mid-cascade
failure is always recoverable by retrying, never by needing the (already-gone) rows.

**The logging event set (AC35; plan.md "Logging").** `photos.py` emits
`auth.signin` (info, first-seen only — `_upsert_owner_row` splits its upsert
into an `INSERT ... ON CONFLICT DO NOTHING` + unconditional `UPDATE`
specifically so `cursor.rowcount` can tell a genuine first sign-in from a
returning user's Nth photo), `photo.create`/`photo.list`/`photo.delete`
(info), `photo.read` (info) / `photo.access_denied` (warning — "an attack
signal") from the shared `get_photo_for_owner` ownership check (a
DELIBERATE simplification, documented in that function's own docstring:
`photo.read` also fires as a side effect of rerun/delete's own ownership
pre-check, not exclusively `GET /api/photos/{id}`), and `account.delete`
(info, with photo/result counts queried BEFORE the delete — a cascaded
row's removal never shows up in the primary statement's own
`cursor.rowcount`). `rerun.py` emits `analysis.rerun` at `info` on success
and `error` on failure, both with `duration_ms` timed around the whole
app-owned-plus-Claude pipeline. Every event carries only the opaque
`user_id` (the Firebase uid) and `photo_id` (a server-generated UUID) —
never a filename, a filesystem path, or a raw token.
