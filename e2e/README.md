# e2e/

The repo's first real browser-level (Playwright) regression lane
(feature-3-analysis-flow). Nothing here is imported by `app/` at runtime — this
is a dev/test-only lane (`@playwright/test`, exact-pinned `1.61.1` in
`package.json`), run by a human via `make e2e`, not by the app process or by the
`pytest` suite. See the root `README.md`'s "End-to-end (browser) tests" section
for setup.

It exists to catch the one class of defect the `pytest` suite structurally
cannot: a runtime handoff bug under real browser timing/animation load, as
opposed to the *shape* of the code that's supposed to handle it. Every spec
stubs **exactly two** external boundaries — the vendored Firebase Auth SDK
scripts and the `/analyze` fetch — via `page.route()`, and drives the real,
unmodified `app/static/app.js` (real routing, real static assets, the real
generative-background animation left enabled) against a real `uvicorn
app.main:app` process (`playwright.config.js`'s `webServer`). No Firebase
emulator and no paid Claude key are needed.

## Modules

| File / module | Responsibility |
|---|---|
| `helpers.js` | Shared fixtures every spec in this directory imports: `stubFirebaseAuth` (the fake `firebase` global covering the app's exact usage surface), `stubAnalyze` (success / structured-error / network-failure, optionally delayed), `tinyJpegBuffer` (an in-memory JPEG for the hidden file input — no bundled/shipped asset), `buildAnalysisResult`/`buildVibeContent` (a schema-valid `AnalysisResult`), and `extractMultipartFieldValue` (reads one field back out of a captured multipart request body). Extracted once a SECOND spec needed the exact same fixtures `analyze-handoff.spec.js` already built — not built speculatively ahead of that need. |
| `analyze-handoff.spec.js` | The analyze→results/error handoff. `describe('analyze -> results handoff')`: the stall-repro spec — a `/analyze` response delayed past `MIN_ANALYZE_ANIMATION_MS` still auto-advances to results with no visibility/focus manipulation anywhere in the spec (AC7). `describe('analyze -> error handoff (AC8)')`: a fast 503, a slow 503 (same discriminating timing shape as the stall repro), and a slow network failure (a rejected fetch, not a backend-error-shaped response) all exit the spinner into the visible inline error state. |
| `photo-type-hint.spec.js` | The `[Type ▾]` pill's behavioral contract (AC1, AC5): selecting a hint fires no `/analyze` request (tracked via a request counter with a grace window); the eventual real-upload request's multipart body carries the picked `photo_type` value. |

## Relationships

Every spec goes through `page.route()` for its two stubs and otherwise interacts
with the app exactly as a real user would (`setInputFiles` on the hidden file
input, `getByRole` clicks on real buttons/menu items) — no spec pokes React
state directly or reaches into `app.js` internals. `playwright.config.js`'s
`webServer` boots the app on a dedicated port (8791, distinct from the
dev-run/smoke-check port 8000) so this lane never collides with a concurrently
running `make run`/smoke server; `ANTHROPIC_API_KEY` is deliberately left unset
since `/analyze` is always intercepted in the browser before it ever reaches
that process.

**Diagnostic note (see `.pipeline/debug-notes.md`'s 2026-07-22 entries).** The
stall-repro spec and the error-path specs both stand as permanent regression
guards regardless of outcome — neither the success-path completion-handoff
hardening (`app/static/app.js`) nor the error-path investigation confirmed a bug
this harness could reproduce; the hardening is defense-in-depth for a still-
unconfirmed mechanism, and the error-path specs guard already-correct
pre-existing behavior.
