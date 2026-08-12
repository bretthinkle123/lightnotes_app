# tests/

The test suite for the `app` package, following the plan's `pyramid` strategy: unit
tests for pure logic, integration tests through the real FastAPI app (Claude
mocked), and Hypothesis property tests for the boundary-input functions with a
large/adversarial input domain.

## Modules

| File / module | Responsibility |
|---|---|
| `conftest.py` | Shared fixtures (e.g. `tiny_jpeg_bytes`) used across the top-level unit test files. Since Feature 2, also the autouse DB-isolation fixture — patches `app.db._resolve_db_path` so an unset `LIGHTNOTES_DB_PATH` resolves to `:memory:` during tests, never the repo's real `var/lightnotes.db` (hardened further in `test_db_isolation.py`, see below). Feature 5 adds the EXIF fixture family, all built via Pillow's own Exif-writing API (never hand-serialized bytes pretending to be EXIF): `full_exif_jpeg_bytes` (all seven app-read fields, valid), `hostile_exif_jpeg_bytes` (injection-shaped payloads in the free-form text tags, alongside real numeric fields), `gps_exif_jpeg_bytes` (a populated GPS IFD), `stripped_jpeg_bytes` (no EXIF at all), `raw_shaped_tiff_bytes` (a hand-built, minimal TIFF-container byte string that Pillow's *image* plugins refuse to open but whose tag directory reads fine — exercises `exif.py`'s fallback rung, not a real NEF/ARW/DNG), and `large_exif_jpeg_bytes` (session-scoped, several megabytes, for the memory-bound test). |
| `test_decode.py` | Unit tests for `app/services/decode.py`: format decoding (JPEG/PNG for real, RAW via a monkeypatched `rawpy.imread` — see `conftest.py`'s RAW fixture note), the byte-size/pixel caps, and the filename sanitizer's hand-picked adversarial cases. Also (plan.md Part 3) `DecodedImage.full_res` population off a real decode, and the two whole-change regression tests that fail on pre-Part-3 code: a fine checkerboard proving full-res `lap_var` far exceeds the post-downscale measurement (AC21), and scattered single-pixel speculars proving the full-res clipping census survives where the downscaled measurement rounds to zero, including through the prompt's `%.1f` formatting (AC22). Feature 5: `DecodedImage.exif` populated on both the raster and RAW dispatch paths, absent-EXIF yields an all-`None` record, and a test proving a failure deep inside EXIF extraction (patched at `app.services.exif._read_exif_sub_ifd`, not at this module's own call site) leaves the decoded pixels and full-res figures completely unaffected — the integration proof of `exif.py`'s own degrade-never-fail contract flowing through this module without a second, redundant safety net here. |
| `test_exif.py` | (Feature 5, new) Unit tests for `app/services/exif.py` — the feature's only newly-introduced untrusted-input surface. Table-driven per-field range/type contracts (in-range, out-of-range, wrong type, `NaN`/`±inf`, zero-denominator rational, sequence-valued ISO); both closed-set allowlists enumerated exhaustively rather than trusted from a bare count (`METERING_MODE_LABELS` — 6 values; `FLASH_ALLOWED_VALUES` — 27 values, 2 of which map to `None`); the hostile-strings fixture proving no free-form text ever reaches `ExifData`; the GPS fixture plus a source-level assertion that neither the GPS tag's hex literal, its decimal form, nor `"GPSInfo"` appears anywhere in the module's source — INCLUDING its own comments/docstrings, since the module's structural guarantee only holds if nothing in the file, not just the executable logic, spells out that identifier; the stripped-JPEG/PNG absent-EXIF cases; an injected-raising-parser degrade-path test asserting the exact logged field set (and that the exception message is never among them); and the memory-bound tests — a direct read/seek/tell contract check on the `_MemoryViewFile` adapter, a read-accounting assertion against a multi-megabyte fixture proving no second full-file buffer is ever materialized, and a `perf`-marked RSS-delta companion (mirroring the AC18/AC19 pairing convention below). |
| `test_metrics.py` | Unit tests for `app/services/metrics.py` with discriminating synthetic inputs (uniform gray, sharp-vs-blurred edges, warm/cool/green/magenta color casts) — behavioral assertions (sign/ordering/bounds), matching the Q1 deviation note that the reference implementation's exact constants were not available. Also covers the full-resolution sharpness/clipping pass (`compute_full_res_metrics`, plan.md Part 3): tile-grid geometry and the max-across-tiles combiner, the exact chunked clipping census, the non-`perf` CI-gated bounded-buffer invariant (AC18 — see "Marker convention" below), the Q1/Part-3 deviation-note five-marker check (AC25 from feature-4's numbering), and the `perf`-marked envelope tests (peak RSS, wall-clock at 24MP). Feature 5 adds: the three-rung white-balance sample ladder (a mixed-scene fixture proving rung 1 shrinks the estimate; the plan's own tungsten-gray-chart example proving the no-false-negative property — rung 2 reproduces the EXACT pre-feature value; degenerate pure-white/pure-black/below-floor cases; the strict 3-way `wb_confidence` ordering across saturated-red/tungsten/mixed-daylight scenes); the luma percentiles (monotonicity, a single-shared-`np.percentile`-call structural assertion via call counting, a low-key-vs-underexposed discrimination fixture calibrated to share `mean_luma`, and the `ev_offset` formula/clamp invariance pin — the clamp's negative bound is reachable only by calling `_compute_exposure_levels` directly with a synthetic luma array, since no real 8-bit RGB frame's `mean_luma` can reach it); the clip-threshold exact-count boundary test (grayscale pixels at exactly luma `{4,5,6,249,250,251}`, closing the inherited feature-4 mutation survivor); and `test_local_pass_under_ceiling_at_45mp` (see "Marker convention"). |
| `test_recipe.py` | Unit tests for `app/services/recipe.py`: the Anthropic facade is called exactly once per analysis, the assembled result carries all four vibe keys, and (feature-3) the `photo_type` genre phrase appears in the user prompt for a non-`auto` value and is omitted for `auto`, the four `EDITING_STYLE_CONTEXT` markers are present in the system prompt, and the filename/bytes privacy invariant holds with a `photo_type` hint present. Also (plan.md Decision B, AC23) a positive absence assertion that `sharpness_index` appears in neither prompt, paired with a companion assertion that `lap_var=` — the surviving sharpness family member — is still present. Feature 5 adds: the `_resolve_focal` truth table (an explicit dropdown pick wins even over a conflicting EXIF reading; auto+EXIF uses the file; auto+no-EXIF and auto+EXIF-without-a-focal-tag both degrade identically to today's byte-exact no-hint text); the `Camera-reported` line's per-field renders and its all-absent omission; the three `SYSTEM_PROMPT` rule markers, including the single-sourced hedge threshold (`str(metrics.WB_CONFIDENCE_HEDGE_THRESHOLD) in recipe.SYSTEM_PROMPT`, never a re-declared literal); and — the injection-boundary proof — a test that runs the REAL `extract_exif()` against `conftest.py`'s hostile-strings fixture and asserts the resulting prompt contains none of the payload while the fixture's legitimate ISO field still renders. |
| `test_anthropic_client.py` | Unit tests for `app/services/anthropic_client.py`'s call construction. |
| `test_schemas.py` | Unit tests for the Pydantic models in `app/schemas.py`, including (feature-5) `RerunRequest.photo_type` — the same allowlisted `PhotoTypeHint` `AnalyzeForm` uses (checked by `is`-identity on the two fields' annotations, not just behavioral equivalence), exhaustive over every allowlisted value, and rejecting an out-of-enum or injection-shaped value the same way `AnalyzeForm.photo_type` already does. |
| `test_secrets.py` | Unit tests for `app/config/secrets.py::get_secret()`. |
| `test_logging.py` | Unit tests for `app/logging/__init__.py`'s redaction processor. |
| `test_errors.py` | Unit tests for `app/errors.py`'s envelope builder, including (Feature 2) the `DatabaseUnavailableError` → `storage_unavailable` 503 mapping. |
| `test_main.py` | App-import and `GET /health` sanity checks (backs AC12's `import app.main` contract), plus README-documentation sync checks: the run command, `make auth`/BYO-key/daily-cap/delete-var/unencrypted notes, and (live-findings fix) the `FIREBASE_AUTH_EMULATOR_HOST` line + the sign-in-needs-internet honesty note — asserted in both `.pipeline/smoke.env`-present (sync) and CI/clean-checkout modes. |
| `test_dependency_pins.py` | Pin-guard test added during the pillow CVE remediation — asserts the installed `PIL.__version__` matches the exact pin in `pyproject.toml`. |
| `test_auth_guards.py` | Unit tests for the auth facade (`app/auth/firebase.py`, `app/auth/guards.py`) — the no-bypass-mode tree-scan (AC12), the keyless/demo-project config (AC13), and `verify_id_token` boundary cases the integration suite doesn't reach directly (missing/non-numeric `exp`). |
| `test_blobs.py` | Unit tests for `app/services/blobs.py` — path-traversal-safe path construction (AC27), atomic write/idempotent delete, and owner-directory removal (delete-account's cascade). |
| `test_budget.py` | Unit tests for `app/services/budget.py` — the daily Claude call cap's fail-closed config parse and atomic reservation (AC8/AC10/AC11), plus the AC37 SDK-chokepoint structural guarantee. |
| `test_db.py` | Unit tests for `app/db/__init__.py`'s connection factory itself — the fail-closed `DatabaseUnavailableError` path and `transaction()`'s commit/rollback semantics (branches that need a deliberately broken connection). |
| `test_db_isolation.py` | (Live-findings fix, finding 6) Regression tests proving the test suite can never leak into the developer's real `var/lightnotes.db`: `_resolve_db_path` never yields the repo default during a test (asserts `== ':memory:'`), and an autouse `_forbid_real_var_writes` guard fails any test that creates/modifies the real `var/` tree. |
| `test_key_secrecy.py` | Guards the operator's #1 named risk (the Anthropic key leaking from a public repo) plus the schema-level guarantee that no credential/PII is stored (AC30); also the sole-key-reader tree-scan and the committed-secret-material scan (AC2/AC5). |
| `test_logging_redaction.py` | Tests for the `sk-ant-` value-shape log scrubber (AC4) and the logging-conventions event-set/levels/fields check (AC35), including the `claude.budget.exceeded`/`claude.budget.error` event coverage added during code-review remediation. Fixture key literals are built at runtime (`_fake_key_shape()`), not committed as source literals, so the file itself never trips the secrets tree-scan. |
| `test_middleware.py` | Unit-level regression tests for `app/middleware.py` — the request-context correlation-id logging, the in-process rate limiter's memory bounding, and (live-findings fix) literal, constant-independent exact-set tests for the CSP `img-src`/`script-src`/`frame-src` directives parsed off a real response, so a header drift fails the suite rather than self-ratifying against the constant it's supposed to check. |
| `test_pagination.py` | Structural (tree-scan) tests for `app/services/photos.py` — the ONLY module that may emit SQL against `photos`/`results` (AC15/AC26/AC38), plus the pagination-specific behavioral tests (cursor round-trip, invalid-cursor rejection). |
| `test_photos.py` | Unit tests for `app/services/photos.py`'s config parsing — the fail-closed `LIGHTNOTES_MAX_PHOTOS_PER_USER` parse. |
| `test_version_bound.py` | Unit test for the 2-version eviction arithmetic (`app/services/photos.py::add_result_version_evicting_oldest`, AC18), isolated from the HTTP/Claude-call layers. |
| `integration/` | Tests through the real FastAPI app via `httpx`/`TestClient`, Claude mocked. See `tests/integration/README.md`. |
| `property/` | Hypothesis property-based tests. See `tests/property/README.md`. |

## Relationships

Unit tests exercise one module in isolation; integration tests drive the real
`/analyze`/`/health` routes end-to-end (decode → metrics → recipe, with only the
Anthropic SDK call mocked) to prove the modules compose correctly. Property tests
target the same boundary functions `test_decode.py` covers with hand-picked
examples, but over a generated input domain, so the two suites are complementary,
not redundant.

## Marker convention

`@pytest.mark.perf` (registered in `pyproject.toml`'s `[tool.pytest.ini_options]`)
marks a test that hard-asserts a wall-clock or memory budget rather than a pure
behavioral outcome. The CI merge gate runs `pytest ... -m "not perf"`
(`.github/workflows/pipeline-ci.yml`) — **every `perf`-marked test is deselected
in CI**, because coverage tracing plus shared, noisy CI runners inflate both
timing and RSS unpredictably enough to make the budget assertion flaky rather
than meaningful (`M4P-10`). `perf` tests run locally (`make test` / bare
`pytest --cov=app` applies no marker filter, so they run by default) and in the
load-campaign workflow against staging.

**This is a real, disclosed gap, not a paper cut.** A `perf`-marked test asserts
a wall-clock/RSS proxy for a behavior that, when the behavior itself is a
security control (bounded memory, not just "feels fast"), needs an
automated CI-gated guard too — a proxy that never runs in CI is not a gate.
`app/services/metrics.py`'s full-resolution sharpness/clipping pass (plan.md
Part 3) is the concrete case this run added:

- **AC18** (`test_full_res_pass_never_exceeds_the_bounded_buffer`) is
  deliberately **NOT** `perf`-marked. It instruments `_compute_luma` directly
  and asserts the *invariant* ("no single buffer larger than
  `max(SHARPNESS_TILE_PX**2, CLIP_CHUNK_PIXELS)` is ever materialized") rather
  than a wall-clock/RSS proxy for it — fast, deterministic, and it runs in
  every CI merge gate. This is the test that actually keeps the High-severity
  DoS threat (plan.md threat D1) guarded on every merge.
- **AC19** (`test_peak_rss_at_the_pixel_cap_stays_within_budget`) and **AC26**
  (`test_full_res_pass_under_3s_at_24mp`) ARE `perf`-marked — they measure real
  OS-reported peak RSS (`resource.getrusage`) and real wall-clock time, which
  is exactly the kind of measurement AC18 avoids needing precisely because it
  doesn't run in CI. They exist to catch a regression a developer can run
  locally, not to gate the merge.

This is the concrete answer to `docs/finding-ledger.md` row 19's queued
question — "does any automated gate exercise `perf`-marked functional
asserts?" — for this feature: **no**, `-m "not perf"` deselects them every
time, exactly as designed; **AC18 exists specifically because that answer is
no**, so the DoS threat still has an automated, CI-gated guard even though its
`perf`-marked timing/memory siblings don't run there. Any future `perf`-marked
test that is the ONLY guard against a security-relevant threat should get a
non-`perf`, CI-gated invariant counterpart the same way.

**Feature 5 adds two more `perf`-marked tests, both timing/memory proxies for
non-security claims (a latency budget, a "no second buffer" claim already
guarded structurally elsewhere), not new DoS-threat guards, so neither needed
an AC18-style non-`perf` counterpart:**

- `tests/test_metrics.py::test_local_pass_under_ceiling_at_45mp` (AC25) —
  the whole local pass (full-res metrics → downscale → aggregate metrics →
  EXIF extraction) on a fixed 45 MP synthetic frame, asserted under 1500 ms.
  Calibrated against the operator's own pre-feature measurement on this
  machine (764 ms at 45 MP); measured in this run's session at 707-725 ms
  across four separate executions — essentially unchanged from baseline, well
  inside the 1500 ms budget, confirming the feature added no meaningful
  latency to the local pass (`.pipeline/implementation-progress.md`'s T8
  entry records all four measured runs). Deliberately bypasses
  `decode_image` (which would fold in JPEG-decode time the 764 ms baseline
  doesn't include) — the JPEG encoding needed only to give `extract_exif`
  real bytes happens in a session-scoped fixture, outside the timed region.
- `tests/test_exif.py::test_extraction_rss_delta_stays_bounded_on_a_large_file`
  (AC17's `perf`-marked half) — mirrors the AC18/AC19 pairing above: the
  deterministic, CI-gated half of the "EXIF extraction never copies the
  whole file" claim is the adapter's own read-accounting assertion
  (non-`perf`, in the same file); this test adds the real-RSS-measurement
  corroboration on top, not the only guard.
