# app/

The LightNotes FastAPI backend package (entrypoint `app.main:app`). Wires together
the edge middleware, the error envelope, the two routes, and the static SPA into one
process — there is no separate frontend server.

## Modules

| File / module | Responsibility |
|---|---|
| `main.py` | FastAPI app construction: registers middleware, error handlers, the `health`/`analyze` routers, and mounts `app/static/` at `/static`; serves `index.html` at `/`. |
| `middleware.py` | Edge middleware stack: request id/trace binding, security headers, CORS, the Tier-1 IP-keyed rate limit on `/analyze` + `/rerun`, and (Feature 2) the Tier-2 per-uid throttle (`require_user_quota`), declared `Depends(require_auth)`-after so it keys on a real principal. |
| `errors.py` | The single error-envelope facade — every exception in the app terminates in one response shape, `{"error": {"code", "message", "requestId"}}`. |
| `schemas.py` | Pydantic models for the `/analyze` and `/rerun` boundaries: the input `AnalyzeForm` (allowlisted `focal`/`light`/`photo_type`) and the output `RecipeResponse`/`AnalysisResult` (the exact shape Claude's structured output — and the route's response — is constrained to). `RerunRequest` (feature-5) reuses the SAME `PhotoTypeHint` constant `AnalyzeForm` uses for its own `photo_type` field, so the two entry points' allowlists cannot silently drift apart. |
| `auth/` | The Firebase Auth facade (runs against the local emulator) — `require_auth`, the FastAPI dependency every protected route mounts (`/analyze`, every `/api/photos/*` route, `/api/account`). See `app/auth/README.md`. |
| `config/` | Configuration facades — currently just the secrets facade. See `app/config/README.md`. |
| `db/` | The local SQLite connection factory (lazy, per-connection `PRAGMA foreign_keys=ON`, idempotent schema bootstrap). See `app/db/README.md`. First real callers are `app/services/budget.py` (the daily cap) and `app/services/photos.py` (persist-on-analyze). |
| `logging/` | The structlog logger facade (single configuration point, central redaction). See `app/logging/README.md`. |
| `routes/` | The HTTP routes: `GET /health`, `POST /analyze`, `GET/POST/DELETE /api/photos*` (history, detail, image, re-run, delete), `DELETE /api/account`. See `app/routes/README.md`. |
| `services/` | The business logic behind every route: decode, metrics, recipe/prompt-building, the Anthropic SDK facade, the Claude daily-call budget, local blob storage, the `photos`/`results` persistence layer, and re-run orchestration. See `app/services/README.md`. |
| `static/` | The build-free frontend served by this app — the analyze flow (SCREEN-1/2/3) plus the Feature 2 account/history screens (sign-in, history, detail, account) behind a `view` state machine. See `app/static/README.md`. |

## Relationships

`main.py` is the only module that assembles the others — routes never construct
their own middleware or error handling, they inherit it by being registered on the
app. `routes/analyze.py` is the orchestrator for a request: it calls `services/`
modules in a fixed order (secrets resolution → decode → metrics → recipe), and every
failure path raises a domain error that `errors.py`'s app-wide handlers convert into
the one response shape.

**Facade rule (code-standards / secrets-management):** three things in this app have
exactly one legitimate entry point, and other code must go through it rather than
duplicating the concern:

- Reading the `ANTHROPIC_API_KEY` secret → `app/config/secrets.py::get_secret()`
  only.
- Configuring/emitting structured logs → `app/logging/__init__.py::get_logger()`
  only.
- Building an error response → `app/errors.py::build_error_envelope()` (and the
  registered exception handlers) only.
- Verifying an identity token → `app/auth/firebase.py::verify_id_token()` (via
  `app/auth/guards.py::require_auth`) only — no route or service imports
  `firebase_admin` directly.

## Notes

- `POST /analyze` now requires auth and persists: a successful call stores the
  uploaded blob (`app/services/blobs.py`) plus a `photos` row and a `results`
  row (`app/services/photos.py`), all owned by the caller's verified Firebase
  uid. A failed Claude call stores nothing; a row-commit failure after a
  successful blob write unlinks that blob before the error propagates. `GET
  /health` still touches neither the DB nor auth — both remain lazy by
  construction, so it still boots and answers 200 with nothing configured
  (AC1), even though `/analyze` now has real dependencies once it's actually
  called.
- `ANTHROPIC_API_KEY` is the only runtime secret; `/health` is reachable without it,
  `/analyze` fails closed with a `503` envelope when it is unset.
- SQLite has no row-level security. `app/services/photos.py` is the
  compensating control: every DB-touching function takes `owner_uid` as a
  mandatory first parameter and no unscoped accessor exists, enforced by an
  AST tree-scan (`tests/test_pagination.py`), not just convention.
