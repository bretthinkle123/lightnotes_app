# app/static/

The build-free frontend — served directly by the FastAPI app at `/` (`index.html`)
and `/static/*`. Ported 1:1 from the Claude Design export under `design/` (see
`design/README.md` for the original build spec/geometry).

## Modules

| File / module | Responsibility |
|---|---|
| `index.html` | The SPA shell: the `<head>` "helmet" (Google-Fonts `<link>`s, `@keyframes`, body reset, `:focus-visible` styles) plus the mount point; served as-is by `app/main.py`'s `GET /`. Loads the vendored React and Firebase Auth UMD builds, then `app.js`, in that order. |
| `app.js` | All UI logic, authored in plain `React.createElement` (no JSX/build step). Implements the `idle → analyzing → done` analyze machine, the new top-level `view` machine (`loading\|signin\|home\|history\|detail\|account`, T10), the persistent shell (nav/background/footer), the generative aperture-lens background (ported verbatim, non-regressable per `design/README.md`), real `/analyze` upload/drag-drop wiring, the sample-photo flow, an inline error state, the letter/clipboard single-source render (`renderLetter`/`recipeText` both read the same `result.vibes[vibe].sections`), and (T10) Firebase Auth against a local emulator only — sign-in/out, the `authorizedFetch()` facade that attaches `Authorization: Bearer` to every backend call, and SCREEN-A (Sign in). |
| `vendor/react.production.min.js`, `vendor/react-dom.production.min.js` | Vendored production UMD builds of React/ReactDOM 18.3.1, served same-origin (no CDN) so the app's CSP can stay `script-src 'self'`. Each ships a `.sha256` sidecar. |
| `vendor/firebase-app-compat.js`, `vendor/firebase-auth-compat.js` | Vendored Firebase JS SDK 12.15.0 compat builds (T10), same same-origin/no-CDN/`.sha256`-sidecar pattern as React. `app.js` calls `auth.useEmulator('http://127.0.0.1:9099')` at load, so these SDK builds themselves never talk to real Firebase/Google — see `app.js`'s Auth section and `Makefile`'s `make auth` target. **One caveat, live-session-found:** the `signInWithPopup` flow these SDKs drive does load Google's own `gapi` helper script from `https://apis.google.com` in the browser to run the popup — a real, if minimal, Google network call, allowlisted explicitly in `app/middleware.py`'s CSP (`script-src`/`frame-src`) and documented in the root `README.md`'s "not entirely offline" note. |
| `samples/portrait.jpg`, `samples/scenic.jpg`, `samples/landscape.jpg` | Three bundled sample photos for the "Try a sample photo" flow. **These are synthetic, procedurally-generated placeholders (gradients + shapes), not real photos** — trivially replaceable by dropping real JPEGs in with the same filenames. |

## Relationships

`app.js` is the only module with logic; `index.html` and the `vendor/` builds are
static dependencies it runs against. The `view` machine (T10) gates which screen
renders: `signin` shows SCREEN-A until Firebase resolves a signed-in user, then
`view` becomes `home` and the pre-existing `idle → analyzing → done` machine takes
over. Dropping/picking a file starts `runAnalysis()` directly; **picking a sample
does not** — `selectSample()` only marks a sample as selected (visible selected
state + filename, no network call, no cost), and the explicit "Analyze this
sample" action (`runSelectedSample()`) is what calls `runAnalysis()` — so no paid
call can start from mere selection (a live-session fix; see
`.pipeline/debug-notes.md` finding 5). Both paths converge on the same
`runAnalysis()` → `authorizedFetch('/analyze', ...)` call — the one facade (T10)
that attaches `Authorization: Bearer <idToken>` and a request timeout before
delegating to `fetch`; the sample flow still exercises the real backend
`/analyze` path, not a mock. The four vibe tabs never trigger a second fetch:
they re-render from the one `AnalysisResult` object the initial `/analyze` call
returned. Every backend fetch (`fetchWithTimeout`, used by `authorizedFetch`) now
carries an `AbortController` deadline (120s for `/analyze`, 30s for `/api/*`) so a
dead-but-accepting connection surfaces the existing inline error UI instead of
hanging forever.

## Notes

- Because the sample images are synthetic gradients/shapes, the sample flow's letter
  will read as an analysis "about a gradient" — this is expected and does not
  indicate a bug; see the PR description for the disclosure.
- The generative background's constraints (lens count/size buckets, no-overlap,
  parallax/drift/re-aperture/grain) are documented as non-regressable in
  `design/README.md`; `app.js`'s background section carries the same constraints in
  its own comments.
