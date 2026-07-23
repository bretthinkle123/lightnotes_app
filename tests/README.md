# tests/

The test suite for the `app` package, following the plan's `pyramid` strategy: unit
tests for pure logic, integration tests through the real FastAPI app (Claude
mocked), and Hypothesis property tests for the boundary-input functions with a
large/adversarial input domain.

## Modules

| File / module | Responsibility |
|---|---|
| `conftest.py` | Shared fixtures (e.g. `tiny_jpeg_bytes`) used across the top-level unit test files. Since Feature 2, also the autouse DB-isolation fixture — patches `app.db._resolve_db_path` so an unset `LIGHTNOTES_DB_PATH` resolves to `:memory:` during tests, never the repo's real `var/lightnotes.db` (hardened further in `test_db_isolation.py`, see below). |
| `test_decode.py` | Unit tests for `app/services/decode.py`: format decoding (JPEG/PNG for real, RAW via a monkeypatched `rawpy.imread` — see `conftest.py`'s RAW fixture note), the byte-size/pixel caps, and the filename sanitizer's hand-picked adversarial cases. |
| `test_metrics.py` | Unit tests for `app/services/metrics.py` with discriminating synthetic inputs (uniform gray, sharp-vs-blurred edges, warm/cool/green/magenta color casts) — behavioral assertions (sign/ordering/bounds), matching the Q1 deviation note that the reference implementation's exact constants were not available. |
| `test_recipe.py` | Unit tests for `app/services/recipe.py`: the Anthropic facade is called exactly once per analysis, the assembled result carries all four vibe keys, and (feature-3) the `photo_type` genre phrase appears in the user prompt for a non-`auto` value and is omitted for `auto`, the four `EDITING_STYLE_CONTEXT` markers are present in the system prompt, and the filename/bytes privacy invariant holds with a `photo_type` hint present. |
| `test_anthropic_client.py` | Unit tests for `app/services/anthropic_client.py`'s call construction. |
| `test_schemas.py` | Unit tests for the Pydantic models in `app/schemas.py`. |
| `test_secrets.py` | Unit tests for `app/config/secrets.py::get_secret()`. |
| `test_logging.py` | Unit tests for `app/logging/__init__.py`'s redaction processor. |
| `test_errors.py` | Unit tests for `app/errors.py`'s envelope builder, including (Feature 2) the `DatabaseUnavailableError` → `storage_unavailable` 503 mapping. |
| `test_main.py` | App-import and `GET /health` sanity checks (backs AC12's `import app.main` contract), plus README-documentation sync checks: the run command, `make auth`/BYO-key/daily-cap/delete-var/unencrypted notes, and (live-findings fix) the `FIREBASE_AUTH_EMULATOR_HOST` line + the sign-in-needs-internet honesty note — asserted in both `.pipeline/smoke.env`-present (sync) and CI/clean-checkout modes. |
| `test_dependency_pins.py` | Pin-guard test added during the pillow CVE remediation — asserts the installed `PIL.__version__` matches the exact pin in `pyproject.toml`. |
| `test_auth_guards.py` | Unit tests for the auth facade (`app/auth/firebase.py`, `app/auth/guards.py`) — the no-bypass-mode tree-scan (AC12), the keyless/demo-project config (AC13), and `verify_id_token` boundary cases the integration suite doesn't reach directly (missing/non-numeric `exp`). |
| `test_blobs.py` | Unit tests for `app/services/blobs.py` — path-traversal-safe path construction (AC27), atomic write/idempotent delete, and owner-directory removal (delete-account's cascade). |
| `test_budget.py` | Unit tests for `app/services/budget.py` — the daily Claude call cap's fail-closed config parse and atomic reservation (AC8/AC10/AC11), plus the AC37 SDK-chokepoint structural guarantee. |
| `test_db.py` | Unit tests for `app/db/__init__.py`'s connection factory itself — the fail-closed `DatabaseUnavailableError` path and `transaction()`'s commit/rollback semantics (branches that need a deliberately broken connection). |
| `test_db_isolation.py` | (Live-findings fix, finding 6) Regression tests proving the test suite can never leak into the developer's real `var/lightnotes.db`: `_resolve_db_path` never yields the repo default during a test (asserts `== ':memory:'`), and an autouse `_forbid_real_var_writes` guard fails any test that creates/modifies the real `var/` tree. |
| `test_key_secrecy.py` | Guards the operator's #1 named risk (the Anthropic key leaking from a public repo) plus the schema-level guarantee that no credential/PII is stored (AC30); also the sole-key-reader tree-scan and the committed-secret-material scan (AC2/AC5). |
| `test_logging_redaction.py` | Tests for the `sk-ant-` value-shape log scrubber (AC4) and the logging-conventions event-set/levels/fields check (AC35), including the `claude.budget.exceeded`/`claude.budget.error` event coverage added during code-review remediation. Fixture key literals are built at runtime (`_fake_key_shape()`), not committed as source literals, so the file itself never trips the secrets tree-scan. |
| `test_middleware.py` | Unit-level regression tests for `app/middleware.py` — the request-context correlation-id logging, the in-process rate limiter's memory bounding, and (live-findings fix) literal, constant-independent exact-set tests for the CSP `img-src`/`script-src`/`frame-src` directives parsed off a real response, so a header drift fails the suite rather than self-ratifying against the constant it's supposed to check. |
| `test_pagination.py` | Structural (tree-scan) tests for `app/services/photos.py` — the ONLY module that may emit SQL against `photos`/`results` (AC15/AC26/AC38), plus the pagination-specific behavioral tests (cursor round-trip, invalid-cursor rejection). |
| `test_photos.py` | Unit tests for `app/services/photos.py`'s config parsing — the fail-closed `LIGHTNOTES_MAX_PHOTOS_PER_USER` parse. |
| `test_version_bound.py` | Unit test for the 2-version eviction arithmetic (`app/services/photos.py::add_result_version_evicting_oldest`, AC18), isolated from the HTTP/Claude-call layers. |
| `integration/` | Tests through the real FastAPI app via `httpx`/`TestClient`, Claude mocked. See `tests/integration/README.md`. |
| `property/` | Hypothesis property-based tests. See `tests/property/README.md`. |

## Relationships

Unit tests exercise one module in isolation; integration tests drive the real
`/analyze`/`/health` routes end-to-end (decode → metrics → recipe, with only the
Anthropic SDK call mocked) to prove the modules compose correctly. Property tests
target the same boundary functions `test_decode.py` covers with hand-picked
examples, but over a generated input domain, so the two suites are complementary,
not redundant.
