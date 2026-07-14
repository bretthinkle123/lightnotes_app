---
feature: "Feature 1 — core flow + UI (LightNotes)"
test_strategy: pyramid
design_spec: ".pipeline/design-spec.md (approved; marker .pipeline/design-approved current)"
reference_repo: "github.com/bretthinkle123/photography-editor-guide — NOT retrievable from this environment (no WebFetch/clone; not surfaced by WebSearch, likely private). Metric set designed from the standard proven methods it implements; reconcile at implementation — see Open Questions Q1."
---

# Plan — Feature 1: core flow + UI (LightNotes)

## Summary

LightNotes takes a photo (JPEG/PNG or RAW: NEF/CR3/ARW/DNG), computes four **objective
metrics locally** (exposure, contrast, white balance, sharpness), sends only those derived
numbers plus optional shot context to **Claude (`claude-opus-4-8`)**, and gets back a
friendly Lightroom editing recipe written as a letter from a patient teacher — rendered in
the single-page UI from `design/`, with four "vibe" re-voicings of the same analysis. The
core approach: a **FastAPI backend** (`POST /analyze`, `GET /health`) that does one metrics
pass and **one Claude call returning all four vibes** as a structured object, and a
**build-free static frontend** served by the app that ports the approved design 1:1 —
including the non-regressable animated aperture-lens background — with the letter and the
clipboard text derived from that one backend object so they cannot drift.

Two decisions shape everything and are justified inline below: (1) **one Claude call, not
four** — the four vibes come from a single structured response so they stay coherent
re-voicings of one analysis, and the metric context is paid for once; (2) **only the
computed metrics leave the device, never the image bytes** — Claude writes the letter from
numbers, matching the design's metrics→letter model and strengthening the "nothing leaves
your device" ethos. There is **no persistence, no auth, no cloud infra** in Feature 1
(confirmed explicitly below), which keeps the threat surface to the upload boundary and the
outbound Claude call.

## Frontend

**Fidelity contract.** `.pipeline/design-spec.md` is approved and current (marker verified by
the orchestrator), so it is authoritative visual intent, and `design/README.md` +
`design/Lightnotes App.dc.html` are the authoritative build spec/geometry. The frontend
**replicates them 1:1**; inherited visual/UX/layout/token/copy decisions are settled input,
not re-opened. What I design below is only what the design is *silent* on (§1/§2/§5/§6 open
items) and the mock→real-backend adaptations — each flagged.

### Runtime & build decision (what / why / how)

**Chosen: a static bundle served by FastAPI — React via vendored UMD, authored in
`React.createElement` (no JSX, no build step).** `index.html` (the `<helmet>`: Google-Fonts
`<link>`s + `@keyframes` + body reset) and `app.js` (the logic) are plain static files
served from `app/static/`; `react`/`react-dom` are vendored production UMD files served
locally (pinned react/react-dom **18.3.1** — see Stack notes; React 19 dropped official UMD).

- **Why over a Vite/JSX build (the realistic alternative):** the one artifact we must **not
  regress** is the generative background (`bgCfg`/`bladeT`/`fireIris`/parallax/drift-sync),
  and the README marks its constraints as do-not-regress. That code is written against
  `React.createElement` + `ref` callbacks + the `layers`/`irisReg` registries and the
  stashed-`offset` re-render seam. Keeping a React runtime lets it **copy over verbatim**,
  touching the fewest lines of exactly the code that is easiest to break. A Vite build would
  also add a Node toolchain and a build artifact to a **Python-only CI** (`pipeline-ci.yml`
  runs `python -c "import app.main"` + `pytest --cov=app`; there is no JS lane), for a
  personal-use app — operational cost without a parity win. Vendored UMD keeps CI clean,
  keeps the app "served by the app," and is offline-friendly (fits the privacy ethos).
- **Why over a full vanilla-DOM rewrite:** vanilla would mean re-authoring the background's
  element construction line-by-line — higher regression risk on the non-regressable part.
- **Tradeoff accepted:** the *template* portion (nav/hero/drop-box/dropdowns/letter card) is
  hand-translated from the inline-styled DC markup into `createElement` trees instead of JSX
  — more verbose, but mechanical (`style="…"`→ style object, `sc-if`→`&&`, `sc-for`→`.map`,
  `{{hole}}`→ a `render()` value). This verbosity is in the *template*, not the background.
- **Rejected middle option:** Babel-standalone in-browser (JSX with no build) — a heavy
  third-party runtime that transpiles on every load; not worth it. See Open Question Q2.

### Screens & state machine (port verbatim — SCREEN-1/2/3, §1)

Port the `idle → analyzing → done` state machine and the persistent shell (sticky nav +
fixed background + pinned footer) exactly. `stage`, `sampleKey`(→ now an in-memory
`result`), `focalKey`/`lightKey`, `vibe`, `openMenu`, `copied`, `signIdx` state fields carry
over. The dev-only `screen`/`sample`/`motion`/`grain` tweak props are omitted (dev preview
overrides, safe to drop per the porting notes) except `motion`/`grain` which we keep wired to
`prefers-reduced-motion` (below).

### Components (port verbatim — CMP-1…CMP-15, §2)

All 15 components port 1:1 with their tokens, geometry, hover behavior (`style-hover`→
`:focus-visible`/`:hover` rules), and copy. The vibe tabs (CMP-12), letter card (CMP-13),
section markers (CMP-14), and dropdowns (CMP-7/8) are unchanged in structure; only their
*data source* changes from `SAMPLES` mock to the backend response.

### Letter ⇄ clipboard single-source contract (structural intent — must preserve)

One in-memory `result` object (the backend `AnalysisResult`) drives both renders:
`renderLetter(result, vibe)` produces the card and `recipeText(result, vibe)` produces the
clipboard string — **both read the same `result.vibes[vibe].sections` segment arrays**, so
they cannot drift (a verbatim port of the design's `recipeText()` deriving from the same
data the letter renders). The `{t:text}`/`{c:chip}` segment shape is preserved end-to-end
(the backend returns segments in exactly that shape — see Backend).

### Client-side data banks kept from the design (not backend concerns)

`VIBES`, `FOCALS`, `LIGHTS`, `SIGNOFFS` stay in the frontend verbatim — they are UI content,
not analysis. The **shot-notes line** (built from the picked `FOCALS`/`LIGHTS` `note`
sentences) and the **sign-off** (random-per-load, re-rolled to a different entry after each
analysis) are composed client-side exactly as in the design. The header chip's
`shotMeta` (`focalLabel · lightShort`) is likewise client-side from the picks. This keeps
the backend surface minimal and the design's Auto-inherit UX intact.

### Open items I must design (design-spec §1/§2/§5/§6 gaps)

1. **Real file-input path (§1 seam).** Add the drag/drop + hidden `<input type=file>` wiring
   the design leaves unbuilt: clicking the drop box opens the picker; `dragover`/`dragenter`
   tints the box (border→`#1f1e1c`, bg→translucent white) and `dragleave`/`drop` clears it;
   on file selected/dropped, do a cheap client-side pre-check (extension in
   `NEF/CR3/ARW/DNG/JPG/JPEG/PNG`, size hint) then POST to `/analyze` and enter `analyzing`.
   *Why:* the README names this exact seam; it is the only structural addition to reach the
   real analyzer for user files.
2. **ANALYZING is driven by the request, not a fixed timer (mock→real adaptation, flagged).**
   The design's `~5 s` timer is fake. Replace it: the spinner + cycling `STATUS` feed loop
   (via modulo, as today) **while the `/analyze` promise is in flight**, and completion is
   driven by the response resolving (then reset vibe → Natural, re-roll sign-off,
   smooth-scroll to top). This is the single behavioral departure from the mock and is
   flagged as an intended adaptation, not a redesign.
3. **Error / failure state (§1 open item).** On any `/analyze` failure (unsupported/corrupt
   file, missing-key `503`, rate-limit `429`, network), the drop box transitions from the
   spinner to an **inline error state** styled with the design tokens: reuse the record-mark
   ring as an error glyph, show the envelope's safe `error.message` (never internals), and a
   secondary outlined "Try another photo" button (`reset` → idle). No crash, no console-only
   failure. This is the **missing-API-key UI** (§5) too: the `503 analysis_unavailable`
   envelope renders here with a calm "Analysis isn't set up right now." message.
4. **Disabled states (§2 open item).** During `analyzing` the drop box shows only the spinner
   — the upload/dropdown/sample controls are not rendered/inert (the design already guards
   `analyze()` to fire only from idle; keep it). The Copy button keeps its 1.8 s "Copied ✓".
5. **Focus / keyboard states (§2 open item).** Add visible `:focus-visible` outlines (2 px
   ink ring) on every interactive element (buttons, dropdown triggers, menu rows, tabs) —
   the design has hover only. Dropdowns close on **Escape** in addition to click-away; menu
   rows are focusable. *Why:* accessibility floor for a web build; the design is silent here.
6. **`prefers-reduced-motion` (§5 open item).** When `(prefers-reduced-motion: reduce)`,
   disable ambient drift, random re-aperture, film grain, scroll parallax, and the `kfUp`
   entrance; render lenses static at rest aperture and swap the rotating spinner for a
   non-spinning "Analyzing…" state. *Why:* the design ships a `motion` tweak but never wires
   the OS preference; we honor it and go slightly beyond the tweak (pausing parallax too).

### Sample-photo flow (real path — §7 "structural", AC below)

Three sample images (portrait / scenic portrait / landscape) are **bundled as static assets**
under `app/static/samples/`. Picking a sample makes the frontend `fetch` the bundled image as
a Blob and **POST it to `/analyze` through the identical code path a user upload takes** — so
samples exercise the *real* analyzer, not a mock. The frontend pre-sets sensible shot context
per sample (portrait→`85`/`side`, scenic→`35`/`back`, landscape→`24`/`front`, matching the
design's `SAMPLES` focal/light) so Claude leans toward the right genre. The header
`file`/`date` come from the real response (echoed sanitized filename + server date), replacing
the mock `DSC_*.NEF`/`8 Jul 2026` placeholders.

### Web idioms preserved 1:1 (§6)

Generative aperture-lens background (verbatim, all constraints in the Threat/README notes),
inline-style-on-every-element rule, web-font loading (`preconnect` + `display=swap`; a
`system-ui`/monospace fallback is declared inline), direct-DOM scroll parallax, absolutely
positioned dropdown menus + single-open + document click-away, and `navigator.clipboard`
write inside a `try/catch` (graceful no-crash if unavailable).

## Backend

Python 3.12 / FastAPI, package `app`, entrypoint `app.main` (matches the CI + smoke
contract). Two routes.

### `GET /health`

Returns `200 {"status":"ok"}` with **no dependency on `ANTHROPIC_API_KEY`** and no call to
the secrets facade or Claude — it is the smoke-check target (`http://localhost:8000/health`)
and must be answerable with the key unset. No params (see the no-params contract in the
Threat Model). *Why a single health route (not readiness/liveness split):* the app runs as a
direct process with no load balancer (see Stack notes), so the containerization skill's
readiness/liveness split earns nothing here — documented decision.

### `POST /analyze` (multipart/form-data)

Fields: `file` (the image, required), `focal` (optional, allowlisted), `light` (optional,
allowlisted). Flow:

1. **Validate inputs** (contracts in the Threat Model): size cap, decode-validate, sanitize
   filename, enum-validate `focal`/`light`. Reject unknown query params.
2. **Resolve the API key up front** via the secrets facade; if absent → raise the domain
   `AnalysisUnavailable` error → mapped to a **structured `503` envelope** (not a crash).
   *Why fail-fast here:* avoids decoding/metric work we can't complete, and gives AC5 a clean
   deterministic path. (Metrics don't need the key, but there is no value in producing them
   when the letter can't be written.)
3. **Decode** the image (`app/services/decode.py`): RAW via **`rawpy`** (LibRaw bindings,
   handles NEF/CR3/ARW/DNG), JPEG/PNG via **Pillow**; downscale to ≤1024 px long edge; guard
   `Image.MAX_IMAGE_PIXELS`. Corrupt/unsupported → structured `415/422` envelope.
4. **Compute metrics once** (`app/services/metrics.py`, ported set below).
5. **One Claude call** (`app/services/recipe.py` → `app/services/anthropic_client.py`):
   build a text prompt from the metrics + shot context, request a **structured response with
   all four vibes**, parse into `AnalysisResult`.
6. Return `AnalysisResult` JSON.

### Metric set (ported — `app/services/metrics.py`)

Computed on a luma array `L = 0.2126·R + 0.7152·G + 0.0722·B` over the downscaled
display-referred RGB (rawpy `postprocess()` default for RAW; `Image.convert("RGB")` for
JPEG/PNG). These are the standard, proven focus/tone measures the reference implements:

- **Exposure** — `mean_luma` (0–1); `ev_offset = log2(target / mean_luma_255)` with
  `target ≈ 118` (18 % gray, sRGB-encoded) → suggested exposure stops; `clipped_highlights_pct`
  (L ≥ 250) and `clipped_shadows_pct` (L ≤ 5).
- **Contrast** — `global_contrast = std(L)/255`; `dynamic_range = (p99(L) − p1(L))/255`
  (outlier-robust tonal spread). Low values ⇒ "flat".
- **White balance** — gray-world channel means over non-clipped pixels → `r_g_ratio`,
  `b_g_ratio`; `warm_cool` from `(r_g − b_g)`; `tint_gm` from `ḡ − (r̄+b̄)/2` (green↔magenta);
  an **approximate** CCT hint from the ratios (labeled approximate).
- **Sharpness** — `lap_var` = variance of the Laplacian of `L` (classic focus measure) plus a
  size-normalized `sharpness_index`. Low ⇒ soft / out of focus.

**Deviation note (Open Question Q1):** the exact reference formulas/constants could not be
read from this environment; the above is the standard method the reference uses. Implementation
should reconcile constants (mid-gray target, clip thresholds, normalization) against the actual
`photography-editor-guide` source and record any deviation in the code + PR.

### The Claude call — one call, four vibes (what / why / how)

**Chosen: one metrics pass + one Claude call returning all four vibes** via structured output
(`client.messages.parse()` with a Pydantic `RecipeResponse`; the `claude-api` skill pins the
model and shapes).

- **What:** `app/services/recipe.py` builds a text prompt = compact metrics description +
  resolved shot context + a system prompt fixing the "letter from a patient teacher" voice, the
  four vibe keys, genre-awareness, and the required output schema (per vibe: `intro` + three
  `sections`, each a label + a `segs` array mixing plain-text strings and `{c:"chip"}` Lightroom
  values). `app/services/anthropic_client.py` is the **only** module that touches the Anthropic
  SDK: `anthropic.Anthropic(api_key=get_secret("ANTHROPIC_API_KEY"))`, `model="claude-opus-4-8"`,
  an explicit request **timeout** (~60 s), `output_config={"effort":"medium"}`, thinking omitted
  (Opus 4.8 runs without thinking when omitted → lower latency; can switch to
  `{"type":"adaptive"}` if voice quality needs it). Non-streaming is fine — four recipes fit well
  under the ~16 k streaming threshold at `max_tokens≈8000`.
- **Why one call over four:** (1) **Consistency** — the four vibes are meant to re-voice *the
  same* analysis; one structured response derives them from one reasoning pass over one set of
  metrics, so they stay factually coherent. Four independent calls could silently disagree on the
  underlying moves. (2) **Cost** — the metrics/context prompt is paid once, not 4×. (3)
  **Simplicity/latency** — one round-trip and one failure path, no fan-out orchestration; the
  ANALYZING screen (status feed) comfortably covers the single call's latency. Metrics are never
  re-run per vibe (brief mandate) — they're computed once in step 4 regardless.
- **How the schema maps to the UI:** `RecipeResponse` mirrors `SAMPLES[style]`:
  `{file, date, headerNote, opener, vibes: {natural|contrast|cinematic|film: {intro, sections:[{label, segs:[{t}|{c}]}]}}}`.
  The frontend merges it into the same render path the design uses; `signOff`, shot-notes, and
  `shotMeta` stay client-side (design content). Structured output guarantees the shape so the
  letter/clipboard contract holds without post-hoc validation.

**Privacy property (stated):** the image bytes are **not** sent to Claude — only the derived
numeric metrics + allowlisted shot context. The filename is used solely for the header echo and
is **not** put in the prompt, so the Claude-prompt inputs are fully server-controlled numbers +
enums (≈ zero prompt-injection surface).

## Data / migrations

**None.** Analysis is stateless: uploaded bytes live in memory for the request and are discarded
after; nothing is written to a database, cache, queue, or disk. **No persistence, no DB, no
migrations, no `data-lifecycle`/`data-protection` criteria** (there is no stored user data to
classify). This is a conscious decision confirmed against the brief — if any storage is later
introduced, invoke `data-protection-conventions` + `data-lifecycle-conventions` then. (AC11
asserts the no-persistence property.)

## Infrastructure

**None in Feature 1** — no `infra/`, no cloud resources provisioned. The app is a direct
`uvicorn` process (Stack notes). The Threat Model's cloud attack-surface section is therefore
N/A. Deploy-time concerns (CloudWatch/X-Ray/Sentry, container image, Terraform) are explicitly
out of scope for this feature and deferred to a later PR (`ci-conventions`/`delivery-conventions`
own the merge/deploy path; the repo already carries those workflows).

## Auth

**None — endpoints are unauthenticated by design** (personal-use app; no identity, no protected
resources). `/health` and `/analyze` are both public. This is a conscious decision, not an
omission: `auth-patterns` is not invoked. The one real consequence — a public `/analyze` that
calls a paid API is a **cost/DoS vector** — is mitigated at the edge (rate limiting + upload caps
+ outbound timeout; see Threat Model DoS). Recorded as an accepted risk at the checkpoint.

## Logging / observability

`structlog` logger facade (`app/logging/__init__.py`, `get_logger()`) — the single configured
logger, imported everywhere, with central redaction. Structured JSON to stdout (no cloud
backend wired in Feature 1; CloudWatch/X-Ray/Sentry are the deferred deploy path).

- **Emit:** `/analyze` request start + completion (`operation: "analyze.image"`, `requestId`,
  `traceId` from a generated UUID, `duration`, `statusCode`, and a **metrics summary** —
  numbers only — at `info`); input-validation failures at `warn` (attack signal); decode
  failures at `warn`; Claude timeout/error at `error`; missing-key at `error` (structured, not a
  crash). No `userId` (no accounts) — system identity where relevant.
- **Never log:** the `ANTHROPIC_API_KEY` (redacted centrally: keys `authorization`/`x-api-key`/
  `api_key`/`ANTHROPIC_API_KEY` scrubbed), the **uploaded image bytes**, or raw request bodies.
  The filename logged is the **sanitized** basename only. `error.stack` is server-side only,
  never in the client envelope.
- **DAST readiness (DAST-1 — required; the app serves a real HTTP surface):** FastAPI serves an
  OpenAPI schema at `/openapi.json` matching the implemented routes — this satisfies the
  `dast-conventions` "served schema" readiness item, and is carried as **AC14** (verified by an
  integration test asserting `/openapi.json` lists both `/analyze` and `/health`). DAST-2/DAST-3
  (seeded non-production DAST test user + auth-context config) remain **N/A** — both endpoints
  are unauthenticated, so there is no auth context to seed.

## Secrets

`ANTHROPIC_API_KEY` is a runtime credential consumed at the Claude call. `secrets-management`
pattern applies: a **single facade** `app/config/secrets.py::get_secret(name)` is the only
module that reads it; business logic calls the facade, never `os.environ` directly. For
personal use the facade reads from the environment (the skill explicitly permits env-based for
personal use); the **AWS Secrets Manager / SSM** path is the documented production alternative
behind the *same* facade (upgrading is a facade-internal swap, no call-site change). Fail fast
and loud if absent — never a hardcoded default. Redaction tie-in: the key is scrubbed by the
logger facade and never appears in any log or in the client error envelope. The key is never
baked into source, an env file in VCS, or an image layer.

## Files affected

Backend (`app/`):
- `app/__init__.py` — package marker.
- `app/main.py` — FastAPI app; registers middleware, routes, exception handlers; serves `/`
  (SPA index) and mounts `app/static/`; **the CI/smoke import + `/health` target**; FastAPI
  auto-serves `/openapi.json` (AC14 DAST-1).
- `app/routes/analyze.py` — `POST /analyze` handler (validation → key check → decode → metrics
  → recipe → response).
- `app/routes/health.py` — `GET /health` (key-independent).
- `app/schemas.py` — Pydantic `AnalyzeForm` (`focal`/`light` `Literal` allowlists),
  `AnalysisResult`/`RecipeResponse` (SAMPLES-shaped, `{t}|{c}` segments).
- `app/services/decode.py` — RAW/JPEG/PNG decode (rawpy/Pillow), downscale, pixel/size guards,
  filename sanitizer.
- `app/services/metrics.py` — the four ported metric computations.
- `app/services/recipe.py` — prompt construction + structured-output parse → `AnalysisResult`.
- `app/services/anthropic_client.py` — the sole Anthropic-SDK facade (model, timeout, key).
- `app/config/secrets.py` — secrets facade.
- `app/logging/__init__.py` — structlog logger facade + redaction.
- `app/middleware.py` — request-id/trace, security headers, CORS (same-origin allowlist),
  Tier-1 IP rate-limit on `/analyze` (`/health` exempt).
- `app/errors.py` — domain errors + exception handlers → one error envelope.
- `app/static/index.html` — SPA shell (`<helmet>`: fonts, `@keyframes`, body reset).
- `app/static/app.js` — ported logic (state machine + background verbatim + dropdowns/tabs +
  real `/analyze` + letter/clipboard single source + the §1/§2/§5/§6 states above).
- `app/static/vendor/react.production.min.js`, `react-dom.production.min.js` — vendored
  **react 18.3.1 + react-dom 18.3.1** production UMD builds (React 19 dropped official UMD;
  18.3.1 supports the design's class-component/`createElement`/refs semantics); commit each
  file's **SHA-256** next to it (verifiable against the published unpkg artifact) for
  reproducibility/integrity.
- `app/static/samples/{portrait,scenic,landscape}.jpg` — three bundled sample images (content
  dependency — see Open Question Q3).

Tests:
- `tests/conftest.py` — shared fixtures (tiny generated test images per format; a mocked
  `anthropic_client` fixture) — one shared copy per the rule-of-two.
- `tests/test_metrics.py`, `tests/test_decode.py`, `tests/test_schemas.py` — unit.
- `tests/integration/test_health.py`, `tests/integration/test_analyze.py` — integration
  (happy path with mocked Claude, missing-key `503`, corrupt/oversized/wrong-type, rate-limit,
  real sample-path decode, served `/`, `/openapi.json` route listing).

Project:
- `pyproject.toml` + lockfile — deps (pins in Stack notes) + package config for `pip install -e .`.
- `CLAUDE.md` — fill the `## Stack` block (run/test/health lines already match the template:
  `uvicorn app.main:app --port 8000`, `pytest --cov=app`, `/health`).
- `.github/workflows/pipeline-ci.yml` — fill `<INSTALL_CMD>` (`pip install -e .`) and
  `<COVERAGE_FLOOR>` (testing fills from the done-bar; proposed 80).
- `README.md` / touched-dir docs — documentation stage.

## Test strategy

**`pyramid`** (the default; stated because it's not silently omitted). The bulk of testable
logic is pure functions — the four metrics, the decoder, the filename sanitizer, the
schema/enum validation — so **unit tests dominate**. A **smaller integration tier** exercises
the endpoints: `/health` returns 200 with the key unset; `/openapi.json` lists both routes;
`/analyze` happy path with the Anthropic facade **mocked** (deterministic, offline — CI has no
real key); `/analyze` with the key unset → `503` envelope; `/analyze` with a corrupt /
oversized / wrong-type file → `4xx` envelope; the rate-limit shape; and the **real
sample-photo path** (real decode + real metrics on a bundled sample, Claude mocked) proving
samples run the real pipeline. **No E2E lane** (CI is Python-only, no JS runner); frontend
fidelity is verified by the served-`/` integration test plus design-spec SCREEN/CMP review at
the human checkpoint (called out honestly in `acceptance.md`). Adversarial shapes that apply
here (from `test-conventions`): the **safe-error** shape (force an internal error → generic
envelope, no stack/secret/path, fail-closed) and the **injection-at-sink** shape for the
filename (feed `../../etc`, CRLF, a `<script>` name → sanitized/rejected, no reflected markup,
no log injection). The IDOR/BOLA, auth-boundary, token, session, and data-protection shapes
are **N/A** (no auth, no owner-scoped resources, no tokens/sessions, no stored data).

## Stack notes

- **Language/runtime:** Python 3.12 backend (endorse default). Frontend is JavaScript served
  static (endorse default; web target per design-spec). **No TypeScript/Node build** — see the
  Frontend runtime decision.
- **Framework:** FastAPI (backend) — endorse; it gives multipart handling, Pydantic validation,
  and a served OpenAPI schema (DAST-1 readiness, AC14) for free.
- **Packaging / runtime:** **direct process (`uvicorn app.main:app`)** — endorse the CLAUDE.md
  default over a container. *Why:* single runtime, no multi-service compose, no horizontal
  scaling, no LB; the only native dependency is `rawpy` (LibRaw), which ships manylinux wheels,
  so `pip install` reproduces it without system LibRaw on the common path. A container earns
  nothing here for a personal app; flag it only if cross-env RAW-decode parity later becomes
  painful (then `containerization-conventions` applies).
- **Data stores / migrations / IaC / auth:** **none** (justified in their sections). Recommending
  *against* the defaults here (no AWS infra, no Firebase/Cognito, no DB) is deliberate and
  surfaced for the checkpoint.
- **Observability:** structlog→stdout only in Feature 1; CloudWatch/X-Ray/Sentry deferred to the
  deploy PR (flagged, not silently dropped).
- **New dependencies — concrete exact pins (dependency-audit at the checkpoint; implementation
  produces the actual lockfile).** All are permissive-licensed and ≥14-day-cooldown stable as of
  2026-07-13 (per plan-audit's version-policy table); each is the standard, minimal choice for
  its job:
  - `fastapi==0.138.1` — web framework / routing / OpenAPI.
  - `uvicorn[standard]==0.49.0` — ASGI server (the `[standard]` extra is a valid extras group).
  - `python-multipart==0.0.32` — multipart form parsing (required for `UploadFile`/`Form`).
  - `anthropic==0.112.0` — official Claude SDK.
  - `rawpy==0.27.0` — RAW decode via LibRaw.
  - `pillow==12.2.0` — JPEG/PNG decode + decompression-bomb guards.
  - `numpy==2.5.0` — metric math.
  - `structlog==26.1.0` — structured logging facade.
  - `pydantic==2.13.4` — validation/schemas (also a FastAPI transitive; pinned explicitly here).
  - **Vendored frontend (outside the PyPI manifest):** `react==18.3.1` + `react-dom==18.3.1`
    production UMD builds — the last line with official UMD (React 19 removed UMD), well past
    the cooldown, and fully supporting the design's class-component/`createElement`/refs
    semantics. Record each vendored file's **SHA-256** next to it for reproducibility/audit.

## Acceptance criteria trace

PROJECT.md "What feature 1 must deliver" + CLAUDE.md "What done means" each map to a plan
section and to an `AC` in `.pipeline/acceptance.md` (emitted alongside this plan):

- `/analyze` accepts JPEG/PNG + RAW, computes metrics locally → **Backend** ✓ (AC1, AC10)
- Claude letter voice, four vibes from one metrics pass / one call → **Backend: the Claude
  call** ✓ (AC2, AC3)
- `/health` 200 without the key; `/analyze` fails cleanly without the key → **Backend routes /
  Secrets** ✓ (AC4, AC5)
- Single-page UI per design, HOME→ANALYZING→RESULTS, vibe tabs, background (all constraints),
  data-driven letter+clipboard single source → **Frontend** ✓ (AC8; design-spec SCREEN/CMP trace)
- Sample flow exercises the REAL `/analyze` → **Frontend: sample flow** ✓ (AC9)
- Upload input controls (validation + rate-limit) → **Threat Model / middleware** ✓ (AC6, AC7)
- No persistence confirmed → **Data** ✓ (AC11)
- DAST-1 readiness (served OpenAPI schema for the HTTP surface) → **Logging/observability** ✓ (AC14)
- pipeline-ci green → **Files affected: CI fill** ✓ (AC12)
- Smoke passes / security clean / tests pass at floor / docs / PR → **CLAUDE.md done-bar** ✓
  (AC12 covers CI; ASVS L1/L2 clean is AC13, delegated to security)

## Open questions

- **Q1 — reference metric constants.** I could not read `photography-editor-guide` from this
  environment (no WebFetch/clone; not surfaced by search — likely private). I defined the four
  metrics from the standard proven methods it implements. *Proposed:* implementation reconciles
  the exact constants (mid-gray target, clip thresholds, sharpness normalization, RAW postprocess
  options) against the real source and records any deviation. Confirm at checkpoint that this
  reconciliation is acceptable (vs. blocking on the source).
- **Q2 — frontend build.** *Proposed:* no-build (React UMD + `createElement`) for the reasons
  above. Alternative if you prefer nicer JSX authoring at the cost of a Node build lane: Vite +
  React. Pick one at the checkpoint.
- **Q3 — sample images.** Three bundled samples (portrait/scenic/landscape) are a small content
  dependency. *Proposed:* implementation sources three small CC0/original JPEGs; the header shows
  their real filenames. Confirm this is fine (vs. providing specific images).
- **Q4 — CI coverage floor.** *Proposed:* 80 % as review guidance; testing fills
  `<COVERAGE_FLOOR>` in `pipeline-ci.yml` from the done-bar (coverage is surfaced, gated only via
  the CI `--cov-fail-under` figure). Confirm 80.

---

## Threat Model

STRIDE, scoped to Feature 1. **Assets:** the uploaded image bytes (transient, in-memory); the
`ANTHROPIC_API_KEY` (secret); the Claude-generated recipe (output); the served static UI; the
`/analyze` and `/health` endpoints. **Trust boundaries:** browser ↔ FastAPI (client↔server);
FastAPI ↔ Anthropic API (service↔service, outbound over TLS); app ↔ environment/secret store
(process↔config). **No datastore, no auth boundary, no cloud control plane** (so several
categories are consciously accepted, listed in §Accepted risks).

### Validation contracts per boundary input

| Input | Type | Bound | Allowlist / format | Sink it protects | Lives in |
|---|---|---|---|---|---|
| `file` (multipart) | `UploadFile` | ≤ `MAX_UPLOAD_BYTES` (50 MB) enforced while reading; `Image.MAX_IMAGE_PIXELS` pixel cap | content sniffed + **decode-validated** (rawpy for RAW, Pillow for JPEG/PNG); not trusted by extension/content-type | native image decoder (LibRaw/Pillow) + downscale (RCE/decode-bomb surface) | `app/routes/analyze.py`, `app/services/decode.py` |
| `filename` (from upload) | `str` | length ≤ 120 | anchored allowlist `^[A-Za-z0-9._ \-]{1,120}$`, else sanitized to basename/replaced | reflected UI display + logs (XSS / log-injection) — **not** sent to Claude | `app/services/decode.py` |
| `focal` (form) | `str?` | — | `Literal["auto","16","24","35","50","85","135","200"]` (Pydantic) | the Claude prompt (prompt-injection) | `app/schemas.py` |
| `light` (form) | `str?` | — | `Literal["auto","front","side","back","shade"]` | the Claude prompt (prompt-injection) | `app/schemas.py` |
| **`POST /analyze` params contract** | — | — | accepts **only** the three multipart fields; **unknown query params rejected 422** (bound via an `extra="forbid"` params model / explicit check); `GET /analyze` → 405 | prevents silent undeclared-param behavior (F4-01) | `app/routes/analyze.py` |
| **`GET /health` params contract** | — | — | **N/A with rationale:** public liveness probe, no data surface — extra query params are ignored and expose nothing; returns 200 regardless | — | `app/routes/health.py` |

### STRIDE table

| Category | Asset / Boundary | Attack vector | Sev | Mitigation (concrete mechanism + enabling condition) | ASVS req(s) |
|---|---|---|---|---|---|
| **Spoofing** | endpoints (browser↔server) | forge identity to call `/analyze` | L | **Accepted by design** — no identity model (personal use). Outbound to Anthropic is authenticated (API key) over TLS by the SDK (`app/services/anthropic_client.py`), which verifies `api.anthropic.com`. | 12.2.1 |
| **Tampering** | image bytes / decoder | malicious/corrupt/oversized image → decode-bomb, native-parser RCE, memory exhaustion | **H** | Size cap `MAX_UPLOAD_BYTES=50MB` enforced *while streaming the read* (not after); `Image.MAX_IMAGE_PIXELS` pixel cap; decode inside `try/except` → structured 415/422 (`app/services/decode.py`); **downscale to ≤1024 px before any metric work** (bounds CPU/RAM). Enabling condition: caps applied *before* handing bytes to LibRaw/Pillow, not after. | 5.1.1, 5.2.2, 2.2.1 |
| **Tampering** | `focal`/`light` → Claude prompt | inject prompt text via shot context | M | Anchored `Literal` allowlists (`app/schemas.py`); filename kept out of the prompt entirely; Claude prompt is otherwise server-built numbers → server-controlled input surface. | 1.3.1, 2.3.1 |
| **Repudiation** | `/analyze` actions | deny an action; no diagnosis trail | L | Structured request log per call with `requestId`/`traceId`/`operation` (`app/logging`); no accounts to attribute, so kept Low. | 16.2.1 |
| **Info Disclosure** | `ANTHROPIC_API_KEY` | key leaks via source, logs, or error body | **H** | Single secrets facade `get_secret()` (`app/config/secrets.py`) — only reader; never in source/env-in-VCS/image; logger facade **redacts** `x-api-key`/`authorization`/`api_key` (scope: keys in any log record's fields); key never placed in the error envelope. | 14.2.1, 13.1.1, 11.x |
| **Info Disclosure** | error responses | stack trace / SQL / path / internal type leaked to client | M | **One error-envelope facade** (`app/errors.py`): every exception → `{"error":{"code,message,requestId}}`; internal exceptions mapped to generic `500 internal`; `error.stack` server-side only. Enabling condition: exception handlers registered app-wide so error responses also carry security headers. | 16.5.1, 16.5.3 |
| **Info Disclosure** | image bytes | image sent off-device / logged / persisted | M | **Only derived metrics** (numbers) are sent to Claude, never the image — the outbound boundary is `app/services/recipe.py` (sends metrics + shot context only); bytes are held transiently in `app/services/decode.py`, never logged (redaction in `app/logging`) and **never persisted** (no store). | 14.1.1 |
| **Info Disclosure** | filename → UI | reflected XSS via crafted filename | M | Server sanitizes to an anchored charset (`app/services/decode.py`); frontend renders it as a React text node (auto-escaped) — validation *and* output-encoding, distinct defenses. | 1.3.1, 3.4.x |
| **Denial of Service** | `/analyze` (cost + compute) | unauthenticated flood → paid-Claude cost DoS; oversized/decompression-bomb uploads | **H** | **Tier-1 IP-keyed token-bucket** rate limit on `/analyze` (`app/middleware.py`), `/health` **exempt**; upload size cap + pixel cap; **explicit outbound timeout** on the Anthropic client (~60 s) + the SDK's bounded auto-retries. Enabling condition: rate-limit is IP-keyed *pre-auth* (there is no auth here); in-process counter is acceptable because the app is a **single direct process with no load balancer** (stated) — if an LB is ever added, move to a shared store + trust forwarded-IP headers per `api-edge-conventions`. | 2.4.1, 4.2.1, 15.x |
| **Elevation of Privilege** | native image parser | untrusted RAW/JPEG parsed by native LibRaw/Pillow code | M | No authz model to escalate within; the residual native-parse surface is bounded by size/pixel caps + `try/except` in `app/services/decode.py`, and dependencies are CVE-scanned continuously (CI OSV/Trivy). Residual noted in Accepted risks. | 13.1.1 |

### ASVS Compliance

Enforced first-class alongside STRIDE. L1 + L2 are universal for triggered chapters; L3 is
project-specific.

- **Triggered chapters:** V1 (encoding/sanitization — filename), V2 (validation — inputs,
  anti-automation 2.4), V4 (API — the two routes), **V5 (file handling — the upload; primary
  surface)**, V11/V12 (cryptography/secure comms — TLS to Anthropic, key handling), V13
  (configuration — secrets, least-privilege process), V14 (data protection — the API key), V16
  (security logging & error handling — the envelope + audit logs), and the security-header/CSP
  subset of V3 (web frontend).
- **`n/a`:** V6 (authentication), V7 (session management), V8 (authorization), V9 (self-contained
  tokens), V10 (OAuth/OIDC) — the app has **no identity, sessions, tokens, or roles** by design.
- **In-scope L3 items:** **none** — personal-use app, no regulated data, no high monetary value.
- **Waivers:** `{id: V6.*/V7.*/V8.*/V9.*/V10.*, reason: "no authentication, sessions, tokens, or
  authorization in Feature 1 — endpoints are unauthenticated by design (personal use); see Auth
  section"}`. Documentation/org-level `X.1` items are advisory (no waiver needed).

Cited requirement IDs appear in the STRIDE table's ASVS column so security can verify each
control exists, not merely that it was named.

### Accepted risks / out of scope

- **No authentication/authorization** — endpoints are public (personal use). Consequence (cost
  DoS) is mitigated at the edge; residual accepted at the checkpoint.
- **Native-parser attack surface** — parsing untrusted RAW with LibRaw is inherently a native-code
  surface; size/pixel caps + `try/except` reduce but don't eliminate it. Ongoing control:
  dependency CVE scanning in CI (OSV/Trivy). Accepted residual.
- **No cloud infra / no persistence** — the cloud attack surface (IAM, S3, security groups) and
  data-at-rest classification are out of scope for Feature 1 (no `infra/`, nothing stored).
- **Observability wiring (CloudWatch/X-Ray/Sentry)** — deferred to the deploy PR; Feature 1 logs
  to stdout only.

### Threat-model diagram (Mermaid DFD)

```mermaid
flowchart TD
  user[User / Browser]
  subgraph client_boundary[Client trust boundary]
    ui[(Static SPA — served by app)]
  end
  subgraph server_boundary[FastAPI app — server trust boundary]
    health(GET /health)
    analyze(POST /analyze ⚠ untrusted upload + cost-DoS)
    decode(Decode + guards ⚠ native parser)
    metrics(Metrics — local, once)
    recipe(Recipe service)
    secrets[(Secrets facade → env)]
    logs[(structlog stdout — redacted)]
  end
  anthropic[Anthropic API ⚠ only metrics leave, never image]

  user -- HTTP GET / --> ui
  ui -- "GET /health (no key)" --> health
  ui -- "multipart: file+focal+light" --> analyze
  analyze -- bytes --> decode
  decode -- "RGB array (downscaled)" --> metrics
  metrics -- "numbers only" --> recipe
  secrets -- "ANTHROPIC_API_KEY (redacted in logs)" --> recipe
  recipe -- "metrics + shot context (TLS)" --> anthropic
  anthropic -- "structured 4-vibe recipe" --> recipe
  recipe -- AnalysisResult --> analyze
  analyze -- "JSON recipe / error envelope (no internals)" --> ui
  analyze -. "requestId, metrics summary, no bytes/key" .-> logs
```

### Copy-paste visualization prompt

```text
Build an OWASP Threat Dragon-style data-flow diagram for this feature.

FEATURE: LightNotes — a personal-use web app. A FastAPI backend exposes POST /analyze
(multipart image upload + optional shot context) and GET /health. /analyze decodes the image
(RAW via LibRaw/rawpy, JPEG/PNG via Pillow), computes four objective metrics locally
(exposure, contrast, white balance, sharpness), sends ONLY the derived numbers + shot context
(never the image bytes) to the Anthropic Claude API over TLS, and returns a structured
four-"vibe" editing recipe. A build-free static single-page UI is served by the same app. No
authentication, no database/persistence, no cloud infrastructure.

ASSETS: uploaded image bytes (transient, in-memory); ANTHROPIC_API_KEY (secret); the
Claude-generated recipe (output); the served static UI; the /analyze and /health endpoints.

TRUST BOUNDARIES: browser <-> FastAPI (client/server); FastAPI <-> Anthropic API
(service/service, outbound TLS); app <-> environment/secret store (process/config). No
datastore, no auth boundary, no cloud control plane.

STRIDE THREATS (threat | vector | severity | mitigation + concrete mechanism):
1. Spoofing | forge identity to call /analyze | Low | ACCEPTED — no identity model (personal
   use); outbound Anthropic call authenticated via API key over TLS (SDK verifies cert).
2. Tampering | malicious/corrupt/oversized image -> decode-bomb / native-parser RCE / memory
   exhaustion | High | 50MB read-time size cap + Image.MAX_IMAGE_PIXELS pixel cap + decode in
   try/except -> 415/422 envelope + downscale to <=1024px before metric work, caps applied
   BEFORE bytes reach LibRaw/Pillow.
3. Tampering | prompt injection via focal/light | Medium | anchored Literal allowlists on
   focal/light; filename never sent to Claude; prompt is otherwise server-built numbers.
4. Repudiation | deny an action, no trail | Low | structured per-request log with
   requestId/traceId/operation.
5. Info Disclosure | ANTHROPIC_API_KEY leaks (source/logs/error) | High | single secrets facade
   is the only reader; never in source/VCS/image; logger redacts x-api-key/authorization/api_key;
   key never in the error envelope.
6. Info Disclosure | stack trace/SQL/path leaked to client | Medium | one error-envelope facade
   maps all exceptions to {error:{code,message,requestId}}, generic 500, stack server-side only.
7. Info Disclosure | image sent off-device / logged / persisted | Medium | only derived metrics
   sent to Claude (recipe.py boundary); bytes never logged (redaction) and never persisted (no store).
8. Info Disclosure | reflected XSS via crafted filename | Medium | server sanitizes to anchored
   charset (decode.py); UI renders it as an auto-escaped text node.
9. Denial of Service | unauthenticated flood -> paid-Claude cost DoS; decompression bomb | High |
   Tier-1 IP-keyed token-bucket rate limit on /analyze (/health exempt) + upload/pixel caps +
   explicit ~60s outbound Anthropic timeout; single direct process, no LB (in-process counter OK).
10. Elevation of Privilege | native image parser on untrusted RAW | Medium | no authz model to
    escalate; size/pixel caps + try/except in decode.py bound the native-parse surface; deps
    CVE-scanned in CI.

Render this as an OWASP Threat Dragon diagram. Output either (a) valid Threat Dragon JSON
importable at app.threatdragon.com, or (b) a labeled data flow diagram with trust boundaries if
JSON is not feasible. No additional context is available beyond what is in this prompt.
```

---

## Revision notes

Single revision pass after `plan-audit.md` (`revision_recommended: true`; 1 material + 3
advisory). All four flags addressed:

- **[material] DAST-1 readiness now carried as an acceptance criterion.** Promoted the served-
  OpenAPI-schema readiness item to **AC14** in `.pipeline/acceptance.md` (verified by an
  integration test asserting `GET /openapi.json` → 200 with both `/analyze` and `/health` in
  `.paths`); bumped `criteria_total` 13 → 14. Rewrote the plan's *Logging/observability* "DAST
  readiness" note from "kept advisory; not an acceptance criterion" to "DAST-1 — required …
  carried as AC14" (DAST-2/DAST-3 remain N/A — endpoints unauthenticated). Added an AC14 line to
  the *Acceptance criteria trace*. Added AC14 to **T5**'s ACs-advanced + test slice in
  `.pipeline/tasks.md` (and its frontmatter union note now reads AC1..AC14).
- **[advisory] STRIDE file citations.** Added the `Lives in` file to the two rows that lacked
  one: "Info Disclosure — image bytes" now cites `app/services/recipe.py` (outbound boundary) +
  `app/services/decode.py` (transient hold); "Elevation of Privilege — native image parser" now
  cites `app/services/decode.py`. The copy-paste visualization prompt's threats 7/8/10 were
  updated to match.
- **[advisory] Concrete dependency pins.** Replaced the "pin exact versions in the lockfile"
  intent in *Stack notes* with the concrete ≥14-day-cooldown pins: fastapi 0.138.1,
  uvicorn[standard] 0.49.0, python-multipart 0.0.32, anthropic 0.112.0, rawpy 0.27.0,
  pillow 12.2.0, numpy 2.5.0, structlog 26.1.0, pydantic 2.13.4. Mirrored the pins into
  `tasks.md`'s frontmatter (T1 produces the lockfile).
- **[advisory] Vendored React pin.** Pinned **react 18.3.1 + react-dom 18.3.1** production UMD
  (React 19 dropped official UMD builds; 18.3.1 supports the design's class-component/
  `createElement`/refs semantics) in *Stack notes*, the *Files affected* vendored-file line, and
  **T7**, each with a "commit the file's SHA-256 next to it" note for reproducibility/integrity.

No scope expanded beyond resolving the flags; all other sections unchanged.
