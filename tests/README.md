# tests/

The test suite for the `app` package, following the plan's `pyramid` strategy: unit
tests for pure logic, integration tests through the real FastAPI app (Claude
mocked), and Hypothesis property tests for the boundary-input functions with a
large/adversarial input domain.

## Modules

| File / module | Responsibility |
|---|---|
| `conftest.py` | Shared fixtures (e.g. `tiny_jpeg_bytes`) used across the top-level unit test files. |
| `test_decode.py` | Unit tests for `app/services/decode.py`: format decoding (JPEG/PNG for real, RAW via a monkeypatched `rawpy.imread` — see `conftest.py`'s RAW fixture note), the byte-size/pixel caps, and the filename sanitizer's hand-picked adversarial cases. |
| `test_metrics.py` | Unit tests for `app/services/metrics.py` with discriminating synthetic inputs (uniform gray, sharp-vs-blurred edges, warm/cool/green/magenta color casts) — behavioral assertions (sign/ordering/bounds), matching the Q1 deviation note that the reference implementation's exact constants were not available. |
| `test_recipe.py` | Unit tests for `app/services/recipe.py`: the Anthropic facade is called exactly once per analysis, and the assembled result carries all four vibe keys. |
| `test_anthropic_client.py` | Unit tests for `app/services/anthropic_client.py`'s call construction. |
| `test_schemas.py` | Unit tests for the Pydantic models in `app/schemas.py`. |
| `test_secrets.py` | Unit tests for `app/config/secrets.py::get_secret()`. |
| `test_logging.py` | Unit tests for `app/logging/__init__.py`'s redaction processor. |
| `test_errors.py` | Unit tests for `app/errors.py`'s envelope builder. |
| `test_main.py` | App-import and `GET /health` sanity checks (backs AC12's `import app.main` contract). |
| `test_dependency_pins.py` | Pin-guard test added during the pillow CVE remediation — asserts the installed `PIL.__version__` matches the exact pin in `pyproject.toml`. |
| `integration/` | Tests through the real FastAPI app via `httpx`/`TestClient`, Claude mocked. See `tests/integration/README.md`. |
| `property/` | Hypothesis property-based tests. See `tests/property/README.md`. |

## Relationships

Unit tests exercise one module in isolation; integration tests drive the real
`/analyze`/`/health` routes end-to-end (decode → metrics → recipe, with only the
Anthropic SDK call mocked) to prove the modules compose correctly. Property tests
target the same boundary functions `test_decode.py` covers with hand-picked
examples, but over a generated input domain, so the two suites are complementary,
not redundant.
