// e2e/session-reset.spec.js — the sign-out -> sign-in round trip proving
// the T7 session-reset fix (finding-ledger row 25, feature-4-sonnet-panel-
// sharpness AC14/AC30) at BROWSER level, not just at the source level
// tests/integration/test_static_frontend.py already covers.
//
// Before T7, the sign-out handler was a drifted parallel copy of initial
// state that omitted exactly three fields — `pendingFileName`, `vibe`, and
// `signIdx` — so they survived sign-out into the next sign-in, which on a
// shared machine could be a DIFFERENT account picking up the previous
// account's leftover analyze-flow state. T7 replaced both sites with one
// shared `initialSessionState()` factory.
//
// Why this spec reads React state directly (see helpers.js's
// `readAppState`) instead of asserting on rendered text alone: all three
// leaked fields are unconditionally overwritten by the app's own next real
// action (any new upload resets `pendingFileName`/`vibe` in the same
// setState that starts 'analyzing'; `_advanceToResults` always assigns a
// fresh `signIdx`), so a black-box DOM probe taken after that next action
// would pass whether or not sign-out itself did the resetting — exactly
// the kind of test that "can pass for the wrong reason" this feature's
// other specs were written to avoid (see analyze-handoff.spec.js's header).
// Reading state at the moment right after sign-in, before any further
// action, is the only point where sign-out's OWN behavior is observable.
const { test, expect } = require('@playwright/test');
const { stubFirebaseAuth, stubAnalyze, tinyJpegBuffer, buildAnalysisResult, readAppState } = require('./helpers');

test.describe('session reset on sign-out -> sign-in (AC14, AC30)', () => {
  test('signing out and back in returns the analyze flow to a clean slate, not the previous session\'s state', async ({ page }) => {
    await stubFirebaseAuth(page);
    await stubAnalyze(page, { resultBody: buildAnalysisResult() });

    await page.goto('/');
    await expect(page.locator('[data-screen-label="Home"]')).toBeVisible();

    // Perturb every field the pre-T7 bug used to leak, away from its
    // initial-state value, via real UI interaction (never a direct state
    // poke) — so the round trip below has something real to prove clean.
    await page.getByRole('button', { name: /Photo type/ }).click();
    await page.getByRole('menuitem', { name: 'Portrait', exact: true }).click();
    await expect(page.getByRole('button', { name: /Photo type/ })).toContainText('Portrait');

    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles({ name: 'photo.jpg', mimeType: 'image/jpeg', buffer: tinyJpegBuffer() });
    await expect(page.locator(`[data-screen-label="Results — editor's note"]`)).toBeVisible({ timeout: 8000 });

    // Move off the default 'natural' vibe tab so `vibe` is genuinely
    // non-default too.
    await page.getByRole('button', { name: 'High contrast' }).click();

    // Sanity check the perturbation actually landed before relying on it —
    // a spec that asserts a reset happened without first proving there was
    // something TO reset would be vacuous.
    const perturbedState = await readAppState(page);
    expect(perturbedState.pendingFileName).toBe('photo.jpg');
    expect(perturbedState.vibe).toBe('contrast');
    expect(perturbedState.signIdx).toBeGreaterThanOrEqual(0);
    expect(perturbedState.photoType).toBe('portrait');

    // Sign out — the nav pill's action while signed in.
    await page.getByRole('button', { name: 'Sign out' }).click();
    await expect(page.locator('[data-screen-label="Sign in"]')).toBeVisible();

    // Sign back in (the fake `signInWithPopup` fix in helpers.js re-fires
    // `onAuthStateChanged`, matching the real SDK, so this is observable at
    // all).
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.locator('[data-screen-label="Home"]')).toBeVisible();

    // AC30's literal "clean slate" contract: idle stage (Home renders, not
    // the results letter), no stale results card, and the `[Type ▾]` pill
    // back at "Auto".
    await expect(page.locator(`[data-screen-label="Results — editor's note"]`)).toHaveCount(0);
    await expect(page.getByRole('button', { name: /Photo type/ })).toContainText('Auto');

    // The genuine T7 regression guard: the three previously-leaking fields
    // are back at their initial-state values, proven from the live
    // component state at the moment right after sign-in — before any
    // further action could have masked a pre-T7-style leak by overwriting
    // it anyway. Fails against pre-T7 code (pendingFileName still
    // 'photo.jpg', vibe still 'contrast', signIdx still >= 0).
    const resetState = await readAppState(page);
    expect(resetState.pendingFileName).toBeNull();
    expect(resetState.vibe).toBe('natural');
    expect(resetState.signIdx).toBe(-1);
    expect(resetState.stage).toBe('idle');
    expect(resetState.result).toBeNull();
    expect(resetState.photoType).toBe('auto');
  });
});
