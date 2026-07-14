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

The `_redact` processor scrubs a fixed set of credential-shaped keys (`x-api-key`,
`authorization`, `api_key`, `anthropic_api_key`, `password`, `token`, `secret`,
`cookie`, case-insensitive) from every log record before it renders, so no call site
has to remember to redact a sensitive field itself. There is no cloud logging
backend wired in this feature — CloudWatch/X-Ray/Sentry are a deferred deploy-time
concern; this facade writes JSON to stdout only.
