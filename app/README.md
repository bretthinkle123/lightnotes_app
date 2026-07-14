# app/

The LightNotes FastAPI backend package (entrypoint `app.main:app`). Wires together
the edge middleware, the error envelope, the two routes, and the static SPA into one
process — there is no separate frontend server.

## Modules

| File / module | Responsibility |
|---|---|
| `main.py` | FastAPI app construction: registers middleware, error handlers, the `health`/`analyze` routers, and mounts `app/static/` at `/static`; serves `index.html` at `/`. |
| `middleware.py` | Edge middleware stack: request id/trace binding, security headers, CORS, and the Tier-1 IP-keyed rate limit on `/analyze`. |
| `errors.py` | The single error-envelope facade — every exception in the app terminates in one response shape, `{"error": {"code", "message", "requestId"}}`. |
| `schemas.py` | Pydantic models for the `/analyze` boundary: the input `AnalyzeForm` (allowlisted `focal`/`light`) and the output `RecipeResponse`/`AnalysisResult` (the exact shape Claude's structured output — and the route's response — is constrained to). |
| `config/` | Configuration facades — currently just the secrets facade. See `app/config/README.md`. |
| `logging/` | The structlog logger facade (single configuration point, central redaction). See `app/logging/README.md`. |
| `routes/` | The two HTTP routes, `GET /health` and `POST /analyze`. See `app/routes/README.md`. |
| `services/` | The business logic behind `/analyze`: decode, metrics, recipe/prompt-building, and the Anthropic SDK facade. See `app/services/README.md`. |
| `static/` | The build-free frontend served by this app. See `app/static/README.md`. |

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

## Notes

- No persistence: nothing under `app/` writes to a database, cache, queue, or disk.
  Uploaded bytes are held in memory for one request only.
- `ANTHROPIC_API_KEY` is the only runtime secret; `/health` is reachable without it,
  `/analyze` fails closed with a `503` envelope when it is unset.
