// e2e/display-filename-clamp.spec.js — testing-agent addition
// (feature-4-sonnet-panel-sharpness).
//
// tests/integration/test_static_frontend.py's AC28 coverage is entirely
// structural: it greps the served app.js for the presence of
// DISPLAY_FILE_NAME_MAX_LENGTH, the '…' literal, 'your photo', and the
// UNSAFE_DISPLAY_CHAR_PATTERN escape sequences. None of those assertions
// ever CALLS displayFileName() — a clamp with an off-by-one, a strip/trim
// ordering bug, or a pattern that silently fails to match would still
// satisfy every source-marker check (the exact vacuous-pass class this
// suite is required to hunt for).
//
// app.js is a non-module IIFE (`(function () { 'use strict'; ... })()`), so
// displayFileName is not reachable from a page context as a bare global.
// This spec extracts the REAL, live function + its two constants verbatim
// out of the served bundle (never a re-typed copy that could drift from the
// source it claims to test) and executes them in-page against a battery of
// pathological inputs — genuine execution, not another regex check.
const { test, expect } = require('@playwright/test');
const { stubFirebaseAuth, stubAnalyze, buildAnalysisResult } = require('./helpers');

/** Pulls `var DISPLAY_FILE_NAME_MAX_LENGTH = ...;`, `var
    UNSAFE_DISPLAY_CHAR_PATTERN = ...;` and the full `function
    displayFileName(rawName) { ... }` body out of the served app.js, in
    source order, so the extracted snippet is executable standalone and is
    byte-for-byte what production actually ships. */
function extractDisplayFileNameSource(appJsText) {
  const constStart = appJsText.indexOf('var DISPLAY_FILE_NAME_MAX_LENGTH');
  const fnStart = appJsText.indexOf('function displayFileName(rawName) {');
  const fnBraceStart = appJsText.indexOf('{', fnStart);
  let depth = 0;
  let i = fnBraceStart;
  for (; i < appJsText.length; i++) {
    if (appJsText[i] === '{') depth++;
    else if (appJsText[i] === '}') {
      depth--;
      if (depth === 0) { i++; break; }
    }
  }
  if (constStart === -1 || fnStart === -1 || depth !== 0) {
    throw new Error('could not locate displayFileName source in app.js — extraction markers drifted');
  }
  return appJsText.slice(constStart, i);
}

test.describe('displayFileName clamp (AC28) — genuine execution, not source-grep', () => {
  test('the live clamp is falsifiable and holds across a pathological input battery', async ({ page, baseURL }) => {
    // Fetch the served app.js from the real running app, but inject the
    // extracted source into an about:blank page — the real app's page is
    // protected by a strict CSP (script-src 'self', no 'unsafe-inline'),
    // which correctly blocks addScriptTag's inline injection there. Using
    // about:blank exercises the actual browser JS engine against the
    // extracted, live source without fighting a security control this
    // change did not touch and should not weaken.
    const appJsText = await fetch(new URL('/static/app.js', baseURL)).then((r) => r.text());
    const source = extractDisplayFileNameSource(appJsText);

    await page.goto('about:blank');
    // Inject the extracted, real source as a page global, then drive it
    // with a battery of cases through the actual browser JS engine.
    await page.addScriptTag({ content: source + '\nwindow.__displayFileName = displayFileName;' });

    const results = await page.evaluate(() => {
      const f = window.__displayFileName;
      return {
        // RLO override + 100 'x's + a zero-width joiner + extension: the
        // realistic pathological upload. Cleaned length (104) exceeds 64,
        // so it must clamp to exactly the first 64 'x' characters plus one
        // trailing ellipsis, with every raw bidi/zero-width code point gone.
        longWithBidiAndZeroWidth: f('‮' + 'x'.repeat(100) + '‍' + '.jpg'),
        // Nothing survives the strip -> empty -> fallback.
        wholeNameIsBidiAndWhitespace: f('   ‎  ‏  '),
        // Genuinely empty / null / undefined inputs must not throw and must
        // fall back rather than render 'undefined' or 'null' as text.
        emptyString: f(''),
        nullInput: f(null),
        undefinedInput: f(undefined),
        // A name at EXACTLY the 64-char boundary must NOT be truncated or
        // gain an ellipsis — the off-by-one this class of clamp is prone to.
        exactlySixtyFourChars: f('a'.repeat(64)),
        // One character over the boundary must clamp.
        sixtyFiveChars: f('a'.repeat(65)),
        // U+061C (Arabic Letter Mark) specifically — the code point F2's
        // fix added; asserting it here means a regression that re-narrows
        // the pattern back to the pre-F2 subset turns this test red.
        arabicLetterMark: f('a؜b.png'),
        // A CRLF-laced name must not leave a literal CR/LF in the rendered
        // string (defense-in-depth even though React text children cannot
        // execute HTML).
        crlfName: f('evil\r\nname.jpg'),
        // Internal whitespace collapses to a single space, doesn't just
        // get left alone or stripped entirely.
        internalWhitespaceCollapses: f('my   photo   name.jpg')
      };
    });

    expect(results.longWithBidiAndZeroWidth).toBe('x'.repeat(64) + '…');
    expect(results.longWithBidiAndZeroWidth.length).toBe(65);
    expect(results.longWithBidiAndZeroWidth).not.toContain('‮');
    expect(results.longWithBidiAndZeroWidth).not.toContain('‍');

    expect(results.wholeNameIsBidiAndWhitespace).toBe('your photo');
    expect(results.emptyString).toBe('your photo');
    expect(results.nullInput).toBe('your photo');
    expect(results.undefinedInput).toBe('your photo');

    expect(results.exactlySixtyFourChars).toBe('a'.repeat(64));
    expect(results.sixtyFiveChars).toBe('a'.repeat(64) + '…');

    expect(results.arabicLetterMark).toBe('ab.png');
    expect(results.crlfName).not.toMatch(/[\r\n]/);
    expect(results.crlfName).toBe('evilname.jpg');
    expect(results.internalWhitespaceCollapses).toBe('my photo name.jpg');
  });

  test('falsifiability probe: a broken clamp (bidi-strip disabled) DOES turn this style of assertion red', async ({ page, baseURL }) => {
    // Proves the assertions above are not vacuous — with the strip pattern
    // neutered, the exact-match assertion on the pathological case must
    // fail, demonstrating the test battery can actually catch a regression.
    const appJsText = await fetch(new URL('/static/app.js', baseURL)).then((r) => r.text());
    let source = extractDisplayFileNameSource(appJsText);
    // Break the primary control: neuter the strip pattern to match nothing.
    source = source.replace(
      /var UNSAFE_DISPLAY_CHAR_PATTERN = [^;]+;/,
      'var UNSAFE_DISPLAY_CHAR_PATTERN = /$^/g;'
    );
    expect(source).toContain('/$^/g;'); // guard: the replace actually matched

    await page.goto('about:blank');
    await page.addScriptTag({ content: source + '\nwindow.__brokenDisplayFileName = displayFileName;' });
    const broken = await page.evaluate(() =>
      window.__brokenDisplayFileName('‮' + 'x'.repeat(5) + '‍.jpg')
    );

    // With the strip disabled the raw bidi override survives — the exact
    // opposite of what the primary-control test above asserts.
    expect(broken).toContain('‮');
  });
});
