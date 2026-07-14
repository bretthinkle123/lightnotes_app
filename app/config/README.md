# app/config/

Configuration facades. Currently holds the one runtime credential this app
consumes.

## Modules

| File / module | Responsibility |
|---|---|
| `secrets.py` | `get_secret(name)` — the only module in the codebase that reads a runtime credential from the environment. Raises `SecretNotConfiguredError` if the named secret is absent or blank. |

## Relationships

`get_secret()` is a facade: every caller that needs `ANTHROPIC_API_KEY` (currently
`app/routes/analyze.py` and `app/services/anthropic_client.py`) goes through it
instead of reading `os.environ` directly, so credential access has one auditable
choke point and can be swapped for a production secrets store (AWS Secrets
Manager / SSM) without touching call sites. For this personal-use deployment it
reads from the process environment.

Non-secret runtime config (e.g. `ALLOWED_ORIGINS`, `LOG_LEVEL`, `SERVICE_NAME`) is
read directly from the environment at its point of use (`app/middleware.py`,
`app/logging/__init__.py`) rather than through this facade — `get_secret()`'s
fail-loud behavior is specifically for credentials, not ordinary config with a safe
default.
