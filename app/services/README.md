# app/services/

The business logic behind `POST /analyze`: decode an upload into pixels, compute
objective metrics from those pixels, turn the metrics into a Claude-written
four-vibe recipe, and (Feature 2) persist the blob + the recipe under the
caller's own uid.

## Modules

| File / module | Responsibility |
|---|---|
| `decode.py` | The only module that hands untrusted upload bytes to a native image decoder (Pillow for JPEG/PNG, rawpy/LibRaw for RAW). Enforces a read-time byte-size cap (`MAX_UPLOAD_BYTES`, 50 MB) and a pixel-count cap (`MAX_IMAGE_PIXELS`) **before** the expensive decode step, sanitizes the upload filename (`sanitize_filename`) to an anchored allowlist. `decode_image` now runs `metrics.compute_full_res_metrics` on the FULL-RESOLUTION decoded array (plan.md Part 3 — sharpness and small blown speculars are exactly what a downscale destroys) before downscaling the array to `TARGET_LONG_EDGE_PX` (1024 px) for the aggregate metric pass; the full-res pixels are discarded once `DecodedImage` is returned — only the derived `FullResMetrics` numbers survive. (Feature 5) also calls `exif.extract_exif` once on the SAME upload bytes/extension it already has in hand, carrying the result on `DecodedImage.exif` — a third derived record alongside `.rgb`/`.full_res`, following the exact pattern `.full_res` established: one decode, several derived records, no second read of the upload. |
| `exif.py` | (Feature 5, new) The app's only newly-introduced untrusted-input surface: `extract_exif(image_bytes, extension) -> ExifData` reads exactly seven numeric EXIF fields (ISO, f-number, exposure time, focal length, exposure bias, metering mode, flash-fired) and nothing else. The mitigation for prompt injection and GPS leakage is STRUCTURAL, not a runtime check: `ExifData` is a frozen dataclass of `int/float/bool` fields plus one `str` field (`metering_mode`) assigned only from an app-owned 6-entry label constant, never from a parsed value — there is no field of a type that could carry file-supplied text or a coordinate. The GPS sub-IFD's own pointer tag is never referenced anywhere in the module, not even in a comment (a source-level test asserts this); Pillow parses the GPS IFD only on explicit request, so "never asking" is the entire control. Two extraction rungs, both Pillow, no new dependency: a zero-copy `memoryview` adapter handed to `Image.open()` (JPEG/PNG and most TIFF-based RAW), falling back — for TIFF-magic files only — to `Image.Exif().load()` over a bounded 1 MiB header prefix (RAW containers whose IFD0 lacks the tags Pillow's *image* plugins need to open it as a picture, even though the tag directory itself is perfectly readable). **CR3 is not covered by either rung** — Canon's CR3 container is ISO-BMFF, not TIFF, so a CR3 upload yields an all-`None` `ExifData`: the same "absent EXIF" path a plain JPEG with no metadata takes, a defined and tested outcome, not a failure. `extract_exif` wraps the whole extraction in one broad `try/except Exception`, returning an empty `ExifData()` on any failure (a corrupt IFD, a hostile tag structure) and logging exactly one `warning` event — the exception message itself is never logged (attacker-controlled bytes, ASVS 16.4.1). Never persisted anywhere — not in `results`, not in `photos`, not in logs; it exists for the duration of one request. |
| `metrics.py` | `compute_metrics(rgb, full_res=None)` — the aggregate metric computations (exposure, contrast, white balance) over a decoded/downscaled RGB array, computed once from a shared luma array, plus the full-resolution field set assembled from `full_res` (a `FullResMetrics`: `lap_var`, `clipped_highlights_pct`, `clipped_shadows_pct`). `full_res` is normally supplied by `decode_image` (already measured pre-downscale); when omitted it is derived from the same `rgb` via `compute_full_res_metrics` — one formula, no second definition — which is what every pre-Part-3 test fixture (small, un-downscaled images) still relies on. `compute_full_res_metrics` is the bounded full-resolution sharpness/clipping engine itself: a ≤3×3 grid of 512px tiles combined by max (`lap_var`), and an exact whole-frame clipping census accumulated over bounded row bands — both under a constant memory bound, never a full-frame buffer (the DoS mitigation for threat D1). `ImageMetrics` carries 18 fields (feature-4: 12 sent to Claude, `sharpness_index` retired outright — plan.md Decision B; **feature-5 adds 6 more**: a three-rung white-balance sample ladder restricted to non-clipped, low-saturation ("neutral-ish") pixels plus its own confidence signal — `neutral_pixel_pct`/`scene_saturation`/`wb_confidence`, `WB_CONFIDENCE_HEDGE_THRESHOLD` single-sourced here for `recipe.py` to interpolate — and three luma-distribution percentiles, `luma_p5`/`luma_p50`/`luma_p95`, from a SINGLE shared `np.percentile([1,5,50,95,99])` call also feeding `dynamic_range`'s p1/p99 bound). `ev_offset` keeps its exact pre-feature-5 formula and `±EV_OFFSET_BOUND` clamp — the percentiles are added alongside it, not as a replacement; the reframing (weigh `ev_offset` against the percentiles) lives entirely in `recipe.py`'s `SYSTEM_PROMPT`, never in this module. Its output (`ImageMetrics`, plain finite numbers) is the only thing that ever leaves the device toward Claude. Carries the Q1/Part-3/feature-5 deviation note: the reference implementation's exact formulas/constants were not retrievable, the full-resolution pass is its own disclosed sampling scheme, and the white-balance saturation threshold (`NEUTRAL_SATURATION_MAX = 0.25`) is a tuned constant, not a derived one — documented in the module docstring. |
| `recipe.py` | Builds the Claude prompt from `ImageMetrics` plus the allowlisted `focal`/`light`/`photo_type` shot context (never the image bytes or the raw filename), calls `anthropic_client.generate_recipe()` exactly once, and assembles the final `AnalysisResult` by adding the server-controlled `file`/`date` fields. The fixed `SYSTEM_PROMPT` also carries `EDITING_STYLE_CONTEXT` (feature-3) — an app-owned description of what each of the four vibes optimizes toward — and, since feature-5, `CAMERA_METADATA_GUIDANCE`: three interpretive rules over the new EXIF/confidence inputs (white-balance hedging below `metrics.WB_CONFIDENCE_HEDGE_THRESHOLD`, treating `lap_var` as an ISO-inflated upper bound rather than a measurement, and citing — never inventing — a camera setting under "Camera-reported"). `generate_analysis`/`_build_user_prompt` gain an `exif: ExifData | None = None` parameter (feature-5): `_resolve_focal(user_focal, exif)` implements the plan's precedence rule (an explicit dropdown pick always wins; otherwise the file's own reading, when present; otherwise today's genuine no-hint text — unchanged byte-for-byte), and `_render_camera_reported_line` renders each present EXIF field through an app-owned format string, omitted entirely (never a row of "unknown") when nothing is present. Every value in the prompt is still either a plain number in an app-owned format specifier or an index into an app-owned word list — no character in the prompt ever originates from the file, verified end-to-end against a real hostile-EXIF fixture in `tests/test_recipe.py`. |
| `anthropic_client.py` | The sole facade for the Anthropic SDK — the only module that imports `anthropic` or constructs an `anthropic.Anthropic` client. `generate_recipe()` makes one structured-output call (`client.messages.parse()`, model `claude-sonnet-5`, thinking explicitly disabled via `THINKING_CONFIG`, ~60 s timeout) constrained to the `RecipeResponse` schema, with the daily-cap reservation (`budget.py`) inside it. |
| `budget.py` | The Claude daily call cap (the operator's bill-protection control) — fail-closed config parse + the atomic per-UTC-day reservation, held in `claude_call_budget`. See its own module docstring for the deviation from plan.md's literal upsert SQL. |
| `blobs.py` | Local blob storage — the only module that builds or writes a filesystem path for a stored photo. `blob_path()` builds every path component from server-controlled values only (verified `owner_uid`, a server-generated UUID4 `photo_id`, an allowlisted extension); `write_blob()`/`delete_blob()` are the atomic-write/idempotent-delete primitives the persist and rollback paths use (AC27). Photo bytes are stored exactly as uploaded — no strip-on-ingest, no container rewriting (feature-5, requirements.md); a photo's own EXIF, including GPS if present, survives at rest (`docs/finding-ledger.md`'s feature-5 row). |
| `photos.py` | The ONLY module that emits SQL against the `photos`/`results` tables. Every DB-touching function takes `owner_uid` as a mandatory first parameter — no unscoped accessor exists (AC15). `count_photos_for_owner`/`ensure_owner_has_capacity` back the per-user photo cap (AC22); `persist_analysis` commits the `users` upsert + `photos` row + `results` row in one transaction (AC16); the keyset cursor codec + history reads (T5); `add_result_version_evicting_oldest` commits a re-run's new result version + the 2-version eviction in one transaction (AC18); `delete_photo_for_owner` (AC23) and `delete_all_data_for_owner` (AC24's DB half, relying on the live `PRAGMA foreign_keys=ON` cascade) round out the deletion cascade. No EXIF value, from any feature, is ever written here — `persist_analysis`'s signature has no `exif` parameter. |
| `rerun.py` | Re-run orchestration for `POST /api/photos/{id}/rerun`: reads the stored blob, decodes it, computes metrics, calls `recipe.generate_analysis(...)` — since feature-5, EVERY argument past `filename` is keyword-only (`photo_type=photo_type, exif=decoded.exif, timeout=RERUN_TIMEOUT_SECONDS`, 30s, below the 60s default — AC20) — then persists via `photos.add_result_version_evicting_oldest`. The keyword-only change fixes a real, previously-invisible bug: a keyword-defaulted parameter (`photo_type`, added in feature-3) added after this module's existing POSITIONAL call site silently defaulted to `"auto"` on every re-run, undetectable by a type checker or by a test that only checks the parameter is accepted. `decoded.exif` needs no new parameter on this function — it comes for free from this module's own `decode_image` call, already populated since feature-5's decode.py change. Never imports `anthropic` or calls the SDK directly — reuses the SAME `generate_analysis` orchestration `/analyze` uses, so the daily call-budget cap (T2's chokepoint) covers re-run with no second reservation call site (AC9). |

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

**EXIF flow (feature-5): one extraction, two consumers, zero persistence.**
`decode.py::decode_image` calls `exif.extract_exif` exactly once per request
(both `/analyze` and `POST /api/photos/{id}/rerun`, since both call
`decode_image`), carrying the result on `DecodedImage.exif`. From there it
feeds exactly two things in `recipe.py`: `_resolve_focal` (the shot-context
phrase's provenance) and `_render_camera_reported_line` (the prompt's
"Camera-reported" block). It reaches nothing else — not a DB row, not a log
field beyond the one degrade-event line, not the response body. `exif.py`'s
own degrade-never-fail contract means `decode.py` and `recipe.py` never need
a second try/except around it: a hostile or corrupt EXIF block degrades to
an all-`None` `ExifData` inside `extract_exif` itself, so the rest of the
pipeline sees the exact same shape it would see for a stripped JPEG.

**Focal-length provenance (feature-5, plan.md D5, requirements.md — the
feature's most user-visible semantic).** `focal: "auto"` used to mean "no
hint at all"; it now means "read it from the file". The precedence is
strict: an explicit `[Focal ▾]` dropdown pick ALWAYS wins over EXIF, even
when a real EXIF focal length is present — only when the dropdown is left
at `"auto"` does `_resolve_focal` fall through to `exif.focal_length_mm`,
and only when THAT is also absent does it fall through to today's
unchanged no-hint text. The resolved EXIF value is carried as a raw
validated float (range-checked in `exif.py`, `[1.0, 2000.0]`), not snapped
to the dropdown's `{16,24,35,50,85,135,200}` allowlist — snapping would
throw away exactly the accuracy this feature exists to add. **A documented
judgment call on its rendering:** plan.md states the format rule twice,
once as an exact Python expression (`f"{value:.0f} mm"` above 10mm, `.1f`
below) and once, elsewhere, as prose using an illustrative value ("32.7
mm") without re-deriving it through that rule. `_format_focal_length_mm`
implements the exact-expression version uniformly, shared by both the
shot-context phrase and the Camera-reported line — so an EXIF-sourced
32.7mm reading renders as "33 mm" in this codebase, not "32.7 mm". Flagged
here (and in `.pipeline/implementation-progress.md`'s T5 entry) for
anyone who expected the more decimal-precise prose example instead.

**No frontend change, and why that's not a gap (feature-5, D10).** `[Focal
▾]`'s "Auto" label is `"Auto · from photo"` — written before this feature
shipped, when it was aspirational. It is now literally true: with
`focal="auto"`, the server genuinely reads the focal length from the file
when one is present. Detection is surfaced ONLY in the letter — never in
the upload UI, never via a pre-flight endpoint or a second upload
(requirements.md is explicit both are out of scope) — so a user who never
reads the letter's citation line gets no in-UI confirmation that anything
was detected. Accepted, not overlooked.

**`photo_type` on re-run: the contract is fixed, the product path is not
(feature-5, plan.md D9).** `RerunRequest.photo_type` (the same
`PhotoTypeHint` `AnalyzeForm` uses) now reaches `rerun_analysis` and the
prompt correctly — the feature-3 bug (silently dropped to `"auto"`) is
fixed. But `photo_type` is a PRE-UPLOAD hint, not a property of a stored
result, so it is (deliberately, per the stated default in
`.pipeline/plan.md`'s Open questions) never persisted on `results` — unlike
`focal`/`light`, which label a stored result version and which the history
screen's re-run button (`app.js::rerunPhoto`) replays. The consequence: a
UI-initiated re-run from the history screen has no stored `photo_type` to
send and will always carry `"auto"`; only a direct API caller can exercise
the fixed contract with a real genre hint. The API-contract fix and the
product-path gap are two different claims — this file states both rather
than letting the first imply the second.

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
