# app/logging/

The single structlog logger facade. Every other module imports `get_logger()` from
here; nothing else configures structlog directly.

## Modules

| File / module | Responsibility |
|---|---|
| `__init__.py` | Configures structlog once at import time (structured JSON to stdout, request-context binding via `structlog.contextvars`, a central `_redact` processor) and exposes `get_logger()`. |

## Relationships

`get_logger()` is called from `app/main.py`, `app/errors.py`, `app/middleware.py`,
and `app/routes/analyze.py` (indirectly, via the modules it orchestrates) — all
logging in the app goes through this one bound logger rather than each module
configuring its own.

The `_redact` processor scrubs sensitive data two ways before a log line renders:
by **field name** — a fixed set of credential-shaped keys (`x-api-key`,
`authorization`, `api_key`, `anthropic_api_key`, `password`, `token`, `secret`,
`cookie`, case-insensitive) — and by **value shape** — any substring matching
`sk-ant-[A-Za-z0-9_-]{20,}` is scrubbed out of any string value, including the
rendered message itself. The value-shape pass exists because field-name matching
alone misses a key interpolated directly into a message string (e.g.
`log.error(f"call failed with {key}")`), which the operator named as the #1 risk
in a public repo. No call site has to remember either kind of redaction itself.
There is no cloud logging backend wired in this feature — CloudWatch/X-Ray/Sentry
are a deferred deploy-time concern; this facade writes JSON to stdout only.
