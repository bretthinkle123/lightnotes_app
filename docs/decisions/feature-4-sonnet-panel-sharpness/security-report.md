---
status: clean
feature: feature-4-sonnet-panel-sharpness
branch: feature-4-sonnet-panel-sharpness
ran_at: 2026-08-03T02:13:50Z
scope: diff
since_commit: 1618183119e49c3c302e2dc1eacc37abe419b70d
scanned_change_hash: c68ef849d1a2d36abf76e775c7c4e5cb4230f542426efcd606f4cc53c731de07
critical_count: 0
warning_count: 7
fixed_count: 2
total_findings: 9
semgrep_findings: 0
osv_findings: 0
gitleaks_findings: 0
trivy_findings: null
checkov_findings: null
stride_mechanisms_verified: 12
stride_mechanisms_missing: 0
stride_new_threats: 1
asvs_reconciled: true
---

# Security report — feature-4-sonnet-panel-sharpness

**One line:** the full-resolution metric pass shipped with a memory bound that was
**real but incomplete** — it held on the row axis only, so a legal ~57 KB extreme-aspect
upload defeated it (measured 10,000,000-px buffer against a declared 1,000,000-px
ceiling, extrapolating to ~2.4 GB of float64 at the pixel cap). That was **threat D1
reopened**, and it is **fixed here**. Everything else in the change set holds up.

**This report completely replaces the previous feature's artifacts on disk.** The prior
`security-report.md` / `security-status.json` described feature-3 (`since_commit 11d43ef`,
`ran_at 2026-07-23`) and had no bearing on this change set.

## Scope

Diff-scoped per `diff-scoping-conventions`: `git diff HEAD --name-only` ∪
`git ls-files --others --exclude-standard` against `HEAD = 1618183`. **29 files**
(25 tracked, 4 untracked), of which 18 are `.py`/`.js` and were passed to SAST:

```
app/routes/analyze.py            app/services/anthropic_client.py   app/services/decode.py
app/services/metrics.py          app/services/recipe.py             app/services/rerun.py
app/static/app.js                e2e/analyze-handoff.spec.js        e2e/helpers.js
e2e/session-reset.spec.js        tests/integration/test_analyze.py  tests/integration/test_rerun.py
tests/integration/test_static_frontend.py                           tests/test_anthropic_client.py
tests/test_decode.py             tests/test_main.py                 tests/test_metrics.py
tests/test_recipe.py
+ 11 markdown/doc files (CLAUDE.md, PROJECT.md, README.md, system_architecture.md,
  app/services/README.md, app/static/README.md, tests/README.md, docs/finding-ledger.md,
  docs/feature-briefs/*.md x3)
```

No `infra/` directory and no `Dockerfile` in the change set → **Checkov and Trivy
`config`/`image` are not applicable** and were not run. Both are recorded as `null`, never
`0` — a `0` would be a claim that the scanner ran and found nothing.

Trivy **`fs`** *was* run over the whole dependency surface (0 findings; stamped in
`scan-log.jsonl`; raw output at `.pipeline/trivy-fs.json`). It is deliberately **not**
claimed in `scan_artifacts`, because `reconcile-scans.sh` resolves a `trivy` entry to the
conventional `.pipeline/trivy-config.json` path, which does not and should not exist here.
Claiming it would have asserted a Dockerfile/image scan that never happened. The `fs` run is
disclosed here in prose instead — the honest shape for "ran, but outside the reconciler's
named convention".

## Tools run (all native binaries on this Linux/WSL host — no Docker path needed)

| Tool | Invocation | Result | Artifact |
|---|---|---|---|
| **Semgrep** | `scan --config=auto --config=p/secrets --config=p/owasp-top-ten --config=p/python --config=p/javascript` over the 18 code files | **0 findings**, 0 errors, 18 files scanned | `.pipeline/semgrep.json` |
| **OSV Scanner** | `scan --format json .` | **0** (1 filtered by the committed `osv-scanner.toml` — see F7) | `.pipeline/osv.json` |
| **Gitleaks** | `dir --report-format json` (whole repo, 79 MB) | **0 leaks** | `.pipeline/gitleaks.json` |
| **Trivy** | `fs --scanners vuln,secret,misconfig --severity CRITICAL,HIGH` | **0** vulns / 0 misconfig / 0 secrets (`uv.lock` resolved) | `.pipeline/trivy-fs.json` |
| **ASVS Tier-1 SAST** | `asvs-sast.sh` | **0 critical, 0 warning** | `.pipeline/asvs-sast.json` |
| **lockfile-check** | `lockfile-check.sh` | **clean** (exit 0) — no manifest moved without its lockfile; no new dependency this feature | — |
| **store-compliance** | `store-compliance.sh` | no-op (no Apple/Play target) | — |
| **egress-check** | `egress-check.sh` | silent no-op (no Layer-2 proxy log provisioned) | — |
| **ast-grep** *(advisory only)* | 3 structural rules over `app/`, `app/static/app.js`, `e2e/` | 2 leads (both pre-existing) | `.pipeline/ast-grep.txt` |

Every scan is stamped in `.pipeline/scan-log.jsonl`. Semgrep and Gitleaks were re-run
**after** remediation, so the artifacts hashed in `security-status.json` reflect the final
tree.

---

## The headline finding: the bounded-memory claim did NOT survive adversarial checking

The task asked for this to be verified adversarially rather than accepted. It does not hold
as shipped. Exactly what broke, and how.

### What the plan claimed

`app/services/metrics.py` moved sharpness and clipping to full resolution under a scheme
whose *"peak memory is a **constant, independent of source image size**"* — the sole reason
a full-res pass on `/analyze` and `/api/photos/{id}/rerun` was allowed to exist at all
(plan threat **D1, High**). Two mechanisms: sharpness → a deduplicated 3x3 grid of
`SHARPNESS_TILE_PX = 512` tiles; clipping → an exact whole-frame census over
`CLIP_CHUNK_PIXELS = 1_000_000` **row bands**.

### What was actually true

The **sharpness half holds.** `_tile_bounds` clamps both `tile_height` and `tile_width` to
`min(512, dim)`, so a tile is at most 512x512 for *every* shape, including 1xN and Nx1. I
probed 1x1, 10x2 000 000, 4x12 500 000 and 2 000 000x10 — the tile pass never exceeded
512² px. The degenerate-dimension and dedup arithmetic is correct as written.

The **clipping half did not.** The band size was:

```python
rows_per_chunk = max(1, CLIP_CHUNK_PIXELS // max(width, 1))   # floors at 1
band = rgb[row_start:row_end]                                 # <- full width, always
```

`rows_per_chunk` floors at **1 row**, but the band spans the **entire width**. So the real
bound was `min(rows_per_chunk, height) * width`, which is at most `CLIP_CHUNK_PIXELS`
**only while `width <= 1 000 000`**. Above that, one row is already over budget and peak
allocation scales **linearly with the frame** — precisely the property D1 needed ruled out.
`_compute_luma` holds three `float64` channel copies live simultaneously plus weighted-sum
temporaries: roughly **24–48 bytes per pixel of band**.

### Measured, not reasoned

Instrumenting `_compute_luma` exactly the way the AC18 test does, **before** the fix:

| Frame (h x w) | Frame px | Largest buffer built | vs. 1,000,000-px ceiling | Peak RSS delta |
|---|---|---|---|---|
| 3000 x 4000 *(the AC18 test's own shape)* | 12,000,000 | 1,000,000 | within | 47 MB |
| 10 x 2,000,000 | 20,000,000 | **2,000,000** | **2x over** | 46 MB |
| 4 x 12,500,000 | 50,000,000 | **12,500,000** | **12.5x over** | **493 MB** |
| 2,000,000 x 10 | 20,000,000 | 1,000,000 | within | 0 MB |

Note the last row: the **transposed** case is fine. The defect is width-specific, which is
why the plan's 4:3 test shape could never catch it.

### It was reachable through the real request path, with a trivially cheap input

I built an actual PNG and ran it through the real `decode_image`:

```
crafted PNG: 10,000,000 x 2 = 20,000,000 px, wire size = 57.0 KB
  -> passes read_upload_within_cap (50 MB cap)
  -> 20,000,000 <= MAX_IMAGE_PIXELS (100,000,000) -> accepted by _reject_if_over_pixel_cap
  -> largest single luma buffer built = 10,000,000 px  (declared bound 1,000,000) -> 10x over
```

A **57 KB** upload. Both upstream guards pass it legitimately — it is not malformed, it is
a legal image with an unusual aspect ratio. Scaled to the cap (`1 x 100,000,000`, still a
few hundred KB on the wire) the census would build a 100,000,000-px band ⇒ **~2.4 GB of
float64 luma copies** in a **single-process** app, for every concurrent request. And per
the plan's own analysis, `POST /api/photos/{id}/rerun` re-decodes the **stored blob**, so
the attacker uploads once and replays the spike at will with no further upload — the
cheaper repeat vector D1 explicitly named.

### The fix (F1)

`app/services/metrics.py::_clipping_percentages` — bound **both** axes:

```python
rows_per_chunk = max(1, CLIP_CHUNK_PIXELS // max(width, 1))
cols_per_chunk = max(1, CLIP_CHUNK_PIXELS // rows_per_chunk)      # NEW
for row_start in range(0, height, rows_per_chunk):
    row_end = min(row_start + rows_per_chunk, height)
    for col_start in range(0, width, cols_per_chunk):             # NEW
        col_end = min(col_start + cols_per_chunk, width)
        band_luma = _compute_luma(rgb[row_start:row_end, col_start:col_end])
        ...
```

`rows_per_chunk * cols_per_chunk <= CLIP_CHUNK_PIXELS` for every shape, by construction:
when `width >= 1e6`, `rows = 1` and `cols = 1e6`; when `width < 1e6`,
`cols = floor(1e6 / rows) >= width`, so **normal frames take exactly one column band and
the walk is byte-for-byte the behaviour it had before** — same buffers, same iteration
count, no added cost on the common path. The census stays **exact**: every pixel is visited
exactly once, and the denominator is still `height * width` read from `rgb.shape`, never
from attacker-supplied header metadata.

**Verification after the fix** — same instrumentation, same shapes:

| Frame | Largest buffer | Within ceiling |
|---|---|---|
| 3000 x 4000 | 1,000,000 | yes |
| 10 x 2,000,000 | 1,000,000 | yes |
| 4 x 12,500,000 | 1,000,000 | yes |
| 2,000,000 x 10 | 1,000,000 | yes |

And an A/B attribution on the extreme-aspect frame, isolating the new pass from the
pre-existing decode: `decode_image()` peak RSS with the full-res pass **stubbed out** =
**429 MB**; with it **live** = **430 MB**. The full-resolution pass now costs **+1 MB** on
a frame that previously cost it hundreds. The remaining 429 MB is the pre-existing
`np.array(image.convert("RGB"))` + `_downscale`'s full-resolution `Image.fromarray` copy —
**explicitly disclosed and accepted in the plan** ("`_downscale` still copies at full
resolution — pre-existing, unchanged, outside this feature's bound") and **not** this
feature's regression. I am not folding it into this feature's ledger.

### The regression guard (part of F1)

The reason this shipped is that AC18 — correctly built as the **non-perf, CI-gated** guard
for D1 — asserts the invariant on **one** shape, 3000 x 4000, where it happens to hold. A
property asserted at a single point is not a property. Added to `tests/test_metrics.py`:

- `test_bounded_buffer_holds_for_extreme_aspect_ratios` — parametrized over
  `(2, 2_000_000)`, `(1, 4_000_000)`, `(2_000_000, 2)`; **non-perf**, so it runs in the CI
  merge gate alongside AC18 (this matters — see ledger row 19 below).
- `test_clipping_census_is_exact_on_an_extreme_aspect_ratio` — blown pixels spread across
  several column blocks including the far edge, so a walk that dropped a block under-reports
  and turns red. Bounding memory must not cost census accuracy.

Suite after remediation: **418 passed, 100% statement and branch coverage on `app/`** (was
414 — the 4 new tests), and `make e2e` **7/7 green**.

---

## Fix 2 — the display clamp's bidi set was a subset of the class it named (F2)

`app/static/app.js::displayFileName` is the new DOM sink for `File.name`. The mitigation
for threat **T2** is named as stripping *"bidirectional-override code points (the
Trojan-Source / RTL-spoof class)"*. The shipped pattern covered LRM/RLM, the
LRE/RLE/PDF/LRO/RLO embeddings, and the LRI/RLI/FSI/PDI isolates — but **omitted U+061C
ARABIC LETTER MARK**, which is a member of the Unicode `Bidi_Control` property and part of
the same attack class. It also omitted U+200B–U+200D (zero-width space / non-joiner /
joiner); JavaScript's `\s` does **not** collapse those, so they survived the whitespace pass
and reached the DOM invisibly.

```
- /[ -‎‏‪-‮⁦-⁩]/g
+ /[ -؜​-‍‎‏‪-‮⁦-⁩]/g
```

`‎` and `‏` are kept as explicit escapes rather than folded into a
`​-‏` range, because `test_static_frontend.py` greps the pattern source for those
exact substrings — folding them would have silently broken the source-marker test.

Verified against the shipped pattern with an attack-string harness — RLO override, U+061C,
zero-width joiners, CRLF, C0 controls, DEL, bidi isolates, a 500-char name, empty,
whitespace-only: **no unsafe code point survives the clamp**, the 64-char cap holds
(`len=65` with the ellipsis), and empty/whitespace falls back to `'your photo'`.

**This was correctly not an XSS finding, and I did not treat it as one.** The value renders
as a React **text child**; `dangerouslySetInnerHTML` appears nowhere in the bundle, and an
independent ast-grep structural sweep for `innerHTML` / `outerHTML` / `eval` /
`new Function` / `insertAdjacentHTML` / `document.write` over `app/static/app.js` and `e2e/`
returned **zero hits**. An HTML-shaped filename (`<img src=x onerror=alert(1)>.png`) is
preserved verbatim by the clamp and escaped by React — correct behaviour. The escaping story
holds end to end. This fix closes a **spoofing/display** gap, not an injection one, which is
why it is recorded at warning severity.

---

## Complete findings inventory

Every finding from steps 2–6, exactly once, regardless of severity, exploitability, or
whether it was fixed.

| # | source | id | severity | exploitable | location | disposition |
|---|---|---|---|---|---|---|
| F1 | manual-6d (efficacy) | STRIDE D1 — full-res clipping census memory bound holds on the row axis only; defeated by `width > CLIP_CHUNK_PIXELS` | **critical** | **yes** | `app/services/metrics.py:353` (`_clipping_percentages`) | **fixed** |
| F2 | manual-6d (efficacy) | STRIDE T2 — `UNSAFE_DISPLAY_CHAR_PATTERN` omits U+061C (Bidi_Control) and U+200B–U+200D | warning | no (display spoof only; React escapes) | `app/static/app.js:393` | **fixed** |
| F3 | manual-6f | STRIDE delta — AC18's DoS guard asserted on a single frame shape; the invariant was untested for the shape class that breaks it | warning | n/a (test-coverage gap) | `tests/test_metrics.py:336` | **fixed** (guard added; part of F1) |
| F4 | manual-6d (efficacy) | Async runtime: `decode_image` / `compute_metrics` / `generate_analysis` / `_persist_or_rollback` run synchronously on the event loop; this feature **lengthens** the window | warning | no | `app/routes/analyze.py:172-190`, `app/services/rerun.py:99` | **reported-only — PRE-EXISTING** (ledger row 15) |
| F5 | manual-6f | `POST /api/photos/{id}/rerun` has no NO-PARAMS contract; unknown query params accepted | warning | no | `app/routes/photos.py` (rerun route) | **reported-only — PRE-EXISTING** (ledger row 16) |
| F6 | manual-6d (efficacy) | CI runs `pytest -m "not perf"`, so the perf-marked RSS budget test never executes in the merge gate | warning | no | `.github/workflows/`, `tests/test_metrics.py` | **reported-only — PRE-EXISTING** (ledger row 19) |
| F7 | osv | `GHSA-6w46-j5rx-g56g` / `CVE-2025-71176` / `PYSEC-2026-1845` — pytest 8.3.5, dev-only | warning (CVSS **6.8**, below the 7.0 gate floor) | no | `osv-scanner.toml` (committed ignore) | **reported-only** — safe version `pytest 9.0.3` |
| F8 | manual-6a | `apiKey: 'demo-api-key'` (Firebase emulator config, `demo-lightnotes` project) | warning | no | `app/static/app.js:612` | **reported-only — PRE-EXISTING, false positive** |
| F9 | manual-6c | `f"PRAGMA user_version = {SCHEMA_USER_VERSION}"` — f-string SQL | warning | no | `app/db/__init__.py:74` | **reported-only — PRE-EXISTING, false positive** |

`total_findings = 9`; `critical_count = 0` (after remediation); `warning_count = 7`;
`fixed_count = 2` (F1, F2 — F3 is the regression guard shipped *as part of* F1's
remediation, not an independent code fix, so it is not double-counted).

### Notes on the reported-only rows

- **F7** is already covered by a **committed** `osv-scanner.toml` ignore with a written
  rationale, so CI's own OSV re-run honours it — the designed waiver channel, not prose-only
  triage. `osv-scanner` also reports an **unused ignore** for `PYSEC-2026-1845` (the alias
  now resolves through the GHSA id); harmless, worth tidying on the next dependency touch.
  `osv_max_cvss = 0` because **nothing remains** after the committed filter; the filtered
  item is 6.8, below the gate's 7.0 floor either way.
- **F8 / F9** are flagged by my own step-6a/6c greps only. **Neither Gitleaks, Semgrep
  `p/secrets`, nor Trivy `secret` raised them**, so no CI scanner will fail on them and **no
  tool-native ignore entry is required** — adding one would be noise. A Firebase web `apiKey`
  is a public client identifier by design, and this one points at a local emulator project.
  The `PRAGMA` value is a module-level `int` constant, and `PRAGMA` cannot take a bound
  parameter. Both are outside the change set.
- One further grep hit dismissed without an inventory row: `tests/test_anthropic_client.py:95`
  (`api_key="placeholder-key-for-signature-introspection-only"`) — a literal whose *value is
  its own disclaimer*, used to construct an unmocked SDK client purely for signature
  introspection. No scanner flags it; it is not a credential.

## Fixes applied

### F1 — `app/services/metrics.py`

- **`_clipping_percentages` (~line 353)** — added `cols_per_chunk` and the inner column loop;
  the band slice becomes `rgb[row_start:row_end, col_start:col_end]`. Before/after and the
  proof are in the headline section above.
- **`_clipping_percentages` docstring** — "row bands" → "blocks", stating the bound holds on
  both axes and why a single row of a very wide frame can itself exceed the budget.
- **`CLIP_CHUNK_PIXELS` module comment (~line 106)** — now says "blocks (bounded on BOTH
  axes, so an extreme aspect ratio cannot defeat it)". The old comment asserted a property
  the code did not have; leaving it would hand the next reader the same false confidence
  that produced this finding.
- **`tests/test_metrics.py`** — `test_bounded_buffer_holds_for_extreme_aspect_ratios`
  (parametrized x3, non-perf) and `test_clipping_census_is_exact_on_an_extreme_aspect_ratio`.

### F2 — `app/static/app.js`

- **`UNSAFE_DISPLAY_CHAR_PATTERN` (line 393)** — added `؜` and `​-‍`.
- **Comment above it** — records that the set is now the full Unicode `Bidi_Control`
  property rather than a subset, and that `​-‍` is included specifically because
  JS `\s` does not collapse those.

Post-fix consolidated re-scan (Semgrep + Gitleaks re-run over the final tree): **0 new
findings introduced by remediation**; `node --check app/static/app.js` clean; full pytest
suite 418 passed at 100% branch coverage; `make e2e` 7/7.

## Could not remediate

**None.** Both findings that warranted a code change were fixed in place and confirmed by
re-measurement.

## Action required (human / other roles)

1. **`pytest` CVE (F7)** — dev-only, CVSS 6.8, **below** the deploy gate's 7.0 floor, so it
   does **not** block. Safe version `pytest 9.0.3` when the dependency set is next touched.
   Per the security/debugging split I do **not** bump manifests; nothing here is gating.
2. **Tidy the unused `PYSEC-2026-1845` ignore** in `osv-scanner.toml` on the same pass.
3. **Ledger row 15 is now materially more expensive** — see the pre-existing section below.
   Already an accepted deploy-precondition; this feature re-prices it, and T10 disclosed
   that honestly.

---

## Pre-existing conditions — NOT this feature's regressions

Called out separately so the diff reviewer can tell them apart. All three reproduce exactly
as recorded in `docs/finding-ledger.md`.

**Ledger row 15 — sync work on the async event loop (F4).** Confirmed by ast-grep structural
sweep (`blocking-cpu-in-async`), which flags `generate_analysis(...)` and
`_persist_or_rollback(...)` inside `async def analyze` at `app/routes/analyze.py:174` and
`:182`; `decode_image` / `compute_metrics` sit on the same synchronous path at `:172-173`,
and `app/services/rerun.py:99` mirrors it. **This feature lengthens the window** — the
full-res pass adds real CPU work to `decode_image` on both `/analyze` and the rerun route.
T10 disclosed this and amended the ledger row rather than inheriting it silently, which is
the right call. Still an **accepted deploy-precondition**; threadpool dispatch belongs to
`docs/feature-briefs/deploy-readiness.md`, and doing it inside a metrics change would mix an
architectural change into a measurement change. *Not* raised as a finding against this
feature. Worth noting that **F1 makes this strictly better than it would otherwise have
been**: an unbounded multi-GB allocation on the event loop is a far worse blocking window
than a bounded one.

**Ledger row 16 — `POST /api/photos/{id}/rerun` accepts unknown query params (F5).**
Reproduced: `/analyze` has `_reject_unknown_query_params` (422) and a test pinning it; the
rerun route has no equivalent `NoQueryParams` dependency. `accepted:defer`, restated in the
plan's input-surface table row 5 and explicitly out of scope. It does not widen this
feature's surface — the rerun route's path `id` still resolves only through the owner-scoped
`get_photo_for_owner` lookup, and its body enums still go through `RerunRequest`.

**Ledger row 19 — CI runs `-m "not perf"` (F6).** Reproduced. The perf-marked peak-RSS test
at `MAX_IMAGE_PIXELS` (256 MB budget) **never executes in the merge gate**. AC18
(`test_full_res_pass_never_exceeds_the_bounded_buffer`) is correctly non-perf and is
therefore the only automated guard on the High-severity DoS threat — the plan reasoned this
through well and it is the right design. **The lesson from F1 is that being in the right lane
was necessary but not sufficient**: the guard ran on every merge and still passed while the
bound was broken, because it asserted the invariant at one frame shape. My added
extreme-aspect cases are deliberately **non-perf** for exactly this reason, so the guard now
covers the shape class that actually breaks it.

---

## 6d — STRIDE mechanism verification (presence **and** efficacy)

All 12 threats from `plan.md` "Step 2 — Threat enumeration" carry a concrete mechanism; none
is marked accepted-risk-without-mechanism. **12 verified, 0 missing.** Presence was not
treated as efficacy — the efficacy question is answered per row, and it is the efficacy
column that produced F1 and F2.

| Threat | Mechanism present? | Efficacy answer |
|---|---|---|
| **D1** DoS · full-res pixel pass (High) | yes — `SHARPNESS_TILE_PX=512`/`GRID=3` `metrics.py:108-110`, `_tile_bounds:293`, `_clipping_percentages:337`; upstream `read_upload_within_cap:109`, `_reject_if_over_pixel_cap:163`, `Image.MAX_IMAGE_PIXELS:50` | **Tiles: yes** (<=512² for every shape, incl. 1xN/Nx1 — probed). **Census: NO as shipped** → **F1, fixed**. Post-fix: <=1,000,000 px for every shape, +1 MB over the pre-existing decode baseline. |
| **D2** DoS · outbound Claude call | yes — `THINKING_CONFIG = {"type":"disabled"}` `anthropic_client.py:37` passed at `:92`; `timeout=` at `:93`; `RERUN_TIMEOUT_SECONDS=30.0` `rerun.py:49` | **Yes.** Set *explicitly*, not by omission — the whole point on Sonnet 5. `max_tokens=8000` at `:87` is not shared with a thinking budget, so the mid-JSON truncation vector is removed at source. Residual `max_retries=2` (O4) remains accepted. |
| **D3** DoS · browser backstop ticker | yes — `_analyzeBackstopTicker`, stage guard first statement, `clearInterval` on unmount | **Yes** — early return is the first statement; unmount clears. |
| **T1** Tampering · pathological geometry | yes — `_tile_bounds` clamps `min(512, dim)`; `_axis_tile_starts` dedups through a set; `max(1, …)` on the chunk row count; denominator from `rgb.shape` | **Yes.** Probed 1x1, 1xN, Nx1, and chunk-boundary shapes: no empty slice, no negative extent, no division by zero, no `NaN`. Denominator never from attacker-supplied header metadata. **Note:** the *arithmetic* was sound; the F1 defect was the **bound**, not a crash. |
| **T2** Tampering · untrusted filename in the DOM | yes — `displayFileName` `app.js:390`, `UNSAFE_DISPLAY_CHAR_PATTERN:393`, React text child `:1921` | **Partial as shipped** → **F2, fixed**. Injection structurally impossible (no `dangerouslySetInnerHTML`/`innerHTML`/`eval` anywhere — ast-grep clean); the *spoofing* half had a Bidi_Control subset gap, now closed and re-verified against attack strings. Server-side `sanitize_filename` remains authoritative (ASVS 2.2.2). |
| **T3** Tampering · outbound request config | yes — `MODEL_ID`/`MAX_OUTPUT_TOKENS`/`THINKING_CONFIG` as module constants in the only module allowed to import `anthropic`; AST tree-scan in `tests/test_budget.py` | **Yes.** No env var, request field, or prompt content can reach them. |
| **I1** Info disclosure · error responses | yes — `app/errors.py` single envelope facade | **Yes.** No SDK text, prompt fragment, or trace escapes; the truncation vector is removed at source by D2. |
| **I2** Info disclosure · `ImageMetrics` → Claude | yes — `_build_user_prompt` `recipe.py:120` | **Yes — re-verified after the reshape.** The builder's parameters are `(metrics: ImageMetrics, focal, light, photo_type)`; it never receives the RGB array. Every interpolation is a `float` off the 12-field dataclass under an explicit format spec (`:.3f`/`:+.2f`/`:.1f`/`:.0f`), plus `_describe_shot_context` over three `Literal`-validated enums. The filename reaches `AnalysisResult.file` at `:112` **after** `generate_recipe` returns. `sharpness_index` is gone from `ImageMetrics` (12 fields) and from the Sharpness prompt line (`lap_var` only), and `tests/test_recipe.py` pins its absence **positively**. Privacy property intact: only derived numerics + allowlisted enums cross to Claude; never image bytes, never the filename. |
| **I3** Info disclosure · persisted results | yes — no metrics columns in `app/db/schema.sql`; `ImageMetrics` never persisted | **Yes.** Nothing to migrate/backfill; rerun re-decodes the blob so old photos get the new method for free. No migration files in the change set → step 5 migration scan is n/a. |
| **R1** Repudiation · audit trail | yes — `analysis.rerun` info/error events `rerun.py:126,137`; `photo.create` on analyze | **Yes.** Verified fields: `operation`, `user_id` (opaque uid), `photo_id`, `outcome`, `duration_ms`, `error_type` (**class name, not message**). No filename, token, body, or PII. Structured fields, so no newline/CR forging surface. Event set unchanged → AC35's check stays green. |
| **E1** EoP · stored photo blobs | yes — `get_photo_for_owner` before `rerun_analysis`; `add_result_version_evicting_oldest(owner_uid, …)` re-verifies at write time | **Yes.** `full_res` is derived inside `decode_image` from the caller's own already-owned blob and crosses no ownership boundary. |
| **S1** Spoofing · route auth | yes — `Depends(require_auth)` + `Depends(require_user_quota)` `analyze.py:136-137`; owner-scoped lookup on rerun | **Yes.** No new unauthenticated surface. This is what kept D1 at High rather than Critical — and why F1, while serious, was bounded to *authenticated, throttled, attributable* principals. |

**Topology efficacy note (the M3-class question):** this app is deliberately
**single-process with no load balancer or reverse proxy**, so the Tier-1 IP throttle keying
on `request.client.host` is correct here and needs no forwarded-header derivation. The plan
states this explicitly and it checks out — this is the case where "no ProxyHeaders
middleware" is the right answer, not an oversight. It changes the moment a proxy is
introduced by the deploy PR.

**DB-privilege efficacy:** n/a — no RLS policies, no GRANT/REVOKE, no append-only claim, and
no SQL at all in this change set. ast-grep's SQL/RLS rules had nothing to match.

## 6f — STRIDE delta / attack-surface reconciliation

Worked from the diff; `.pipeline/surface-delta.md` read as a **hint** and independently
verified. Every claim in it reconciles against the actual diff (no stale entries), and its
central call is correct: **T4 is the load-bearing task** — where `compute_full_res_metrics`
becomes reachable from the live request path via `app/routes/analyze.py:173` and
`app/services/rerun.py:99`.

- **New entry points:** none. No new route, path, method, CLI command, queue consumer, or
  webhook. `DecodedImage` gained a field; `compute_metrics` gained a keyword. Confirmed
  against the diff.
- **New trust boundaries:** none. Same single outbound destination (Anthropic), no new
  subprocess, no new fetch target, no new dependency (`numpy` unchanged and exact-pinned;
  `lockfile-check` clean; no dependency-audit trigger).
- **New data flows / sinks:** two, both threat-modelled — the full-res pixel pass (D1) and
  the `File.name` DOM sink (T2). No new stored field, column, log field, or cache.
- **New privilege / authz surface:** none. The session-reset factory is a client-side
  **privacy hardening** (one session's `pendingFileName`/`vibe`/`signIdx` can no longer leak
  into the next sign-in on a shared machine), not a new capability — verified structurally
  and at browser level by `e2e/session-reset.spec.js`, which implementation confirmed fails
  against the pre-fix sign-out handler for the *specific* reason the ledger row named.

**`stride_new_threats: 1`** — the surface the plan did not cover is not a new *entry point*
but a **new failure mode of a planned mitigation**: the shape class
(`width > CLIP_CHUNK_PIXELS`) under which D1's own bound does not hold. Recorded as **F1**,
disposition **fixed**, plus **F3** (its CI-gated regression guard). Everything else the diff
introduces was already covered by a threat-model entry with a mechanism, verified in 6d.

### Threat-model addendum

| STRIDE | New/changed surface | Gap | Disposition |
|---|---|---|---|
| Denial of Service | `_clipping_percentages` row-band census over the full-resolution array, reachable from `/analyze` and `/api/photos/{id}/rerun` | D1's memory bound is row-axis-only; a legal extreme-aspect upload (`width > 1,000,000`, e.g. a 57 KB `1x100,000,000` PNG) makes peak allocation scale with the frame — the exact property D1 was written to exclude. Threat-modelled as *mitigated*; the mitigation did not cover this input class. | **fixed** (F1: both-axes chunking + non-perf CI-gated extreme-aspect regression tests) |

## 6a/6b/6c/6e — manual checks

- **6a Secrets.** Gitleaks (repo-wide, 79 MB) **0 leaks**; Semgrep `p/secrets` **0**; Trivy
  `secret` **0**. `.env` is gitignored (`.gitignore:151-152`) and `git ls-files .env` returns
  nothing. No secret in `CLAUDE.md`, `PROJECT.md`, or any config in the change set. My
  independent grep raised F8 and the `test_anthropic_client.py:95` placeholder, both
  dismissed above with reasons.
- **6b Row-level security.** No SQL, ORM query, or new table/column in the change set. The
  two user-owned-data paths the diff touches are unchanged and re-verified:
  `photos.get_photo_for_owner` before `rerun_analysis`, and
  `add_result_version_evicting_oldest(owner_uid, …)` re-checking at write time. No unscoped
  read of user-owned data.
- **6c Input validation / output encoding.** Inputs: multipart bytes (byte cap enforced
  *during* the streamed read, pixel cap from header metadata *before* decode), extension
  against anchored sets, `focal`/`light`/`photo_type` through `AnalyzeForm`'s `Literal`
  enums → 422 before any Claude call, `/analyze` query params rejected 422. Nothing reaches
  business logic or a DB query unvalidated. **Output encoding by sink:** HTML body — React
  text children throughout, no autoescape opt-out anywhere in the bundle; HTML attribute — no
  user data in attributes (styles are code-owned objects); **JavaScript** — no inline
  `<script>` interpolation, no `eval`/`new Function`/`on*=` (ast-grep clean); **URL** — no
  user data in `href`/`src`/redirect targets (`blob:` URLs come from `URL.createObjectURL`,
  not from user strings). F9 is the only f-string-SQL hit and is a non-parameterizable
  `PRAGMA` over an `int` constant, outside the change set.
- **6e Log-sink safety.** The only logging in the change-set service files is
  `rerun.py:126,137`. Fields are structured and server-controlled: opaque `user_id`,
  `photo_id`, `operation`, `outcome`, `duration_ms`, and `error_type` — the exception **class
  name**, never its message, so an SDK/decoder message cannot leak a path or prompt fragment.
  No raw request body, password, token, API key, filename, or unredacted PII. No
  user-controlled string reaches a log line, so there is no newline/CR forging surface.

## 6g — ASVS 5.0.0 reconciliation (**AC31 — delegated to security, delivered here**)

AC31 is this section. Implementation deliberately did not build it; `surface-delta.md`
records that correctly. Reconciled against the plan's `## ASVS Compliance` block: **L1 + L2
universally on every triggered chapter**, plus the one in-scope **L3** item, honouring the
four human-recorded waivers. **34 requirements verified; `l1_l2_missing: []`,
`l3_in_scope_missing: []` → `reconciled: true`.**

| Chapter | Triggered by | Verdict |
|---|---|---|
| **V1** Encoding & Sanitization | the new DOM sink; prompt construction | **Met.** React text-child rendering with no escaping opt-out; `displayFileName` clamp (1.2.1, 3.2.2 via T2) — strengthened by **F2**. No injection sink: Semgrep `p/owasp-top-ten` 0, ast-grep DOM-sink sweep 0. |
| **V2** Validation & Business Logic | multipart upload, form enums, geometry arithmetic | **Met.** 2.2.1 — anchored enum/extension allowlists; degenerate-geometry arithmetic verified by hand-picked and Hypothesis property tests. 2.2.2 — server-side `sanitize_filename` remains authoritative over the client display clamp. 2.4.1 — anti-automation via Tier-1 IP + Tier-2 per-uid throttles + daily call cap. |
| **V3** Web Frontend Security | the analyzing panel's new element | **Met.** CSP `default-src 'self'` with explicitly justified `script-src`/`frame-src`/`connect-src`/`img-src` entries, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy` — all pre-existing, unchanged, pinned by tests. **3.4.1 (HSTS) waived** (localhost/HTTP; header lands with the deploy PR). *Advisory:* CSP declares no `base-uri` or `form-action` (`default-src` does not cover `base-uri`) — pre-existing, outside the diff, recorded in `doc_advisory` as **3.4.5**, non-blocking. |
| **V4** API & Web Service | `/analyze`, rerun | **Met.** 4.1.1 — explicit outbound timeout on every SDK call (60 s / 30 s). `/analyze` NO-PARAMS contract enforced 422. Rerun's missing NO-PARAMS contract is **F5**, pre-existing `accepted:defer`, not an unmet ASVS item for this change set. |
| **V5** File Handling | the upload path | **Met.** 5.2.1 — byte cap enforced during the streamed read. **5.2.6 (in-scope L3, the pixel-flood guard)** — `MAX_IMAGE_PIXELS` + `Image.MAX_IMAGE_PIXELS` + `_reject_if_over_pixel_cap` at header-read time, **plus** the second-layer bound that makes an image *at* the cap safe rather than merely capped. **This is the item F1 was about: not satisfied as shipped for extreme aspect ratios, satisfied now.** 15.3.5 — geometry arithmetic verified. **5.4.3 (AV scan) waived** (bytes never re-served as executable/downloadable content). |
| **V8** Authorization | rerun ownership | **Met.** 8.2.1 / 8.2.2 / 8.3.1 — ownership checked before `rerun_analysis` and re-verified at write time; `test_owner_isolation.py` unchanged and green. |
| **V12** Secure Communication | outbound Anthropic call | **Met.** TLS via the SDK; no cert/TLS handling changed by this feature. |
| **V13** Configuration | model/thinking/token constants; API key | **Met.** 13.3.1 / 15.2.3 — outbound config as module constants in the sole `anthropic`-importing module, enforced by an AST tree-scan; API key resolved through the secrets facade (`get_secret`), never inline `os.environ`; fail-closed **before** decode/metric work. *Advisory:* `doc_advisory` **13.1.1** (documentation-section item). |
| **V15** Secure Coding & Architecture | the new bounded pass | **Met.** 15.2.2 — resource bounds on every newly expensive path (**after F1**). 15.2.3 — SDK chokepoint. 15.3.1 — no pixel data crosses a boundary. 15.3.5 — degenerate-input arithmetic. |
| **V16** Logging & Error Handling | rerun events, error envelope | **Met.** 16.2.1 / 16.2.5 / 16.3.4 — attributable events with opaque ids, no sensitive values. 16.5.1 / 16.5.3 — single error-envelope facade, no internals to the client. **16.4.2 / 16.4.3 waived** (structlog→stdout only; no deployed sink until the deploy PR). |

**`n/a` for this change set (recorded, not counted as missing):** V6 (no credential/identity
surface change), V7 (session unchanged), V9 (token verification path unchanged), V10 (OAuth
unchanged), V11 (nothing encrypted, hashed, or signed — ASVS Tier-1 SAST confirms 0 for
JWT-none/KDF/CSPRNG/cipher), V14 (**no new stored or sensitive field**), V17 (no WebRTC).

**Waivers honoured — all four read from the plan's human-authored `## ASVS Compliance`
block:** `5.4.3`, `16.4.2`, `16.4.3`, `3.4.1`. I created no waiver; none was created for F1
or F2 — both were **fixed** instead.

**Every ASVS id planning cited in a threat mitigation was checked** (the ASVS analogue of the
6d mechanism check): 15.2.2, 5.2.1, 5.2.6, 2.4.1, 4.1.1, 2.2.1, 15.3.5, 1.2.1, 3.2.2, 5.4.1,
2.2.2, 13.3.1, 15.2.3, 16.5.1, 16.5.3, 14.2.3, 15.3.1, 16.2.1, 16.3.4, 16.2.5, 8.2.1, 8.2.2,
8.3.1, 7.2.1, 9.1.1. The only cited requirement **not** satisfied on arrival was **5.2.6**
(via D1) — fixed under F1.

## Input-surface reconciliation

All **7** declared sources in the plan's input-surface table are implemented, and each has
both a validation contract and a rate-limit policy (or is a no-request client-side UX guard).
`uncontrolled: []`, `implemented (7) <= declared (7)` → `reconciled: true`. No input source
shipped that the plan never declared. Source 6 (`File.name` → the panel) is the one whose
contract changed; it is now stronger than declared after **F2**.

## Data-surface reconciliation

`classified: 0`, `sensitive: 0`, `unprotected: []` → `reconciled: true`. This feature stores
**no new user data**: no new DB table/column, file write, cache entry, or exported blob.
`ImageMetrics` has never been persisted (ledger row 24) and is not part of `AnalysisResult`.
The plan declares no `data_protection` criterion and none is required — verified against the
diff, not just against the declaration.

## ast-grep (advisory only — feeds no count or gate conjunct)

Ran per the conditional-mandatory trigger: the diff touches **async entrypoints**
(`app/routes/analyze.py`, `app/services/rerun.py`). It touches no SQL/RLS/migrations, so
those rules had nothing to match. Rules run and results — hits **and** clean — recorded here;
every execution is stamped in `.pipeline/scan-log.jsonl`; raw output in
`.pipeline/ast-grep.txt`.

| Rule | Result |
|---|---|
| `blocking-cpu-in-async` (Python) | **2 hits** — `analyze.py:174` `generate_analysis(...)`, `analyze.py:182` `_persist_or_rollback(...)` inside `async def analyze`. Investigated → **pre-existing ledger row 15** (F4), not a new defect. |
| `luma-on-unsliced-array` (Python) | **1 hit** — `metrics.py:174` `_compute_luma(rgb)` in `compute_metrics`. Investigated → **not a defect**: both `app/` call sites pass the *downscaled* array (<=1024 px long edge), structurally enforced by the `full_res=` AST call-site guard; the `full_res is None` fallback is a test-only path. Correctly **not** counted. |
| `dangerous-dom-sink-js` (`innerHTML`/`outerHTML`/`eval`/`new Function`/`insertAdjacentHTML`/`document.write`) over `app/static/app.js` + `e2e/` | **clean — 0 hits.** The independent structural confirmation behind the T2 "injection is impossible" claim. |

Per the advisory boundary, none of the above feeds `security-status.json` counts,
`scan_artifacts`, or any gate conjunct. F1 — which an ast-grep lead did *not* find — was
found by 6d efficacy reasoning plus direct measurement, and is counted through the normal
path.

## Self-audit

- Every file in the diff-scoped change set appears in the scan results (18 code files
  scanned by Semgrep; the 11 markdown files carry no executable surface and were covered by
  the repo-wide Gitleaks and Trivy `fs` passes). None silently skipped.
- The Complete findings inventory holds every finding from steps 2–6 — 9 rows, including the
  low-severity, non-exploitable, and deliberately-unfixed ones. `total_findings = 9` equals
  the row count. Every Fixes-applied / Action-required entry traces to exactly one inventory
  row.
- Every new/changed surface was reconciled against the threat model;
  `stride_new_threats = 1` equals the addendum row count, and that row also appears in the
  inventory as F1.
- Zero remaining critical findings, so there is no vague "potential issue" entry; both fixed
  criticals carry file **and** line.
- `security-status.json` counts match this report exactly (0 / 7 / 2 / 9).
- `status` is `clean` **iff** `critical_count == 0` after remediation — it is, in both files.
- `stride_mechanisms_verified (12) + stride_mechanisms_missing (0) = 12` = the number of
  non-accepted-risk STRIDE threats in `plan.md`. None skipped.
- Every triggered ASVS chapter verified at L1+L2 plus the in-scope L3; both missing-lists are
  empty and unwaived-item-free, so `asvs.reconciled = true` and `status: "clean"` is
  consistent with it. `n/a` chapters are recorded as `n/a`, not as missing.
- Every fix was confirmed by re-measurement (buffer instrumentation for F1, an attack-string
  harness for F2) and by a post-fix consolidated Semgrep + Gitleaks re-scan that introduced
  no new findings.
- **Scanner liveness:** required set for this change set = semgrep, osv, gitleaks, trivy-fs
  (always) — all four ran this pass with `scan-log.jsonl` stamps and non-empty artifacts.
  checkov and trivy-config are **not required** (no `infra/`, no Dockerfile) and are recorded
  as `null`, never `0`.
