# app/static/

The build-free frontend — served directly by the FastAPI app at `/` (`index.html`)
and `/static/*`. Ported 1:1 from the Claude Design export under `design/` (see
`design/README.md` for the original build spec/geometry).

## Modules

| File / module | Responsibility |
|---|---|
| `index.html` | The SPA shell: the `<head>` "helmet" (Google-Fonts `<link>`s, `@keyframes`, body reset, `:focus-visible` styles) plus the mount point; served as-is by `app/main.py`'s `GET /`. Loads the vendored React and Firebase Auth UMD builds, then `app.js`, in that order. |
| `app.js` | All UI logic, authored in plain `React.createElement` (no JSX/build step). Implements the `idle → analyzing → done → error` analyze machine, the new top-level `view` machine (`loading\|signin\|home\|history\|detail\|account`, T10), the persistent shell (nav/background/footer), the generative aperture-lens background (ported verbatim, non-regressable per `design/README.md`), real `/analyze` upload/drag-drop wiring plus the three pre-upload shot-detail pills (`[Type ▾] [Focal ▾] [Light ▾]`, feature-3), the letter/clipboard single-source render (`renderLetter`/`recipeText` both read the same `result.vibes[vibe].sections`), and (T10) Firebase Auth against a local emulator only — sign-in/out, the `authorizedFetch()` facade that attaches `Authorization: Bearer` to every backend call, and SCREEN-A (Sign in). |
| `vendor/react.production.min.js`, `vendor/react-dom.production.min.js` | Vendored production UMD builds of React/ReactDOM 18.3.1, served same-origin (no CDN) so the app's CSP can stay `script-src 'self'`. Each ships a `.sha256` sidecar. |
| `vendor/firebase-app-compat.js`, `vendor/firebase-auth-compat.js` | Vendored Firebase JS SDK 12.15.0 compat builds (T10), same same-origin/no-CDN/`.sha256`-sidecar pattern as React. `app.js` calls `auth.useEmulator('http://127.0.0.1:9099')` at load, so these SDK builds themselves never talk to real Firebase/Google — see `app.js`'s Auth section and `Makefile`'s `make auth` target. **One caveat, live-session-found:** the `signInWithPopup` flow these SDKs drive does load Google's own `gapi` helper script from `https://apis.google.com` in the browser to run the popup — a real, if minimal, Google network call, allowlisted explicitly in `app/middleware.py`'s CSP (`script-src`/`frame-src`) and documented in the root `README.md`'s "not entirely offline" note. |

## Relationships

`app.js` is the only module with logic; `index.html` and the `vendor/` builds are
static dependencies it runs against. The `view` machine (T10) gates which screen
renders: `signin` shows SCREEN-A until Firebase resolves a signed-in user, then
`view` becomes `home` and the pre-existing `idle → analyzing → done → error` machine
takes over. Dropping/picking a real file is the ONLY thing that starts `runAnalysis()`
(`handleDrop`/`handleFileInputChange`) — `authorizedFetch('/analyze', ...)`, the one
facade (T10) that attaches `Authorization: Bearer <idToken>` and a request timeout
before delegating to `fetch`. The four vibe tabs never trigger a second fetch: they
re-render from the one `AnalysisResult` object the initial `/analyze` call returned.
Every backend fetch (`fetchWithTimeout`, used by `authorizedFetch`) carries an
`AbortController` deadline (120s for `/analyze`, 30s for `/api/*`) so a
dead-but-accepting connection surfaces the existing inline error UI instead of
hanging forever.

**The `[Type ▾] [Focal ▾] [Light ▾]` pre-upload shot-detail pills (feature-3).**
All three sit above the drop zone and share one pattern (`renderShotDetailRow`,
`SHOT_DETAIL_BUTTON_STYLE`, `MENU_ROW_SELECTED_STYLE`) — `[Type ▾]` (the newest,
`PHOTO_TYPES`: auto/portrait/scenic/landscape) is a reuse of the same CMP-7 component
`[Focal ▾]`/`[Light ▾]` already used, not a new visual primitive. Picking any row of
any pill ONLY updates local state (`photoType`/`focalKey`/`lightKey`) and closes the
menu — never a `fetch`, never `runAnalysis()`. All three values ride along on the
NEXT real upload's `/analyze` FormData (`focal`, `light`, `photo_type`), `'auto'`
sent as-is (the backend resolves it server-side). **The "Try a sample photo"
capability that used to live in this same row is REMOVED entirely** (operator-directed,
see the root `README.md`'s "Scope & design decisions (Feature 3...)" and
`CLAUDE.md`'s "Frontend design source" note) — there is no `SAMPLES` data bank, no
sample dropdown, and no bundled sample assets in this directory anymore; a request
to the old `/static/samples/*` path now 404s.

**The analyzing panel (feature-4, T8, replacing the old cycling status feed).**
`renderAnalyzingBoxContent()` now renders a single static panel for the whole
`stage === 'analyzing'` window: a fixed headline ("Analyzing uploaded image"), the
upload's filename (`displayFileName(pendingFileName)`, T7's clamp), and a fixed list
of the four metric families (`ANALYZING_METRIC_FAMILIES`) — cross-checked by
`tests/integration/test_static_frontend.py::test_analyzing_panel_families_match_the_prompt`
against `app/services/recipe.py::_build_user_prompt`'s actual family names, so the panel
can never claim work the backend doesn't do. It replaces the old six-string `STATUS`
array + `n / m` counter, which both looped (any call slower than 4.5s repeated an
already-shown line) and claimed a metric (`noise`) that does not exist. The 750ms
interval that used to advance that text survives, renamed `_analyzeBackstopTicker` — it
still calls `_tryFinalizeAnalysis()` on every tick as the feature-3 bounded self-heal
backstop (a complete-but-not-yet-committed result can never be permanently stranded);
only the text-advancing `setState` was removed.

## Notes

- The generative background's constraints (lens count/size buckets, no-overlap,
  parallax/drift/re-aperture/grain) are documented as non-regressable in
  `design/README.md`; `app.js`'s background section carries the same constraints in
  its own comments.
