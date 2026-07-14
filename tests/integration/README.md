# tests/integration/

Tests that drive the real FastAPI app end-to-end via `httpx`/`TestClient`, with only
the Anthropic SDK call mocked.

## Modules

| File / module | Responsibility |
|---|---|
| `conftest.py` | `reset_analyze_rate_limiter` — an autouse fixture that clears `app/middleware.py`'s shared, process-lifetime `analyze_rate_limiter` before and after every integration test, so one test's `/analyze` burst can't leak rate-limit state into another. |
| `test_analyze.py` | The `POST /analyze` route end-to-end: happy path per image format, the fail-closed missing-key `503`, the adversarial input suite (oversized/pixel-bomb/corrupt/wrong-type/bad-enum/unknown-query-param), the no-file-write persistence check, and a real-metrics-from-a-real-image check. |
| `test_health.py` | `GET /health`'s key-independence, the `/analyze` rate-limit boundary (`429` + `Retry-After`) and `/health`'s exemption from it, and the `/openapi.json` served-schema check (AC14). |
| `test_static_frontend.py` | The served `/` shell, `app.js`'s content-type and presence of the ported state-machine/background identifiers, both vendored React UMD builds loading with the right content-type, and the bundled sample photos being genuinely decodable JPEGs. |

## Relationships

These tests import the real `app.main:app` (no route/service is swapped for a
fake) — only `app/services/anthropic_client.py`'s Claude call is mocked, so a pass
here means the real decode → metrics → recipe pipeline works, not just that each
piece works in isolation. `conftest.py`'s fixture exists specifically because
`app/middleware.py`'s rate limiter is module-level shared state across the whole
test session.
