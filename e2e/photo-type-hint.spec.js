// e2e/photo-type-hint.spec.js — behavioral proof of the `[Type ▾]` pill's
// two AC1/AC5 contracts (feature-3-analysis-flow, plan.md "Test strategy —
// the E2E lane"): a mere hint pick never fires a paid `/analyze` call, and
// the eventual real-upload request carries the selected hint.
//
// Same stub discipline as e2e/analyze-handoff.spec.js — stubs exactly the
// Firebase vendor scripts + `/analyze`, real app.js otherwise.
const { test, expect } = require('@playwright/test');
const { stubFirebaseAuth, tinyJpegBuffer, buildAnalysisResult, extractMultipartFieldValue } = require('./helpers');

/** Opens the `[Type ▾]` pill and clicks the named option's row — the same
    UI path a real user takes, not a direct state poke. */
async function pickPhotoType(page, optionLabel) {
  await page.getByRole('button', { name: /Photo type/ }).click();
  await page.getByRole('menuitem', { name: optionLabel, exact: true }).click();
}

test.describe('photo-type hint (AC1, AC5)', () => {
  test('selecting a photo-type hint fires no /analyze request', async ({ page }) => {
    await stubFirebaseAuth(page);
    let analyzeRequestCount = 0;
    await page.route('**/analyze', async (route) => {
      analyzeRequestCount += 1;
      // Never actually reached in a passing run — fulfilled defensively so
      // the test doesn't hang if this assumption is ever violated.
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(buildAnalysisResult()) });
    });

    await page.goto('/');
    await expect(page.locator('[data-screen-label="Home"]')).toBeVisible();

    await pickPhotoType(page, 'Portrait');

    // The pick is visibly reflected (AC1's "closes the menu" half) — the
    // pill button now reads the picked label instead of "Auto".
    await expect(page.getByRole('button', { name: /Photo type/ })).toContainText('Portrait');

    // AC1's core contract: a mere hint pick spends no money. Give any errant
    // fetch a real chance to fire before asserting its absence.
    await page.waitForTimeout(800);
    expect(analyzeRequestCount).toBe(0);

    // Still idle — no stage transition of any kind happened from the pick.
    await expect(page.locator('[data-screen-label="Home"]')).toBeVisible();
  });

  test('the eventual /analyze request carries the selected photo_type', async ({ page }) => {
    await stubFirebaseAuth(page);

    // A single route handler, capturing the request body it's about to
    // fulfill — avoids double-registering '**/analyze' (Playwright chains
    // same-pattern handlers LIFO, which would need route.fallback()
    // plumbing for no benefit here).
    let capturedRequestBody = null;
    await page.route('**/analyze', async (route) => {
      capturedRequestBody = route.request().postData();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(buildAnalysisResult())
      });
    });

    await page.goto('/');
    await expect(page.locator('[data-screen-label="Home"]')).toBeVisible();

    await pickPhotoType(page, 'Landscape');

    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles({
      name: 'photo.jpg',
      mimeType: 'image/jpeg',
      buffer: tinyJpegBuffer()
    });

    await expect(page.locator(`[data-screen-label="Results — editor's note"]`)).toBeVisible({ timeout: 8000 });

    expect(capturedRequestBody).not.toBeNull();
    // The field is present with the PICKED value, not "auto" (the default).
    expect(extractMultipartFieldValue(capturedRequestBody, 'photo_type')).toBe('landscape');
  });
});
