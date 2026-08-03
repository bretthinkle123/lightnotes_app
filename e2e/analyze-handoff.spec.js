// e2e/analyze-handoff.spec.js — the analyze -> results/error handoff
// (feature-3-analysis-flow, plan.md "Frontend §4" + AC7/AC8).
//
// T3 (root-cause task): the stall-repro spec below was written and run
// BEFORE any handoff change existed, to CONFIRM (or refute) the leading
// hypothesis — that a real, SLOW response (arriving after
// `MIN_ANALYZE_ANIMATION_MS`) exercises a promise-continuation completion
// path a prior source-level test could never observe. Across three tested
// conditions (this spec alone, run 6x; a genuinely backgrounded tab; an 8x
// CPU throttle) the stall did NOT reproduce — see `.pipeline/debug-notes.md`'s
// 2026-07-22 T3 entry. The spec stayed GREEN through T3.
//
// T4 (this segment): applies plan.md's completion-handoff hardening
// (macrotask + `ReactDOM.flushSync` + a bounded ticker self-heal backstop)
// as DEFENSE-IN-DEPTH for the still-unconfirmed mechanism above — this spec
// remains the PERMANENT regression guard for that scenario, not proof the
// hardening "fixed" something this harness ever showed was broken.
//
// T4 also adds the error-path specs below. Debug-notes.md's 2026-07-22 T4
// entry records a SEPARATE diagnostic finding: a delayed 503 and a delayed
// network failure were both tested against the PRE-EXISTING `.catch`
// handler (before any T4 code change) and neither stranded the spinner —
// the error path already exits into the visible inline error state
// regardless of timing, because `.catch` fires unconditionally and does not
// depend on the completion gate at all. These specs are recorded as a
// genuine, valuable regression guard for that already-correct behavior, not
// as proof of a new fix.
//
// This lane stubs EXACTLY the two external boundaries a real signed-in
// analysis touches — the Firebase Auth SDK global and the `/analyze` fetch
// — and lets every other line of the real, unmodified app.js run: real
// routing, real static assets, the real generative-background animation
// (deliberately left ENABLED — prefers-reduced-motion is never forced in
// this file), and the real idle -> analyzing -> done/error state machine.
// No visibility/focus manipulation anywhere in this file — every handoff
// must fire entirely on its own.
//
// T9 (feature-4-sonnet-panel-sharpness): the spinner-visible/spinner-gone
// probe text was re-pointed from the old cycling ticker string ('Opening
// photo.jpg…') to the new STATIC headline ('Analyzing uploaded image').
// This genuinely strengthens every `toHaveCount(0)` assertion below: the
// old probe text self-cleared on its own every 750ms as the ticker cycled,
// so those checks could pass even if the analyzing stage never actually
// exited (the text was just mid-cycle-absent). The static headline is
// present for exactly the analyzing stage's duration, so its absence now
// means the stage genuinely exited.
const { test, expect } = require('@playwright/test');
const { stubFirebaseAuth, stubAnalyze, tinyJpegBuffer, buildAnalysisResult } = require('./helpers');

// The minimum-animation floor app.js enforces (MIN_ANALYZE_ANIMATION_MS) —
// duplicated here (not imported; app.js is a build-free UMD script, not a
// module) so this spec can assert its stub delay is genuinely ABOVE it,
// which is the whole point of the stall repro (the slow path, not the fast
// one the prior source-level test already covered).
const MIN_ANALYZE_ANIMATION_MS = 1400;
const ANALYZE_STUB_DELAY_MS = 2500;

/** Uploads the in-memory test photo via the hidden file input — the same
    real-upload code path (`handleFileInputChange`) every spec in this file
    exercises. */
async function uploadTestPhoto(page) {
  const fileInput = page.locator('input[type="file"]');
  await fileInput.setInputFiles({
    name: 'photo.jpg',
    mimeType: 'image/jpeg',
    buffer: tinyJpegBuffer()
  });
}

test.describe('analyze -> results handoff', () => {
  test('a SLOW /analyze response still auto-advances to results with no visibility manipulation', async ({ page }) => {
    // The discriminating shape: the stubbed response arrives strictly AFTER
    // MIN_ANALYZE_ANIMATION_MS, so the minimum-animation timer fires FIRST
    // and no-ops, forcing the finalize to be triggered from the fetch
    // `.then` promise continuation — plan.md's leading root-cause
    // hypothesis for the operator's repro ("stall reproduced with a working
    // key" => a real, slow call => this exact path). UNCONFIRMED per
    // debug-notes.md — this spec is the permanent regression guard either way.
    expect(ANALYZE_STUB_DELAY_MS).toBeGreaterThan(MIN_ANALYZE_ANIMATION_MS);

    await stubFirebaseAuth(page);
    await stubAnalyze(page, { delayMs: ANALYZE_STUB_DELAY_MS, resultBody: buildAnalysisResult() });

    await page.goto('/');
    await expect(page.locator('[data-screen-label="Home"]')).toBeVisible();

    await uploadTestPhoto(page);

    // The spinner shows almost immediately (well before the stubbed
    // response settles) — proves the analyzing stage actually started.
    await expect(page.getByText('Analyzing uploaded image')).toBeVisible({ timeout: 2000 });

    // The required behavioral contract (AC7): the moment the response is
    // ready the screen switches to results automatically — no tab-switch,
    // no visibility nudge, no user action anywhere in this spec. Bounded at
    // the stub delay plus AC7's own "<=2s after the response settles"
    // allowance, plus slack for real browser render/animation time.
    await expect(page.locator(`[data-screen-label="Results — editor's note"]`)).toBeVisible({
      timeout: ANALYZE_STUB_DELAY_MS + 4000
    });
  });
});

test.describe('analyze -> error handoff (AC8)', () => {
  test('a FAST 503 (missing key) exits the spinner into the visible inline error state', async ({ page }) => {
    await stubFirebaseAuth(page);
    await stubAnalyze(page, {
      errorStatus: 503,
      errorBody: {
        error: {
          code: 'analysis_unavailable',
          message: 'ANTHROPIC_API_KEY is not configured; analysis cannot proceed.',
          requestId: 'e2e-fast-503'
        }
      }
    });

    await page.goto('/');
    await expect(page.locator('[data-screen-label="Home"]')).toBeVisible();
    await uploadTestPhoto(page);

    // The backend's own safe error.message is shown verbatim (never a raw
    // exception/internal detail) — app/errors.py's envelope contract.
    await expect(page.getByText('ANTHROPIC_API_KEY is not configured; analysis cannot proceed.')).toBeVisible({
      timeout: 5000
    });
    // Never an indefinite spinner: the analyzing status text is gone.
    await expect(page.getByText('Analyzing uploaded image')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Try another photo' })).toBeVisible();
  });

  test('a SLOW 503 (arriving after the min-animation floor) still exits the spinner into the visible error state', async ({ page }) => {
    // The discriminating case debug-notes.md's T4 entry investigated first:
    // a 503 that settles AFTER MIN_ANALYZE_ANIMATION_MS, the same timing
    // shape as the stall-repro spec above — but on the error branch, which
    // never depends on the two-condition completion gate at all (`.catch`
    // fires unconditionally). Recorded as a regression guard for that
    // already-correct behavior.
    await stubFirebaseAuth(page);
    await stubAnalyze(page, {
      delayMs: ANALYZE_STUB_DELAY_MS,
      errorStatus: 503,
      errorBody: {
        error: {
          code: 'analysis_unavailable',
          message: 'ANTHROPIC_API_KEY is not configured; analysis cannot proceed.',
          requestId: 'e2e-slow-503'
        }
      }
    });

    await page.goto('/');
    await expect(page.locator('[data-screen-label="Home"]')).toBeVisible();
    await uploadTestPhoto(page);

    await expect(page.getByText('Analyzing uploaded image')).toBeVisible({ timeout: 2000 });
    await expect(page.getByText('ANTHROPIC_API_KEY is not configured; analysis cannot proceed.')).toBeVisible({
      timeout: ANALYZE_STUB_DELAY_MS + 4000
    });
    await expect(page.getByText('Analyzing uploaded image')).toHaveCount(0);
  });

  test('a SLOW network failure (fetch rejects, no backend response at all) exits the spinner into the visible error state', async ({ page }) => {
    // Covers the OTHER branch of runAnalysis's `.catch` (a rejected fetch,
    // not a backend-error-shaped 200/4xx/5xx response) — a dropped
    // connection or a proxy that refuses the request outright. A genuine
    // ANALYZE_FETCH_TIMEOUT_MS (120s) AbortController timeout is already
    // covered at the source level
    // (`test_backend_fetches_have_abort_timeouts_with_a_server_not_responding_message`
    // in tests/integration/test_static_frontend.py) — waiting out a real 2
    // minute deadline here would make this lane impractically slow; this
    // spec instead exercises the same `.catch` "not a backend-error" branch
    // via a same-shaped rejection that resolves quickly.
    await stubFirebaseAuth(page);
    await stubAnalyze(page, { delayMs: ANALYZE_STUB_DELAY_MS, networkFailure: true });

    await page.goto('/');
    await expect(page.locator('[data-screen-label="Home"]')).toBeVisible();
    await uploadTestPhoto(page);

    await expect(page.getByText('Analyzing uploaded image')).toBeVisible({ timeout: 2000 });
    await expect(page.getByText('Couldn’t reach the analyzer. Check your connection and try again.')).toBeVisible({
      timeout: ANALYZE_STUB_DELAY_MS + 4000
    });
    await expect(page.getByText('Analyzing uploaded image')).toHaveCount(0);
  });
});
