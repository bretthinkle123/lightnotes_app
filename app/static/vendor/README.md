# app/static/vendor/

Vendored, same-origin, production-minified third-party JS — no CDN, so the app's
CSP can stay `script-src 'self'`. Every build ships a `.sha256` sidecar (checked
manually on update; there is no build step to verify it automatically) instead of
inline Subresource Integrity hashes, since these are served same-origin, not from
an external origin SRI protects against.

## Modules

| File | Responsibility |
|---|---|
| `react.production.min.js`, `react-dom.production.min.js` | React/ReactDOM 18.3.1 production UMD builds — the whole frontend (`app/static/app.js`) is authored in plain `React.createElement` against these, no JSX/build step. |
| `firebase-app-compat.js`, `firebase-auth-compat.js` | Firebase JS SDK 12.15.0 compat builds (Feature 2). `app.js` calls `auth.useEmulator('http://127.0.0.1:9099')` immediately after loading these, so they never talk to real Firebase/Google — see `app/static/README.md`'s Auth notes and the root `README.md`'s `make auth` step. |
| `*.sha256` | One sidecar per vendored file — the pinned hash of the exact build in the tree, so an update is a deliberate, reviewable diff rather than a silent drop-in replacement. |

## Relationships

`app/static/index.html` loads these UMD builds, then `app.js`, in that fixed
order (React/ReactDOM before Firebase before app code) — see `app/static/README.md`
for the full load order and how `app.js` uses each. Nothing in this directory has
its own logic; it is purely vendored dependency code.
