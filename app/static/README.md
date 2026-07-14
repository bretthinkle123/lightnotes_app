# app/static/

The build-free frontend — served directly by the FastAPI app at `/` (`index.html`)
and `/static/*`. Ported 1:1 from the Claude Design export under `design/` (see
`design/README.md` for the original build spec/geometry).

## Modules

| File / module | Responsibility |
|---|---|
| `index.html` | The SPA shell: the `<head>` "helmet" (Google-Fonts `<link>`s, `@keyframes`, body reset, `:focus-visible` styles) plus the mount point; served as-is by `app/main.py`'s `GET /`. |
| `app.js` | All UI logic, authored in plain `React.createElement` (no JSX/build step). Implements the `idle → analyzing → done` state machine, the persistent shell (nav/background/footer), the generative aperture-lens background (ported verbatim, non-regressable per `design/README.md`), real `/analyze` upload/drag-drop wiring, the sample-photo flow, an inline error state, and the letter/clipboard single-source render (`renderLetter`/`recipeText` both read the same `result.vibes[vibe].sections`). |
| `vendor/react.production.min.js`, `vendor/react-dom.production.min.js` | Vendored production UMD builds of React/ReactDOM 18.3.1, served same-origin (no CDN) so the app's CSP can stay `script-src 'self'`. Each ships a `.sha256` sidecar. |
| `samples/portrait.jpg`, `samples/scenic.jpg`, `samples/landscape.jpg` | Three bundled sample photos for the "Try a sample photo" flow. **These are synthetic, procedurally-generated placeholders (gradients + shapes), not real photos** — trivially replaceable by dropping real JPEGs in with the same filenames. |

## Relationships

`app.js` is the only module with logic; `index.html` and the `vendor/` React builds
are static dependencies it runs against. Picking a sample or dropping a file both
route through the same `runAnalysis()` function, which does `fetch('/analyze', ...)`
— the sample flow exercises the real backend `/analyze` path, not a mock. The four
vibe tabs never trigger a second fetch: they re-render from the one
`AnalysisResult` object the initial `/analyze` call returned.

## Notes

- Because the sample images are synthetic gradients/shapes, the sample flow's letter
  will read as an analysis "about a gradient" — this is expected and does not
  indicate a bug; see the PR description for the disclosure.
- The generative background's constraints (lens count/size buckets, no-overlap,
  parallax/drift/re-aperture/grain) are documented as non-regressable in
  `design/README.md`; `app.js`'s background section carries the same constraints in
  its own comments.
