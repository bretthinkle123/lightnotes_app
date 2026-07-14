# app/routes/

The two HTTP routes this app exposes.

## Modules

| File / module | Responsibility |
|---|---|
| `health.py` | `GET /health` — the liveness probe / smoke-check target. Key-independent: no secrets facade call, no Claude call, always `200 {"status":"ok"}`. |
| `analyze.py` | `POST /analyze` — the core endpoint. Validates the request (unknown query params, allowlisted `focal`/`light`), resolves `ANTHROPIC_API_KEY` up front (fail-closed before any decode/metric work), decodes the upload, computes metrics, and delegates to the recipe service. |

## Relationships

Both routers are included on the app in `app/main.py`; neither route builds its own
error responses or middleware — failures raise a domain error (from
`app/services/decode.py` or `app/errors.py`'s `AnalysisUnavailable`) that the
app-wide handlers registered in `app/errors.py` convert into the single envelope
shape. `analyze.py` is the orchestrator for the request-scoped call sequence into
`app/services/`: `decode.decode_image` → `metrics.compute_metrics` →
`recipe.generate_analysis`, in that fixed order — the API key is resolved before any
of those three so a missing key never triggers wasted decode/metric work.
