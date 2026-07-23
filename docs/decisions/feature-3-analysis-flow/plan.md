---
feature: feature-3-analysis-flow
branch: feature-3-analysis-flow
test_strategy: pyramid
criteria_total: 10
delegated_criteria: []
design_authoritative: false   # .pipeline/design-spec.md is reference-only this run (no design-approved marker); operator brief intentionally deviates
---

# Plan — feature-3-analysis-flow

## Summary

Two deliberately-scoped changes to the existing `/analyze` flow, no new datastore
and no schema change. **(1)** Add a **pre-upload photo-type hint** as a new
`[Type ▾]` pill alongside the existing `[Focal ▾] [Light ▾]` shot-detail pills
(O1 resolved at the checkpoint: *separate controls*), and **remove the "Try a
sample photo" capability entirely** — the sample dropdown/CTA, the `SAMPLES` code
path, and the bundled sample assets are deleted (operator O1: users get their
feedback by uploading their actual picture). The hint attaches to whatever photo
the user provides (upload or drop); the hint plus the app's built-in
editing-style vocabulary (natural / high-contrast / cinematic / film·vintage) are
threaded into the Claude prompt **server-side** so the model knows both the genre
and the destinations it is optimizing toward. **(2)** Root-cause and fix the
analyze→results stall that reproduced *after* PR #4's `_tryFinalizeAnalysis` gate,
and back it with the repo's **first real browser-level (Playwright) regression
lane** — the source-level test that shipped with the prior fix could not, and did
not, catch it.

The core approach for (2) is chosen over "re-assert the prior source-level test"
because the prior test is exactly what gave false confidence: it proves the *shape*
of the completion gate in the served bytes, never the *runtime behavior* under a
real slow response and the real generative-background animation load. Only a real
browser, driving the real `app.js` against a delayed `/analyze` stub, exercises the
path that actually breaks (see **Frontend §4 — root-cause**).

## Context and current state (what exists today)

- `POST /analyze` (`app/routes/analyze.py`) is authenticated (`require_auth`),
  Tier-2 per-uid throttled (`require_user_quota`), Tier-1 IP throttled + daily-cap
  bounded (`app/middleware.py`, `app/services/budget.py`), validates `focal`/`light`
  against `Literal` allowlists (`app/schemas.py::AnalyzeForm`), decodes, computes
  metrics, calls Claude **once** through the sole SDK facade
  (`app/services/anthropic_client.py`), persists, and returns an `AnalysisResult`.
- The Claude prompt is built in `app/services/recipe.py`: a fixed `SYSTEM_PROMPT`
  ("patient teacher", four vibes) plus a user prompt of numeric metrics +
  `_describe_shot_context(focal, light)`. **Privacy invariant** (tested,
  `tests/test_recipe.py`): only derived numbers + allowlisted enums ever enter the
  prompt — never image bytes or the filename.
- The frontend (`app/static/app.js`, build-free React UMD) already, from feature-2:
  - gates sample selection behind an explicit "Analyze this sample" button
    (`selectSample` sets state only; `runSelectedSample` runs) — finding-ledger row
    35, commit `4c25003` **(this whole sample capability is removed by this feature
    — see Frontend §2)**;
  - has the two-condition completion gate `_tryFinalizeAnalysis` (response-arrived
    AND `MIN_ANALYZE_ANIMATION_MS` elapsed), armed by `_beginAnalyzePending` —
    finding-ledger row 33;
  - has `fetchWithTimeout` abort deadlines and inline error state — row 34.
- **Design source is reference-only this run.** `.pipeline/design-spec.md` exists
  but there is **no `design-approved` marker**, and the operator's brief
  *intentionally* overrides the design's original dropdown behavior (the design's
  SCREEN-1 dropdown "*triggers analysis*" on sample-row select — design-spec §5).
  I reuse the design's **visual vocabulary** (CMP-7 shot-detail pill, the token set)
  but **remove the sample-select behavior entirely** (operator O1) and add the type
  hint as a separate CMP-7 pill; the CMP-8 sample ink-CTA is removed with the sample
  capability. I do not re-normalize the design.

## Scope

**In scope:** the photo-type hint (new frontend pill + server-side prompt field),
the built-in editing-style prompt enrichment, **removal of the "Try a sample photo"
capability (UI + code + bundled assets)**, the stall root-cause + hardening, and a
Playwright regression lane.

**Explicitly out of scope** (operator-confirmed): SSE / real backend progress
events — the 6 animated analysis steps stay cosmetic frontend animation, no
`/analyze` progress signals; per-user stored preferences; **any DB schema change**;
changing the re-run path's stored columns. The photo-type hint is **request-scoped
and never persisted** (see *Data / migrations*).

---

## Frontend (`app/static/app.js`, `app/static/README.md`)

### 1. Add the photo-type hint as a new `[Type ▾]` shot-detail pill (change #1)

**What.** Introduce `state.photoType` (values `auto` | `portrait` | `scenic` |
`landscape`, default `auto`), rendered as a **new third shot-detail pill** next to
the existing Focal/Light pills — reusing the `renderShotDetailRow` / CMP-7 pattern
in `SHOT_DETAILS_ROW_STYLE`, so the idle box reads `[Type ▾] [Focal ▾] [Light ▾]` —
three pre-upload hints side by side, which is the design's own idiom for "context
about the shot." A new `PHOTO_TYPES` data bank (`[{k:'auto',label:'Auto · from
photo'},{k:'portrait',…},{k:'scenic',…},{k:'landscape',…}]`) drives it, mirroring
`FOCALS`/`LIGHTS`. Selecting a value only sets `state.photoType` and closes the menu
— **no fetch, no `runAnalysis`, no side effect.** The hint is sent with every
analysis via a new `photo_type` field on the `/analyze` FormData.

**Why (O1 resolved — separate controls).** The operator chose the recommended
*separate-controls* variant: the `[Type ▾]` pill sits next to Focal/Light, which
(a) keeps the control's meaning unambiguous — it describes *your* photo, exactly
like the other two hints — and (b) is a *reuse of an existing component* (CMP-7),
not a new visual primitive. Because the sample capability is removed entirely (§2),
there is no longer any coupling between the hint and a sample chooser to reconcile —
the two realistic alternatives from the first draft (composing the hint with a
sample button; demoting samples to a text link) are moot now that samples are gone.

### 2. Remove the "Try a sample photo" capability entirely (O1 scope change)

**What.** Per the operator, delete the sample-photo capability from the UI and the
code — users get their feedback by uploading their actual photo, so the bundled
synthetic samples add no value. Concretely, remove from `app/static/app.js`:
- the `SAMPLES` data bank and the `SAMPLE_*_STYLE` constants;
- `selectSample`, `runSelectedSample`, `renderSampleDropdown`,
  `renderSampleRunAffordance`;
- the `sampleKey` state field and **every read of it** — `curSample()`, the
  `reset()`/upload-path `sampleKey` clears (feature-2 findings #4/#5), and the
  sample dropdown + run-affordance + the surrounding "or" separator from
  `renderIdleBoxContent`/`renderHome`.

Delete the three bundled assets `app/static/samples/{portrait,scenic,landscape}.jpg`.

**`'auto'` focal/light semantics after removal.** Today `focalKey`/`lightKey` =
`'auto'` inherit from the picked sample via `curSample()`. With samples gone there
is nothing to inherit from, so `'auto'` now simply means "no hint" (the pill sends
`'auto'`, and `_describe_shot_context` already omits an `auto` phrase). This is a
simplification, **not** a behavior change for real uploads — a real upload never had
a sample to inherit from (feature-2 finding #4 already cleared `sampleKey` on
upload), so removing the inheritance path changes nothing a real user experiences.

**Assets: deleted, not retained (my call, per O1).** I delete the three sample JPEGs
rather than leave them served-but-unreachable. Reason: once the UI entry point is
gone they are dead weight at `/static/samples/*` — a reader (or a future contributor)
would reasonably read a served asset as a live feature, and the docs would have to
spend words explaining why they exist but aren't used. Deleting them keeps the served
surface honest (nothing ships that the app can't reach) and lets the docs simply drop
the sample promise. The browser E2E lane does **not** depend on them — it supplies its
test photo via an in-memory buffer (see *Test strategy*), so nothing in the repo still
needs the assets.

**Docs consequence (owned by the documentation stage).** The README's "Try a sample
photo works out of the box" promise (root `README.md`) and `app/static/README.md`'s
samples row + sample-flow prose must be removed so no doc promises a removed feature;
the stale `samples/` mention in `app/main.py`'s `/static` mount comment is corrected.
(*Files affected* lists each.) The `/static` mount itself is generic and unchanged —
removing the directory just makes `/static/samples/*` 404, which is the intended,
tested outcome (AC6).

**Why (vs. keeping samples decoupled).** The first draft kept "Try a sample photo" as
an explicit decoupled action; the operator explicitly cut the capability ("no point —
the person will get their feedback when they use the tool after uploading their actual
picture"). Keeping a decoupled sample action would preserve behavior the operator has
decided is unwanted and would keep synthetic-gradient assets in the tree; removing it
is the smaller, honester surface. The type hint therefore has **no interaction with
samples anywhere** — the old "selecting a sample prefills the type" convenience is gone
with the feature.

### 3. Thread `photo_type` into the request

`runAnalysis(file, shotContext)` gains `shotContext.photoType`; it appends
`formData.append('photo_type', shotContext.photoType)`. Call sites are now the **two
real-upload entry paths** — `handleDrop`/`handleFileInputChange` pass
`this.state.photoType` (there is no longer any `runSelectedSample` call site).
`reset()` returns `photoType` to `'auto'` (same lifecycle as `focalKey`/`lightKey`).
This keeps the app's *local run with the user's own uploaded photos working exactly as
today* (operator O2 constraint) — the upload/drag-drop path is untouched except that it
now also carries the type hint.

### 4. Root-cause and fix the analyze→results stall (change #2)

**Leading root-cause hypothesis (to be confirmed first, not assumed).** The prior
gate finalizes on *either* the fetch settling *or* a one-shot macrotask timer
(`_minAnimationTimer` at `MIN_ANALYZE_ANIMATION_MS` = 1400ms). On a **fast** response
(arrives < 1400ms) the timer fires *last*, so the finalizing `setState` runs inside a
**macrotask** — the path finding-ledger row 33 hardened. But on the **slow** path —
a *real* Claude call with a working key takes seconds — the timer fires first and
no-ops (`pending.result` still null); the finalize is then triggered from the fetch
`.then` **promise continuation**, i.e. back on the microtask path row 33 explicitly
called unreliable ("deferred by React's scheduler under the animation load"). That is
exactly the operator's repro: *stall reproduced with a working key* ⇒ a real, slow
call ⇒ the slow path the prior fix never covered. The prior **source-level** test
asserts the gate's shape but cannot observe this timing, so it passed while the bug
shipped.

**Fix (applied after the Playwright repro confirms the cause).** Make the completion
handoff independent of promise-continuation scheduling in *all* timing cases:
- when both gate conditions hold, deliver the finalizing update on a **macrotask**
  (`setTimeout(0)`) rather than synchronously inside the `.then`, and/or wrap the
  `stage:'done'` commit in `ReactDOM.flushSync` so React commits it immediately;
- add a **bounded self-heal backstop**: while `stage==='analyzing'`, a low-frequency
  check (the existing 750ms status ticker already re-renders on that cadence) also
  calls `_tryFinalizeAnalysis()`, so a complete-but-not-yet-committed result can
  never be permanently stranded. (The ticker is a *backstop* that re-checks the gate;
  the *primary* trigger stays the macrotask, preserving row 33's "never depend on the
  ticker" invariant and its source-level assertions.)
- **why not just re-order the timer/fetch:** the failure is a commit-scheduling
  problem, not a race between the two triggers — forcing the commit (flushSync /
  macrotask) is what removes the dependence on scheduler goodwill; re-ordering alone
  leaves the microtask path in place.

**Error paths.** `runAnalysis`'s `.catch` already routes 503/429/timeout/network to
the visible inline error stage; this behavior is preserved and now covered by a real
browser test (AC8), not just source markers.

**Required outcome (the behavioral contract the tests gate on):** spinner shows until
analysis actually finishes; the moment results are ready the screen switches to
results automatically — no tab-switch, no visibility nudge, no user action; failures
exit the spinner into a visible error state.

---

## Backend (`app/schemas.py`, `app/routes/analyze.py`, `app/services/recipe.py`)

### 1. `photo_type` on the input boundary

**`app/schemas.py`:** add `PhotoTypeHint = Literal["auto", "portrait", "scenic",
"landscape"]` and a `photo_type: PhotoTypeHint = "auto"` field on `AnalyzeForm`
(which already sets `extra="forbid"`). **Why a `Literal` and not free text:** the
value reaches the Claude prompt — a free-form string is a prompt-injection sink. An
anchored enum is the same Tampering mitigation already used for `focal`/`light`, and
it is rejected by Pydantic *before* any decode/metric/Claude work.

**`app/routes/analyze.py`:** add `photo_type: str = Form("auto")` and pass it through
the existing `_validate_shot_context` (extend it to build `AnalyzeForm(focal, light,
photo_type)`), so an out-of-enum value raises the same 422 envelope. Thread
`shot_context.photo_type` into `generate_analysis(...)`.

### 2. Prompt: genre hint + built-in editing-style context

**`app/services/recipe.py`:**
- Extend `generate_analysis` and `_build_user_prompt`/`_describe_shot_context` to
  accept `photo_type` (default `"auto"`). Add `photo_type` as a **keyword parameter
  defaulted `"auto"`, positioned so `app/services/rerun.py`'s existing positional
  call `generate_analysis(metrics, focal, light, display_filename,
  timeout=RERUN_TIMEOUT_SECONDS)` is unaffected** (re-run stays out of scope; it has
  no stored `photo_type` to recover, so it correctly uses `auto`).
- `_describe_shot_context` emits `photo type <portrait|scenic portrait|landscape>`
  when not `auto`, alongside the existing focal/light phrases; `auto` omits it.
- Add a module constant `EDITING_STYLE_CONTEXT` — a compact, app-owned description of
  what each built-in vibe optimizes toward (natural = true-to-scene, gentle tone;
  high-contrast = punchy curve, deeper blacks, added vibrance; cinematic = moody,
  teal-shadow/warm-skin, crushed contrast; film·vintage = faded blacks, warm
  highlights, halation + grain) — and fold it into `SYSTEM_PROMPT`. **Why
  system-prompt, not user-prompt:** it is fixed app knowledge, identical every
  request, so it belongs in the system turn (and keeps the per-request user prompt
  the metrics-only artifact the privacy tests assert over). The enrichment adds only
  static app text — the filename/bytes privacy invariant is unchanged and re-tested.

**Why enrich at all.** The model currently gets four one-line vibe labels; giving it
the app's actual editing intent per style makes the four letters land on the styles
the UI names, which is the operator's stated goal ("so the model knows what to
optimize toward").

---

## Data / migrations

**None.** No schema change, no migration, no new stored field. `photo_type` is
request-scoped: it flows client → `/analyze` → prompt and is discarded. The `results`
table's existing `focal`/`light` columns are untouched; `photo_type` is deliberately
not added (operator: no DB change, no stored preferences), which is also why a re-run
cannot and does not carry it. No data-protection criteria are triggered (nothing new
is stored); no migration-reversibility criterion applies.

## Auth

**Unchanged.** `/analyze` remains `require_auth` + `require_user_quota`; the new field
rides the existing authenticated, throttled request. No identity, token, or
authorization surface changes.

## Logging

**Essentially unchanged.** The existing structured `/analyze` request/completion lines
remain. `photo_type` is a safe allowlisted enum (no PII), so implementation *may*
include it in the analyze log context for diagnosability; this is optional polish, not
a new observable-event surface, and needs no new redaction rule.

---

## Test strategy — `pyramid`

Most assertions are **unit** (recipe prompt construction: `photo_type` phrase +
editing-style markers + privacy invariant; schema allowlist), fewer **integration**
(the real `/analyze` route: valid `photo_type` → 200 and reaches the prompt;
out-of-enum → 422 pre-work; OpenAPI reflects the field; existing rate-limit/daily-cap
regressions stay green; the removed `/static/samples/*` now 404s), and a **few E2E**
(2–3 Playwright specs) — the classic pyramid. E2E is deliberately thin: it exists to
catch the *one* class of defect the lower tiers structurally cannot (a real-browser
runtime handoff under animation), not to re-verify logic the unit/integration tiers
already own.

**Source-level frontend test (`test_static_frontend.py`) updates.** It **drops** the
removed sample-serving tests (`test_sample_photo_is_served_*`,
`test_sample_photo_is_a_genuinely_decodable_jpeg`) and the sample-gating marker test
(`test_sample_type_selection_never_auto_runs_a_paid_analysis`), and **gains** a
positive assertion that no sample code path remains (`SAMPLES`, `selectSample`,
`runSelectedSample`, `renderSampleDropdown`, `renderSampleRunAffordance` are absent
from `app.js`) plus the type-hint-pill / no-auto-run / `photo_type`-FormData /
hardened-handoff (macrotask/flushSync + backstop) / error-path source markers.

**Test-first (per test-conventions):** implementation writes the happy-path/contract
tests named per task in `tasks.md` before the code; testing adds the adversarial layer
(out-of-enum injection payloads for `photo_type`, the delayed-response stall shape, the
error-path exit).

**The E2E lane (new for this repo — minimal honest version).** `e2e/*.spec.js`
(`@playwright/test`; plain JS, no TS build, matching the build-free ethos), config
`playwright.config.js` with a `webServer` that boots `uvicorn app.main:app`. To stay
deterministic and free of both the Firebase emulator and a paid Claude key, the specs
stub **exactly the two external boundaries**, never any of the app's own state-machine
code:
- `page.route('**/vendor/firebase-*-compat.js', …)` fulfils a tiny fake `firebase`
  global (`initializeApp`, `auth()` with a no-op `useEmulator`, a `currentUser` whose
  `getIdToken()` resolves a fake token, `onAuthStateChanged` firing the fake user,
  `GoogleAuthProvider`, `signInWithPopup`) → the app boots straight to signed-in
  `home` with no emulator;
- `page.route('**/analyze', …)` fulfils a canned 200 `AnalysisResult` **after a delay
  > `MIN_ANALYZE_ANIMATION_MS`** (~2500ms) — this is the whole point: it reproduces the
  **slow path** the prior source-level test could not, and it runs with the generative
  background animation **enabled** (do **not** set `prefers-reduced-motion`, which would
  disable the animation and mask the bug).

The specs supply the analyzed photo via the hidden file input using an **in-memory JPEG
buffer** (`setInputFiles({name:'photo.jpg', mimeType:'image/jpeg', buffer:<tiny bytes>}`)
— a stubbed real upload with **no shipped asset dependency**, since the bundled samples
are deleted (§2) and `/analyze` is stubbed so the buffer is never actually decoded.

Specs: (a) **stall regression** — provide the in-memory photo via the file input,
assert spinner → results appears within a bounded time **without any visibility
manipulation**; (b) **error path** — `/analyze` stubbed 503, assert the inline error
state; (c) **hint behavior** — selecting a type fires no `/analyze` call, and the
eventual `/analyze` request carries `photo_type`.

E2E coverage does not count toward `pytest --cov=app` (coverage is surfaced, not
gated); the AC-completeness gate is the real check.

---

## Files affected

Create:
- `e2e/analyze-handoff.spec.js` — Playwright: stall regression (slow stub, in-memory photo) + error path.
- `e2e/photo-type-hint.spec.js` — Playwright: hint never auto-runs; `photo_type` reaches `/analyze`.
- `playwright.config.js` — runner config; `webServer` boots uvicorn; chromium project; motion left on.
- `package.json` — dev-only; pins `@playwright/test` at exactly `1.61.1` (O3 resolved — see Stack notes).

Delete:
- `app/static/samples/portrait.jpg`, `app/static/samples/scenic.jpg`, `app/static/samples/landscape.jpg` — remove the now-unreachable bundled sample assets (UI entry point removed per O1; deleted rather than served-but-dead — see Frontend §2).

Modify:
- `app/schemas.py` — `PhotoTypeHint` enum + `AnalyzeForm.photo_type`.
- `app/routes/analyze.py` — accept + validate `photo_type` `Form`; thread into `generate_analysis`.
- `app/services/recipe.py` — `photo_type` in prompt; `EDITING_STYLE_CONTEXT` in `SYSTEM_PROMPT`; `generate_analysis` param.
- `app/static/app.js` — `state.photoType` + new `[Type ▾]` shot-detail pill + **removal of the entire sample capability** (`SAMPLES`, `selectSample`, `runSelectedSample`, `renderSampleDropdown`, `renderSampleRunAffordance`, `curSample`, `sampleKey` + the "or"/sample UI) + `photo_type` in FormData + completion-handoff hardening.
- `app/main.py` — correct the stale `samples/` reference in the `/static` mount comment (directory no longer populated; the generic mount is otherwise unchanged).
- `tests/test_schemas.py` — `AnalyzeForm.photo_type` allowlist (valid + out-of-enum).
- `tests/test_recipe.py` — `photo_type` phrase in user prompt; editing-style markers in system prompt; privacy invariant preserved.
- `tests/integration/test_analyze.py` — `photo_type` valid→200 & reaches prompt; out-of-enum→422; existing cases unchanged.
- `tests/integration/test_openapi_schema.py` — served schema includes `photo_type` (DAST-readiness: schema matches implemented route).
- `tests/integration/test_static_frontend.py` — remove the sample-serving + sample-gating tests; assert no sample code path remains and `/static/samples/portrait.jpg` → 404; add source markers (type-hint pill; no-auto-run; `photo_type` FormData; hardened handoff macrotask/flushSync + backstop; error path).
- `Makefile` — add `e2e` target (`npx playwright test`).
- `README.md` — **remove the "Try a sample photo works out of the box" samples paragraph**; document the type-hint behavior and the `make e2e` lane (incl. `npx playwright install chromium`); the local upload/run path is unchanged (O2 constraint).
- `CLAUDE.md` — Stack "How to run/build/test" gains the E2E lane; Frontend-design-source note records the operator's intentional deviation (type hint as a separate pill; **sample capability removed**).
- `app/static/README.md` — **remove the samples row + sample-flow prose**; document the `[Type ▾]` pill.
- `app/services/README.md`, `app/routes/README.md` — touched-directory doc updates.

## Open questions

All three are **RESOLVED** at the plan checkpoint (operator, 2026-07-22 —
`.pipeline/interventions.md`); recorded here for traceability, no longer open.

- **O1 — hint/sample UI shape — RESOLVED (separate controls; sample capability
  removed).** The operator chose the recommended **separate-controls** variant — the
  `[Type ▾]` pill in the shot-detail row next to `[Focal ▾] [Light ▾]` — **and**
  directed removing the "Try a sample photo" capability entirely ("no point — the
  person will get their feedback when they use the tool after uploading their actual
  picture"). Consequences applied throughout this plan: no sample dropdown/CTA/loading
  path in the UI, the `SAMPLES` code path and the three bundled JPEG assets deleted
  (Frontend §2), and the type hint has no interaction with samples anywhere. The
  first-draft Alt A (composed) and Alt B (samples behind a link) are moot (nothing to
  compose with). Idle box after this change:

  ```
        (●)  Drag your RAW file here
     [ Type ▾ ]  [ Focal ▾ ]  [ Light ▾ ]
     NEF · CR3 · ARW · DNG — nothing leaves your device
  ```
- **O2 — Playwright in CI? — RESOLVED (ship the lane now; CI wiring deferred as an
  opt-in follow-up, per the plan's recommended default).** The lane runs locally /
  pre-merge via `make e2e`; wiring it into the `.github/workflows` merge gate (needs
  Node + `npx playwright install chromium` browser binaries in the runner) is a
  follow-up the operator opts into, so this feature does not silently add browser
  binaries to the merge gate. **Operator constraint preserved verbatim:** local run
  with the user's own uploaded photos must keep working exactly as today — inherently
  satisfied, since sample removal touches only the sample path; the file-input /
  drag-drop upload path is unchanged (Frontend §3).
- **O3 — `@playwright/test` version — RESOLVED: pin exactly `1.61.1`** (audit-verified,
  cooldown-satisfying). Recorded in *Stack notes* and `package.json` so implementation
  does not re-decide it. Same exact-`==` determinism convention as the `Makefile`
  firebase-tools pin.

## Acceptance-criteria trace (feature ACs → plan sections; done-definition → gates)

Feature ACs (see `.pipeline/acceptance.md`, AC1–AC10) map 1:1 to the sections above:
AC1/AC5 → *Frontend §1 & §3*; **AC6 (sample-capability removal) → *Frontend §2***;
AC2/AC10 → *Backend §1* + existing middleware; AC3/AC4 → *Backend §2*; AC7/AC8 →
*Frontend §4*; AC9 → *Test strategy (E2E lane)*.

CLAUDE.md "What done means" (standing gates, not feature ACs): *smoke check* → `/health`
unchanged, unaffected; *security report clean* → threat model below + `photo_type`
validation contract; *tests ≥ 80% coverage* → the unit/integration tiers above (E2E is
additive); *docs updated* → the README/CLAUDE.md/directory-README edits in *Files
affected* (incl. removing every sample promise); *PR description* → documentation stage.

---

## Threat Model

STRIDE, scoped to this feature's delta: a new prompt-bound input field (`photo_type`),
a prompt enrichment, a frontend completion-handoff change, the removal of the
sample-photo path, and a new dev/test lane. No new endpoint, no new datastore, no new
outbound integration, no `infra/` — so the cloud attack surface is **n/a** (this is a
localhost, no-cloud app).

### Assets and trust boundaries

**Assets:** the Anthropic API key (backend-only, never in the browser/logs — the app's
single highest risk per the project brief); the `/analyze` endpoint (a *paid* Claude
call); the prompt inputs (`photo_type`, `focal`, `light`) and the fixed
`EDITING_STYLE_CONTEXT`; the returned `AnalysisResult`; the frontend analysis-completion
state; the new `@playwright/test` dev dependency.

**Trust boundaries crossed:** browser ↔ FastAPI (`POST /analyze`, authenticated);
FastAPI ↔ Anthropic API (outbound, key-bearing); browser ↔ Firebase Auth
(token mint). The new field and the prompt enrichment live entirely on the
browser↔FastAPI↔Anthropic path.

### ASVS Compliance

**Triggered chapters:** **V2** Validation & Business Logic (the `photo_type` allowlist —
the feature's primary new control), **V6** Authentication (unauth `/analyze` denial,
unchanged), **V4/V2.4** API & Anti-automation (the cost/DoS throttles, unchanged),
**V16** Security Logging & Error Handling (safe error envelope + no-secret logging,
unchanged), **V14/V13** Data Protection & Config (key never reaches the browser/logs,
unchanged). `n/a` this feature: V5 File Handling (no new upload path — the file
boundary is unchanged), V7/V9/V10 Session/Tokens/OAuth (no session/token surface change),
V8 Authorization (no per-object authz change), V11/V12 Crypto/Comms (no new secret or
transport), V17 (n/a).

**In-scope L3 items:** none. This is a localhost portfolio/simulation app with no real
data subjects and no regulated data (per the project's scope-reset); L1/L2 on the
triggered chapters are the bar.

**Waivers:** none required — no triggered L1/L2 code/config item is unmet by this change
(the feature extends existing, already-met controls).

### STRIDE table

| Category | Asset / Boundary | Attack vector | Severity | Mitigation (mechanism + file) | ASVS req(s) |
|---|---|---|---|---|---|
| **Tampering** | `photo_type` → Claude prompt (browser↔server) | Prompt injection / instruction-smuggling via a free-form type field reaching the model | **Medium** | `photo_type: PhotoTypeHint` = `Literal["auto","portrait","scenic","landscape"]` on `AnalyzeForm` (`extra="forbid"`) in **`app/schemas.py`**; `_validate_shot_context` raises a 422 envelope on any out-of-enum value in **`app/routes/analyze.py`** — the value is an anchored allowlist member *before* it can reach `recipe._describe_shot_context`. Enabling condition: validation runs pre-decode/pre-Claude (same order as `focal`/`light`), so a rejected value costs no paid work. | V2 (2.2.1 positive/allowlist input validation); V1 (encoding of values into a sink) |
| **Tampering** | `focal`/`light` (regression) | Same injection vector via the pre-existing hints | **Medium** | Unchanged `Literal` allowlists in `AnalyzeForm`; regression asserted by existing `test_analyze.py` 422 cases (incl. a `'; DROP TABLE` payload for `light`). | V2 (2.2.1) |
| **Spoofing** | `/analyze` (browser↔server) | Unauthenticated caller triggering a paid Claude call | **Medium** | Unchanged `Depends(require_auth)` in **`app/routes/analyze.py`**; the new field does not alter the guard. Enabling condition: token verified once per request (FastAPI dep-cache). Regression: `test_analyze.py::test_analyze_without_auth_header_returns_401`. | V6 (6.2.1); V2 |
| **Denial of Service / cost** | `/analyze` paid Claude call | Flood / runaway spend; the new field adds no new endpoint or bypass | **Medium** | Unchanged three-layer control: Tier-1 IP-keyed edge throttle (**`app/middleware.py`** `EdgeThrottleMiddleware`, `_is_throttled_path` covers `/analyze` exact + `/rerun` regex), Tier-2 per-**uid** throttle (`require_user_quota`, post-auth so it keys on the principal, not the IP), and the fail-closed daily global cap (**`app/services/budget.py`** `reserve_daily_call`, reserved inside the sole SDK facade so every paid path counts). Enabling condition (single direct process, no LB): the in-process counter is exact; a future LB must move to a shared store + trusted forwarded-IP. | V2.4 (anti-automation / rate limiting); V4 (API) |
| **Denial of Service** | Frontend completion handoff | A completed analysis never surfaces → user-perceived hang (the bug being fixed); or a dead-but-accepting socket hangs forever | **Medium** | Completion hardening in **`app/static/app.js`**: finalize delivered on a macrotask + `ReactDOM.flushSync` commit, plus the bounded self-heal backstop, so the handoff never depends on promise-continuation scheduling under animation load; existing `fetchWithTimeout` `AbortController` deadline (120s analyze / 30s api) still bounds a dead socket. Verified by the real-browser slow-path spec (AC7) + the abort spec/markers (AC8). | V16 (resilience); V4 |
| **Information Disclosure** | Prompt content / error envelope | Leaking the filename, image bytes, the API key, or internal detail via the enriched prompt or an error | **Low** | Privacy invariant preserved: `EDITING_STYLE_CONTEXT` is fixed app text; only derived numbers + allowlisted enums enter the prompt — re-asserted by `test_recipe.py` (filename/bytes absent from system+user prompt). Errors go through the single envelope facade (**`app/errors.py`**), never a stack/secret. Key read only via `app/config/secrets.py`, backend-only, redacted in logs. | V14; V16 (16.5.1/16.5.3 safe errors); V13 |
| **Repudiation** | `/analyze` action | No record of who ran an analysis | **Low** | Unchanged structured request/completion log (`app/middleware.py` `RequestContextMiddleware`, request_id + trace_id + uid via the logging facade); `photo_type` (safe enum) optionally added to the context. | V16 (16.2) |
| **Tampering (supply chain)** | `@playwright/test` dev dep | A malicious/typo-squatted or drifting test dependency | **Low** | Exact-pin `1.61.1` in `package.json` (audit-verified, ≥ 30d old `dependency-audit-policy` cooldown); **dev/test-only, never shipped** to the served app; subject to the plan-audit registry reality-check (O3). | V13 (dependency config); (dependency-audit-policy) |
| **Elevation of Privilege** | — | — | — | **n/a** — no roles, no per-object authorization, no privileged action added by this feature. | — |

**Severity rubric applied:** the two prompt-injection rows are **Medium** — the input
is constrained to a 4-value enum (low residual likelihood) but the sink is an LLM, so a
lapse in the allowlist would matter; the DoS/cost rows are **Medium** because the asset
is a paid call even though the controls already exist; disclosure/repudiation are **Low**
(invariants preserved, no new stored/logged sensitive data). The sample-path removal
*reduces* attack surface (one fewer client-side asset fetch) and introduces no new
threat.

### Validation contract per boundary input (`POST /analyze` — the one input surface touched)

| Input | Type | Bound / allowlist | Sink it protects | Contract location |
|---|---|---|---|---|
| `photo_type` (NEW) | str form field | Anchored allowlist `Literal["auto","portrait","scenic","landscape"]`; out-of-enum → 422 pre-work | Claude prompt (`recipe._describe_shot_context`) | `app/schemas.py::AnalyzeForm.photo_type` |
| `focal` (existing) | str form field | `Literal["auto","16","24","35","50","85","135","200"]`; 422 on miss | Claude prompt | `app/schemas.py::AnalyzeForm.focal` |
| `light` (existing) | str form field | `Literal["auto","front","side","back","shade"]`; 422 on miss | Claude prompt | `app/schemas.py::AnalyzeForm.light` |
| `file` (existing) | multipart upload | Byte-size cap (`MAX_UPLOAD_BYTES`) + pixel cap + format allowlist + filename sanitize | decode / blob path; response echo | `app/services/decode.py` |
| query params (NO-PARAMS) | — | `/analyze` declares none; any present → 422 | n/a (rejects stray `?owner_uid=` etc.) | `app/routes/analyze.py::_reject_unknown_query_params` |

### Accepted risks / out of scope

- **Re-run carries no `photo_type`.** By design (no DB change), a re-run of a stored
  photo uses `photo_type=auto`. Accepted: re-run genre-hinting is out of scope.
- **No backend progress events.** The 6 analysis steps remain cosmetic; a stalled
  *backend* (as opposed to a stalled frontend handoff) is surfaced only via the fetch
  timeout, not a progress stream. Accepted per operator (SSE cut).
- **In-process rate limiters.** Exact only for the single-process localhost deployment;
  a multi-instance deploy would need a shared store. Accepted (localhost app).
- **E2E stubs auth + `/analyze`.** The browser lane does not exercise the real Firebase
  emulator or a real Claude call; those remain covered by the integration tier and
  manual/live testing. Accepted — the lane's job is the runtime handoff, and it stubs
  only the two external boundaries, not app code.
- **Sample photos removed.** The bundled-sample capability is deleted (operator O1); a
  user analyzes their own uploaded photo. Accepted — not a risk, an intentional scope cut.

### Threat-model diagram (Mermaid DFD)

```mermaid
flowchart TD
    User[User / Browser]
    subgraph client [Trust boundary: browser SPA]
        AppJS(app.js state machine + completion handoff)
        FBSDK(Firebase Auth SDK)
    end
    subgraph server [Trust boundary: FastAPI process localhost]
        Edge(Tier-1 IP throttle + auth + Tier-2 uid throttle)
        Analyze(POST /analyze handler)
        Validate(AnalyzeForm allowlist validation)
        Recipe(recipe.py prompt build + EDITING_STYLE_CONTEXT)
        Budget[(daily-cap counter)]
        Secrets[(ANTHROPIC_API_KEY via secrets facade)]
    end
    Anthropic[Anthropic API - paid]
    Firebase[Firebase Auth emulator]

    User -->|drop/upload + photo_type hint| AppJS
    AppJS -->|getIdToken| FBSDK
    FBSDK -->|mint token| Firebase
    AppJS -->|"POST /analyze multipart: file + focal/light/photo_type + Bearer"| Edge
    Edge -->|authenticated, throttled| Analyze
    Analyze --> Validate
    Validate -->|"allowlisted enums only ⚠ Tampering"| Recipe
    Analyze -->|reserve| Budget
    Recipe -->|read key| Secrets
    Recipe -->|"metrics + hints, no bytes/filename"| Anthropic
    Anthropic -->|four-vibe recipe| Recipe
    Analyze -->|"AnalysisResult 200 / safe error envelope"| AppJS
    AppJS -->|"auto-advance to results ⚠ DoS: was stalling"| User
```

### Copy-paste visualization prompt

```text
Render a threat model as an OWASP Threat Dragon diagram.

ASSETS:
- Anthropic API key (backend-only; never in browser or logs; highest risk in this app)
- POST /analyze endpoint (triggers a PAID Claude call)
- Prompt inputs: photo_type, focal, light (allowlisted enums) + fixed EDITING_STYLE_CONTEXT text
- Returned AnalysisResult (four-vibe letter)
- Frontend analysis-completion state (the analyze->results handoff)
- @playwright/test dev dependency (test-only, not shipped)

TRUST BOUNDARIES:
- Browser SPA (app.js state machine, Firebase Auth SDK)
- FastAPI process (localhost): edge throttle + auth + Tier-2 throttle, /analyze handler,
  AnalyzeForm validation, recipe.py prompt builder, daily-cap counter, secrets facade
- Anthropic API (external, paid)
- Firebase Auth emulator (token mint)

STRIDE THREATS (threat | vector | severity | mitigation + concrete mechanism):
1. Tampering | prompt injection via a free-form photo_type reaching the LLM | Medium |
   photo_type = Literal["auto","portrait","scenic","landscape"] on AnalyzeForm (extra="forbid")
   in app/schemas.py; _validate_shot_context raises 422 pre-decode/pre-Claude in app/routes/analyze.py.
2. Tampering | same injection via existing focal/light hints | Medium | unchanged Literal
   allowlists in AnalyzeForm; regression tests feed a "'; DROP TABLE" payload and assert 422.
3. Spoofing | unauthenticated caller triggering a paid Claude call | Medium | Depends(require_auth)
   in app/routes/analyze.py, unchanged; token verified once/request; 401 regression test.
4. Denial of Service / cost | flood or runaway spend on the paid call | Medium | Tier-1 IP throttle
   (EdgeThrottleMiddleware, app/middleware.py), Tier-2 per-uid throttle (require_user_quota, post-auth),
   fail-closed daily global cap (budget.reserve_daily_call in the sole SDK facade); exact in-process
   counters (single process, no load balancer).
5. Denial of Service | a completed analysis never surfaces (frontend handoff hang) or a dead socket
   hangs forever | Medium | completion finalize delivered on a macrotask + ReactDOM.flushSync + bounded
   self-heal backstop in app/static/app.js (independent of promise-continuation scheduling under
   animation load); fetchWithTimeout AbortController deadline (120s analyze / 30s api). Verified by a
   real-browser Playwright spec with /analyze stubbed to respond after >1400ms, animation enabled.
6. Information Disclosure | leaking filename / image bytes / API key / internals via prompt or error |
   Low | only derived numbers + allowlisted enums enter the prompt (EDITING_STYLE_CONTEXT is fixed app
   text); privacy invariant re-tested in test_recipe.py; single error-envelope facade (app/errors.py);
   key read only via app/config/secrets.py, backend-only, redacted in logs.
7. Repudiation | no record of who ran an analysis | Low | structured request/completion log with
   request_id + trace_id + uid (RequestContextMiddleware, app/middleware.py).
8. Tampering (supply chain) | malicious/drifting test dependency | Low | @playwright/test exact-pinned
   at 1.61.1 in package.json (audit-verified, >=30 days old), dev/test-only, subject to plan-audit registry check.

Render this as an OWASP Threat Dragon diagram. Output either (a) valid Threat Dragon JSON
importable at app.threatdragon.com, or (b) a labeled data flow diagram with trust boundaries
if JSON is not feasible. No additional context is available beyond what is in this prompt.
```

---

## Stack notes

- **Backend language — Python (default): endorsed.** Extends the existing FastAPI app;
  no reason to deviate.
- **Frontend — build-free React UMD (project default): endorsed.** The new type-hint
  pill, the sample-capability removal, and the handoff fix stay within the vendored,
  no-build `app/static/app.js`. No Node build step is introduced for the *shipped* app.
- **E2E runner — `@playwright/test` `== 1.61.1` (NEW dev dependency): recommended,
  pinned (O3 resolved).** The operator brief names Playwright and the host has it. This
  is the repo's first Node/browser test lane. It is **dev/test-only** (a `package.json`
  `devDependencies` entry), never bundled into the served app, and does not touch the
  Python runtime dependency set (`pyproject.toml`). **Exact-pinned at `1.61.1`**
  (audit-verified, cooldown-satisfying) per the operator's O3 decision and the repo's
  same exact-`==` determinism convention as the `Makefile` firebase-tools pin —
  implementation must not re-resolve it. CI wiring is deferred as an opt-in follow-up
  (O2). No alternative browser-test tool is proposed — Playwright is the operator's
  stated tool and is already available.
- **Local run with the user's own uploaded photos — preserved (O2 constraint).** The
  sample-capability removal touches only the sample path; the file-input / drag-drop
  upload flow (and the `make auth` + `uvicorn` local run in `README.md`) is unchanged,
  so a user cloning the repo still uploads their own photo and gets a result exactly as
  today — only the "try a sample" shortcut is gone.
- **Cloud / IaC / DB / migrations / auth / observability — unchanged.** This feature
  provisions nothing, stores nothing new, and changes no auth or logging backend; all
  existing CLAUDE.md stack choices stand.
- **Design source — reference-only this run (no `design-approved` marker).** The
  operator intentionally overrides the design's original "sample-select auto-starts
  analysis" behavior — here, by **removing the sample capability entirely** (O1) and
  adding the type hint as a separate CMP-7 pill. I reuse the design's visual vocabulary
  but redefine/remove the dropdown behavior per the brief; recorded here and in
  CLAUDE.md rather than re-normalizing the spec.

## Revision notes

Single operator-answer revision pass at the plan checkpoint (2026-07-22 —
`.pipeline/interventions.md`), applying decisions on Open questions O1–O3. Changes,
by decision:

**O1 — separate-controls variant + "Try a sample photo" REMOVED entirely (scope
change).**
- *Summary / Scope / Context:* rewrote the sample sentences — the sample capability
  no longer "survives as an explicit action"; it is deleted. Scope "in scope" now
  lists *removal of the sample capability* and drops "sample/hint decoupling"; the
  feature-2 context bullet is annotated as removed-by-this-feature.
- *Frontend §1:* reframed from "repurpose the dropdown" to "add a new `[Type ▾]`
  shot-detail pill" (the separate control), and marked O1 resolved (removed the
  design-fork / Alt-A / Alt-B hedging, since there is nothing left to compose with).
- *Frontend §2:* fully rewritten from "keep samples as a decoupled action" to
  "**remove the sample capability entirely**" — enumerates every `app.js` symbol to
  delete (`SAMPLES`, `selectSample`, `runSelectedSample`, `renderSampleDropdown`,
  `renderSampleRunAffordance`, `curSample`, `sampleKey` + the "or"/sample UI),
  states the new `'auto'` = "no hint" semantics (no sample to inherit from), and
  **decides to delete the three bundled sample JPEGs** (call + rationale: unreachable
  dead assets; keeps the served surface honest; E2E no longer needs them). The type
  hint has no interaction with samples anywhere (the old sample→type prefill is gone).
- *Frontend §3:* call sites reduced to the two real-upload paths
  (`handleDrop`/`handleFileInputChange`); removed the `runSelectedSample` call site.
- *Files affected:* added a **Delete** subsection (the three sample JPEGs); updated the
  `app.js` reason to include the removal; added `app/main.py` (stale `samples/` mount
  comment); rewrote the `test_static_frontend.py`, `README.md`, `app/static/README.md`,
  and `CLAUDE.md` reasons to require dropping every sample promise/test and asserting
  the removal.
- *Test strategy:* the E2E specs now supply the analyzed photo via an **in-memory JPEG
  buffer** (no shipped asset), since the samples are deleted and `/analyze` is stubbed;
  added the source-level `test_static_frontend.py` change (drop sample-serving +
  sample-gating tests; assert no sample code path + `/static/samples/*` 404).
- *Acceptance:* **AC6 repurposed in place** (not renumbered — `criteria_total` stays
  10) from "sample remains as decoupled action" to "**sample capability is fully
  removed**" (no sample UI/code/assets; `/static/samples/*` → 404); **AC5** narrowed
  from "three entry paths (incl. sample run)" to the **two** real-upload paths. See
  `.pipeline/acceptance.md`.
- *tasks.md:* **T2** slice/expected-files rewritten — adds the `[Type ▾]` pill AND
  removes the sample capability (incl. deleting the three JPEGs and `app/main.py`
  comment; dropping the sample tests). AC-coverage union unchanged (T2 still advances
  {AC1, AC5, AC6}), still covers AC1–AC10.

**O2 — Playwright/CI per recommended default; preserve local upload.** Marked O2
resolved: ship the lane + `make e2e` now, CI wiring deferred as an opt-in follow-up.
Added a *Stack notes* bullet and a note in Frontend §3 recording the operator's
verbatim constraint (local run with the user's own uploaded photos works exactly as
today — inherently satisfied, upload path untouched).

**O3 — pin `@playwright/test` at exactly `1.61.1`.** Recorded the exact pin in *Stack
notes*, the O3 resolution, the *Files affected* `package.json` reason, and the
supply-chain STRIDE row + copy-paste prompt (previously "newest stable ≥ 30d,
resolved by implementation"). Implementation must not re-resolve the version.

No other section restructured; the stall-fix half (Frontend §4, its ACs AC7/AC8/AC9,
tasks T3/T4) is unchanged except that the E2E photo source moved off the deleted
sample assets to an in-memory buffer.
