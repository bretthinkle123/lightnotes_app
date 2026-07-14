# System architecture

## Overview

LightNotes is a single FastAPI process that serves both the API and the static
frontend. There is no database, no auth boundary, and no cloud infrastructure in
this feature — the only external integration is one outbound call per analysis to
the Anthropic Claude API. Analysis is stateless: uploaded image bytes live in memory
for the duration of one request and are discarded afterward; nothing is persisted.

## Components

- **Static SPA** (`app/static/`) — served by the same FastAPI app at `/` and
  `/static/*`. Build-free `React.createElement` UI (vendored React/ReactDOM UMD, no
  JSX/build step). Drives the `idle → analyzing → done` flow and posts uploads (or a
  bundled sample photo) to `/analyze`.
- **`GET /health`** (`app/routes/health.py`) — liveness probe, no dependency on the
  secrets facade or Claude; always `200`.
- **`POST /analyze`** (`app/routes/analyze.py`) — the core endpoint. Validates the
  request, resolves the Anthropic API key up front (fail-closed if unset), decodes
  the image, computes metrics, and calls the recipe service.
- **Decode** (`app/services/decode.py`) — the only module that hands untrusted
  upload bytes to a native decoder (Pillow for JPEG/PNG, rawpy/LibRaw for RAW).
  Enforces the byte-size and pixel-count caps **before** the expensive decode step,
  sanitizes the filename, and downscales to a bounded resolution.
- **Metrics** (`app/services/metrics.py`) — computes the four objective metrics
  (exposure, contrast, white balance, sharpness) from the decoded RGB array, once,
  locally. Its output — plain numbers — is the only thing that ever leaves the
  device.
- **Recipe** (`app/services/recipe.py`) — builds the Claude prompt from the metrics
  plus allowlisted shot context (never the image bytes, never the filename), and
  assembles the final `AnalysisResult` by adding server-controlled `file`/`date`
  fields Claude never sees.
- **Anthropic client** (`app/services/anthropic_client.py`) — the sole module that
  imports the `anthropic` SDK. One structured-output call
  (`client.messages.parse()`, model `claude-opus-4-8`) returns all four vibes in one
  response, so they stay coherent re-voicings of the same analysis.
- **Cross-cutting facades** (`app/config/secrets.py`, `app/logging/__init__.py`,
  `app/errors.py`, `app/middleware.py`) — the single reader of
  `ANTHROPIC_API_KEY`, the single structlog configuration point (with central
  redaction), the single error-envelope shape, and the edge middleware stack
  (request id/trace, security headers, CORS, and the IP-keyed rate limit on
  `/analyze`), respectively.

## Request / data flow

The frontend renders both the letter card and the clipboard text from the same
`AnalysisResult` object returned by `/analyze` (`renderLetter`/`recipeText` in
`app/static/app.js` both read `result.vibes[vibe].sections`), so switching vibe tabs
never re-fetches or recomputes anything.

```mermaid
flowchart TD
  user[User / Browser]
  subgraph client_boundary[Client trust boundary]
    ui[(Static SPA — served by app)]
  end
  subgraph server_boundary[FastAPI app — server trust boundary]
    health(GET /health)
    analyze(POST /analyze)
    decode(Decode + caps — app/services/decode.py)
    metrics(Metrics — local, computed once — app/services/metrics.py)
    recipe(Recipe service — app/services/recipe.py)
    secrets[(Secrets facade — app/config/secrets.py)]
    logs[(structlog stdout, redacted — app/logging)]
  end
  anthropic[Anthropic API — claude-opus-4-8]

  user -- HTTP GET / --> ui
  ui -- "GET /health (no key needed)" --> health
  ui -- "multipart: file + focal + light" --> analyze
  analyze -- bytes --> decode
  decode -- "RGB array (downscaled, capped)" --> metrics
  metrics -- "numbers only" --> recipe
  secrets -- "ANTHROPIC_API_KEY" --> recipe
  recipe -- "metrics + allowlisted shot context (TLS)" --> anthropic
  anthropic -- "structured 4-vibe recipe (one call)" --> recipe
  recipe -- AnalysisResult --> analyze
  analyze -- "JSON recipe, or a safe error envelope" --> ui
  analyze -. "requestId, metrics summary — never bytes/key" .-> logs
```

**Privacy property (stated in the plan, verified by security):** only the four
derived metrics and the allowlisted `focal`/`light` enums cross the outbound
boundary to Claude — the image bytes and the raw filename never do. The filename is
used solely for the header echo in the response, sanitized to an anchored charset
before it ever reaches the client or a log line.

## External integrations

- **Anthropic Claude** (`claude-opus-4-8`, via `app/services/anthropic_client.py`) —
  one structured-output call per `/analyze` request, bounded by an explicit ~60 s
  timeout. This is the only outbound network call the app makes.

## Not in scope for this feature

No database, no auth provider, no cloud infrastructure (no `infra/`, no container
image, no IaC), no persistence of any kind. See `.pipeline/plan.md`'s Threat Model
for the full STRIDE analysis of this request flow and `docs/decisions/` for the
retained design record.
