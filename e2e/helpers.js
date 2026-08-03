// e2e/helpers.js — shared fixtures for LightNotes' Playwright lane
// (feature-3-analysis-flow). Extracted here in T4, once a SECOND spec
// (e2e/photo-type-hint.spec.js) needed the exact same Firebase stub and
// in-memory photo `e2e/analyze-handoff.spec.js` already built — code-
// standards' "no speculative abstraction... until a second concrete case
// exists now", not pre-built ahead of that need.
'use strict';

// A fake `firebase` global fulfilling the EXACT surface app.js calls
// (plan.md "Test strategy — the E2E lane"): `initializeApp`, `auth()` with a
// no-op `useEmulator`, a `currentUser` whose `getIdToken()` resolves a fake
// token, `onAuthStateChanged` firing the fake user (so the app boots
// straight to signed-in `home` with no emulator running), `GoogleAuthProvider`,
// `signInWithPopup`. Fulfills BOTH vendored Firebase script requests
// (`firebase-app-compat.js` AND `firebase-auth-compat.js`, matched by the
// same glob) — guarded so serving it twice is a harmless no-op.
const FAKE_FIREBASE_SCRIPT = `
(function () {
  if (window.firebase && window.firebase.__lightnotesFake) { return; }
  var fakeUser = {
    uid: 'e2e-test-uid',
    getIdToken: function () { return Promise.resolve('fake-id-token-for-e2e'); }
  };
  var authStateListeners = [];
  var authInstance = {
    useEmulator: function () {},
    currentUser: fakeUser,
    onAuthStateChanged: function (callback) {
      authStateListeners.push(callback);
      // Fire asynchronously, like the real SDK resolving local persistence —
      // app.js subscribes in componentDidMount before this callback runs.
      Promise.resolve().then(function () { callback(fakeUser); });
      return function () {}; // unsubscribe no-op
    },
    signInWithPopup: function () {
      // The real SDK fires onAuthStateChanged as part of completing a
      // popup sign-in — needed so a post-sign-out sign-in is observable by
      // the app's listener (T9, e2e/session-reset.spec.js's round trip).
      authStateListeners.forEach(function (listener) { listener(fakeUser); });
      return Promise.resolve({ user: fakeUser });
    },
    signOut: function () {
      authStateListeners.forEach(function (listener) { listener(null); });
      return Promise.resolve();
    }
  };
  function auth() { return authInstance; }
  auth.GoogleAuthProvider = function GoogleAuthProvider() {};
  window.firebase = { __lightnotesFake: true, initializeApp: function () {}, auth: auth };
})();
`;

// A genuine, tiny, decodable 4x4 JPEG — supplied to the hidden file input as
// an in-memory buffer (no shipped/bundled asset dependency; the sample JPEGs
// were deleted in feature-3 T2). `/analyze` is always stubbed in this lane,
// so these bytes are never actually sent to a real decoder — realism here is
// about exercising the real file-input code path, not the image content.
const TINY_JPEG_BASE64 =
  '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABALDA4MChAODQ4SERATGCgaGBYWGDEjJR0oOjM9PDkzODdASFxOQERXRTc4UG1RV19iZ2hnPk1xeXBkeFxlZ2P/2wBDARESEhgVGC8aGi9jQjhCY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2P/wAARCAAEAAQDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwCaiiivPPUP/9k=';

/** Returns an in-memory buffer of the tiny test JPEG, ready for
    `Locator.setInputFiles`. */
function tinyJpegBuffer() {
  return Buffer.from(TINY_JPEG_BASE64, 'base64');
}

/** Stubs the two vendored Firebase scripts so the app boots straight to
    signed-in `home` with no real emulator (plan.md — "stubs exactly the two
    external boundaries"). Must be called BEFORE `page.goto`. */
async function stubFirebaseAuth(page) {
  await page.route('**/vendor/firebase-*-compat.js', async (route) => {
    await route.fulfill({ contentType: 'application/javascript', body: FAKE_FIREBASE_SCRIPT });
  });
}

/** One vibe's minimal-but-schema-valid content — matches
    `app/schemas.py::VibeContent` (an intro plus exactly three sections). */
function buildVibeContent(introText) {
  return {
    intro: introText,
    sections: [
      { label: 'Exposure', segs: [{ t: 'Bring up the shadows a touch, then ' }, { c: '+0.3 EV' }] },
      { label: 'Color', segs: [{ t: 'Warm the whites slightly with ' }, { c: 'WB +150K' }] },
      { label: 'Detail', segs: [{ t: 'A light touch of sharpening, ' }, { c: 'Detail +18' }] }
    ]
  };
}

/** A schema-valid `AnalysisResult` body (matches `app/schemas.py`) for a
    stubbed successful `/analyze` response — the exact shape the real
    backend returns. */
function buildAnalysisResult() {
  return {
    file: 'photo.jpg',
    date: '22 Jul 2026',
    headerNote: 'Portrait, soft window light',
    opener: 'What a lovely, quiet frame this is.',
    vibes: {
      natural: buildVibeContent('A gentle, true-to-scene pass.'),
      contrast: buildVibeContent('A punchier, higher-contrast look.'),
      cinematic: buildVibeContent('A moody, cinematic grade.'),
      film: buildVibeContent('A warm, film-emulation pass.')
    }
  };
}

/** Stubs `/analyze` itself. `delayMs` (default 0) waits before responding —
    used by the stall-repro and slow-error specs to exercise the SLOW path.
    Exactly one of `resultBody` (a 200 success) / `errorStatus`+`errorBody`
    (a structured failure, e.g. 503) / `networkFailure` (a raw connection
    failure — the "not even a backend response" shape) should be given. */
async function stubAnalyze(page, { delayMs = 0, resultBody, errorStatus, errorBody, networkFailure } = {}) {
  await page.route('**/analyze', async (route) => {
    if (delayMs > 0) {
      await new Promise((resolve) => setTimeout(resolve, delayMs));
    }
    if (networkFailure) {
      await route.abort('failed');
      return;
    }
    if (errorStatus) {
      await route.fulfill({ status: errorStatus, contentType: 'application/json', body: JSON.stringify(errorBody) });
      return;
    }
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(resultBody || buildAnalysisResult()) });
  });
}

/** Extracts a single field's value from a raw multipart/form-data request
    body (as returned by Playwright's `Request.postData()`) — e.g. reading
    `photo_type` back out of the exact bytes the browser sent, without
    depending on multipart boundary-string bookkeeping. Returns `null` if
    the field is absent. */
function extractMultipartFieldValue(multipartBody, fieldName) {
  // Triaged false positive: `fieldName` is a dev-supplied test literal (e.g. 'photo_type'),
  // never attacker input; this helper runs only in the Playwright dev lane, never in the
  // served app. No ReDoS exposure.
  // nosemgrep: javascript.lang.security.audit.detect-non-literal-regexp.detect-non-literal-regexp
  var pattern = new RegExp('name="' + fieldName + '"\\r?\\n\\r?\\n([^\\r\\n]*)');
  var match = multipartBody ? multipartBody.match(pattern) : null;
  return match ? match[1] : null;
}

/** Reads the running `App` component's live React state directly off its
    fiber node (T9, e2e/session-reset.spec.js). Needed because the T7
    session-reset bug's three named fields (`pendingFileName`, `vibe`,
    `signIdx`) are write-then-immediately-overwritten by the app's own next
    real action (any new upload resets all three unconditionally), so no
    DOM text ever exposes their STALE value long enough for a black-box
    probe to catch — the only genuine way to prove they were reset by
    sign-out itself, not merely masked by a later action, is to read the
    component state at the moment right after sign-in, before doing
    anything else. Walks the fiber tree from `#root`'s container fiber
    (`__reactContainer$<key>`, React 18's DOM-node backpointer) looking for
    the class-component fiber whose `stateNode.state` carries `signIdx` —
    the field unique to `App` among every component this page mounts. */
async function readAppState(page) {
  return page.evaluate(() => {
    var rootEl = document.getElementById('root');
    var containerKey = Object.keys(rootEl).filter(function (key) {
      return key.indexOf('__reactContainer$') === 0;
    })[0];
    if (!containerKey) return null;
    var visited = new Set();
    function findAppFiberState(fiber) {
      if (!fiber || visited.has(fiber)) return null;
      visited.add(fiber);
      if (fiber.stateNode && fiber.stateNode.state && 'signIdx' in fiber.stateNode.state) {
        return fiber.stateNode.state;
      }
      return findAppFiberState(fiber.child) || findAppFiberState(fiber.sibling);
    }
    return findAppFiberState(rootEl[containerKey]);
  });
}

module.exports = {
  stubFirebaseAuth,
  stubAnalyze,
  tinyJpegBuffer,
  buildAnalysisResult,
  buildVibeContent,
  extractMultipartFieldValue,
  readAppState
};
