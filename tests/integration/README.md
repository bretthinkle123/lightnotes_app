# tests/integration/

Tests that drive the real FastAPI app end-to-end via `httpx`/`TestClient`, with only
the Anthropic SDK call mocked.

## Modules

| File / module | Responsibility |
|---|---|
| `conftest.py` | `reset_analyze_rate_limiter` — an autouse fixture that clears `app/middleware.py`'s shared, process-lifetime `analyze_rate_limiter` before and after every integration test, so one test's `/analyze` burst can't leak rate-limit state into another. |
| `test_analyze.py` | The `POST /analyze` route end-to-end: happy path per image format, the fail-closed missing-key `503`, the adversarial input suite (oversized/pixel-bomb/corrupt/wrong-type/bad-enum/unknown-query-param), the no-file-write persistence check, a real-metrics-from-a-real-image check, and (feature-3) `photo_type` valid→200 with the genre phrase reaching the captured prompt, out-of-enum/injection-shaped→422 pre-Claude, and the omitted-field backward-compatible default. |
| `test_health.py` | `GET /health`'s key-independence, the `/analyze` rate-limit boundary (`429` + `Retry-After`) and `/health`'s exemption from it, and (live-findings fix) literal, constant-independent exact-set tests for the CSP `img-src`/`script-src`/`frame-src` directives parsed off a real response — pins the `blob:` (photo images) and `https://apis.google.com` + emulator origins (Firebase `signInWithPopup`) widenings so a future drift fails the suite instead of comparing against the constant it's meant to check. |
| `test_static_frontend.py` | The served `/` shell, `app.js`'s content-type and presence of the ported state-machine/background identifiers, both vendored React UMD builds loading with the right content-type, and (live-findings fixes) source-level regressions for the analyze→results completion gate (`_tryFinalizeAnalysis`, no `visibilitychange` dependence, the macrotask/`flushSync`/ticker-backstop hardening — feature-3 T4) and `fetchWithTimeout`'s `AbortController` deadlines. **feature-3:** asserts the `[Type ▾]` pill (`PHOTO_TYPES`, state-only selection, `photo_type` in the outgoing FormData) and the FULL removal of the "Try a sample photo" capability — no `SAMPLES`/`selectSample`/`runSelectedSample`/`renderSampleDropdown`/`renderSampleRunAffordance`/`curSample`/`sampleKey` anywhere in `app.js`, and `/static/samples/*` now 404s (the bundled sample JPEGs were deleted). |

## Relationships

These tests import the real `app.main:app` (no route/service is swapped for a
fake) — only `app/services/anthropic_client.py`'s Claude call is mocked, so a pass
here means the real decode → metrics → recipe pipeline works, not just that each
piece works in isolation. `conftest.py`'s fixture exists specifically because
`app/middleware.py`'s rate limiter is module-level shared state across the whole
test session.
