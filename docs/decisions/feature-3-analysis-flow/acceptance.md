---
feature: feature-3-analysis-flow
criteria_total: 10
delegated_criteria: []
test_strategy: pyramid
---

# Acceptance criteria — feature-3-analysis-flow

Downstream definition-of-done. Implementation builds to these IDs; testing maps each
to a test (`criteria_covered`). Criteria are feature-behavioral and traceable; no
criterion is delegated to security (the `photo_type` validation is directly tested,
not left to reconciliation). CLAUDE.md's standing done-definition (smoke, security
report clean, ≥80% coverage, docs, PR description) is enforced by the pipeline gates,
not re-listed here.

| ID | Criterion | File / layer | How verified |
|----|-----------|--------------|--------------|
| AC1 | Selecting a photo-type hint (portrait / scenic portrait / landscape / auto) only sets `state.photoType` and closes the menu — it NEVER fetches, decodes, or starts a paid `/analyze` call. A mere hint pick spends no money. | `app/static/app.js` (type-hint handler) | Playwright `e2e/photo-type-hint.spec.js`: select a type, assert **no** `/analyze` network request fired. Source-level: `tests/integration/test_static_frontend.py` asserts the type-select handler sets state only (no `runAnalysis`/`fetch`). |
| AC2 | `POST /analyze` accepts a `photo_type` form field constrained to the allowlist `{auto, portrait, scenic, landscape}`; a valid value → 200, an out-of-enum value → 422 validation envelope raised **before** any decode/metrics/Claude work (VALIDATION criterion for the `/analyze` input surface). Existing `file`/`focal`/`light`/unknown-query validation unchanged. | `app/schemas.py`, `app/routes/analyze.py` | `tests/integration/test_analyze.py`: `photo_type="portrait"` → 200; `photo_type="not-a-type"` (and an injection-shaped payload) → 422 with `validation_failed`, Claude never called. `tests/test_schemas.py`: `AnalyzeForm` allowlist accept/reject. |
| AC3 | The photo-type hint flows into the Claude **user** prompt server-side: a non-`auto` value appears as a genre phrase (e.g. "photo type: portrait"); `auto` omits it. | `app/services/recipe.py` (`_describe_shot_context` / `_build_user_prompt`) | `tests/test_recipe.py`: capture the user prompt for `photo_type="portrait"` → phrase present; for `auto` → absent. Integration echo in `tests/integration/test_analyze.py` (captured prompt). |
| AC4 | The built-in editing-style context (natural / high-contrast / cinematic / film·vintage, each with what it optimizes toward) is present in the Claude **system** prompt; the privacy invariant (no filename, no image bytes in either prompt) is preserved. | `app/services/recipe.py` (`EDITING_STYLE_CONTEXT` in `SYSTEM_PROMPT`) | `tests/test_recipe.py`: system prompt contains the four style markers; the existing "filename/bytes never in system+user prompt" assertions still pass. |
| AC5 | The frontend attaches `photo_type` to the `/analyze` FormData for **both** real-upload entry paths (file-input upload, drag-drop). | `app/static/app.js` (`runAnalysis` FormData) | Source-level: `tests/integration/test_static_frontend.py` asserts `formData.append('photo_type'`. Behavioral: `e2e/photo-type-hint.spec.js` asserts the intercepted `/analyze` request body carries the selected `photo_type`. |
| AC6 | The "Try a sample photo" capability is fully removed (operator O1): no sample dropdown or CTA renders in the UI; `app/static/app.js` contains no `SAMPLES` bank, `selectSample`, `runSelectedSample`, `renderSampleDropdown`, or `renderSampleRunAffordance`; the three bundled sample assets are deleted so no `/static/samples/*` is served. The type hint has no interaction with samples. | `app/static/app.js`, `app/static/samples/*` (deleted) | Source-level: `tests/integration/test_static_frontend.py` asserts the sample symbols are absent from `app.js` and the old sample-serving/sample-gating tests are gone; a request to `/static/samples/portrait.jpg` → 404. Behavioral: no sample control renders on the home screen (`e2e/photo-type-hint.spec.js`). |
| AC7 | On a successful analysis whose response arrives AFTER the minimum-animation floor (`MIN_ANALYZE_ANIMATION_MS`, the real slow path), the results screen appears automatically — no tab-switch, no visibility nudge, no user action — within a bounded time (≤ 2s after the response settles). | `app/static/app.js` (completion-handoff hardening) | Playwright `e2e/analyze-handoff.spec.js`: `/analyze` stubbed to respond after ~2500ms with animation **enabled** and **no** visibility manipulation (photo supplied via an in-memory buffer to the file input); assert the results screen (letter card) renders within the bound. This is the discriminating slow-path shape the prior source-level test could not exercise. |
| AC8 | An `/analyze` failure (503 missing-key, 429, timeout, network) exits the spinner into the visible inline error state (never an indefinite spinner). | `app/static/app.js` (`runAnalysis` `.catch`) | Playwright `e2e/analyze-handoff.spec.js`: `/analyze` stubbed 503 → inline error state visible; source-level abort/error markers retained in `tests/integration/test_static_frontend.py`. |
| AC9 | A real browser-level (Playwright) regression lane exists and runs deterministically: it stubs exactly the two external boundaries (Firebase Auth SDK global + `/analyze`), supplies the analyzed photo via an in-memory buffer (no shipped asset), requires no Firebase emulator and no paid key, and exercises the real `app.js` under the real generative-background animation. | `e2e/`, `playwright.config.js`, `package.json`, `Makefile` (`e2e` target) | `make e2e` (or `npx playwright test`) runs the specs green; config boots `uvicorn app.main:app` via `webServer`; `tests_by_type.e2e` recorded in `test-results.json`. |
| AC10 | The `/analyze` cost/abuse controls remain in force with no new bypass (RATE-LIMIT criterion for the input surface): Tier-1 IP throttle, Tier-2 per-uid throttle, and the fail-closed daily global cap still apply — the new `photo_type` field adds no new endpoint or unthrottled path. | `app/middleware.py`, `app/services/budget.py` (unchanged) | Existing regressions stay green: `tests/integration/test_rate_limit_tier2.py` (per-uid bucket independence), `tests/integration/test_daily_cap.py` (fail-closed cap). No new endpoint introduced. |

## Notes

- PROJECT.md/CLAUDE.md declare no explicit per-feature acceptance list for this change;
  AC1–AC10 are derived from the operator brief's two stated changes and their required
  outcomes (type hint → prompt + **sample capability removed**; auto-advance-to-results
  + visible errors + a real browser regression test).
- **Revision (2026-07-22, operator O1):** the "Try a sample photo" capability was cut
  entirely. **AC6 was repurposed in place** (not renumbered — `criteria_total` stays 10)
  from "sample remains available as a decoupled action" to "sample capability is fully
  removed"; **AC5** was narrowed from three entry paths (incl. sample run) to the two
  real-upload paths; **AC7/AC9** now note the E2E photo comes from an in-memory buffer
  rather than a bundled sample asset. AC1–AC4, AC8, AC10 are unchanged.
- **Input-surface accountability:** `POST /analyze` is the single input surface this
  feature touches. Its VALIDATION criterion is AC2 (+ the validation-contract table in
  `plan.md`); its RATE-LIMIT criterion is AC10 (existing tiers, not a waiver). No new
  input source is added.
- **No `data_protection` / `migration` / `audit_trail` / `data_lifecycle` criteria:**
  nothing new is stored (`photo_type` is request-scoped), no migration is added, and no
  regulated-record access path changes.
