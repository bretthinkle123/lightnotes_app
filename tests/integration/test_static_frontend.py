"""Integration tests for the served static frontend (T7): the real ported
SPA shell (`index.html`), the app logic (`app.js`), and the vendored React
UMD builds all load through the app's own `/static` mount and `/` route.

Frontend visual/behavioral fidelity (the state machine, the generative
background, component geometry) is reviewed at the human design-review
checkpoint (plan.md/AC8 — "no JS unit lane"); this file only asserts the
served-`/` contract: the right files are reachable, with the right
content-types, and are the REAL ported artifacts (not the T5 placeholder).

T10 adds the auth-shell contract (AC36): the vendored Firebase compat SDK
is served/checksummed the same way React is; the `app.js:1190` "No account,
no upload" copy is replaced; every backend call attaches
`Authorization: Bearer`; and the ported SCREEN-1/2/3 + the generative
aperture-lens background are NOT regressed by the new auth wiring (the
design-spec's non-regressable list, `.pipeline/design-spec.md` §6).

feature-3-analysis-flow, T2 adds the photo-type hint pill contract (AC1,
AC5) and asserts the "Try a sample photo" capability's full removal (AC6,
operator O1): the bundled sample JPEGs are gone (`/static/samples/*` now
404s) and no sample code path (`SAMPLES`/`selectSample`/`runSelectedSample`/
`renderSampleDropdown`/`renderSampleRunAffordance`) remains in `app.js`. The
T8-era `test_sample_photo_is_served_*`/`test_sample_photo_is_a_genuinely_
decodable_jpeg` tests (bundled-sample-serving contract) and the T8-era
`test_sample_type_selection_never_auto_runs_a_paid_analysis` (sample-gating
marker) are removed along with the capability they asserted.
"""

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

VENDOR_DIR = Path(__file__).resolve().parents[2] / "app" / "static" / "vendor"
VENDORED_JS_FILENAMES = [
    "react.production.min.js",
    "react-dom.production.min.js",
    "firebase-app-compat.js",
    "firebase-auth-compat.js",
]


def test_root_serves_the_real_ported_shell_not_the_placeholder():
    """GET / now serves the real design port, not the T5 placeholder text,
    and references the real script tags the app depends on."""
    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "LightNotes" in response.text
    assert "placeholder shell" not in response.text
    assert '<div id="root">' in response.text
    assert "/static/vendor/react.production.min.js" in response.text
    assert "/static/vendor/react-dom.production.min.js" in response.text
    assert "/static/app.js" in response.text


def test_app_js_is_served_with_a_javascript_content_type():
    """`X-Content-Type-Options: nosniff` is set app-wide (app/middleware.py) —
    if app.js were served with a non-JS content-type, browsers would refuse
    to execute it. Confirm the served type is a real JS MIME type."""
    response = client.get("/static/app.js")

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]


def test_app_js_contains_the_ported_state_machine_and_background():
    """Sanity-checks that the served app.js is the real T7 port (state
    machine + generative background), not a stub — without re-testing
    frontend behavior itself (no JS unit lane per plan.md)."""
    response = client.get("/static/app.js")
    body = response.text

    assert "bgCfg" in body
    assert "bladeT" in body
    assert "renderLetter" in body
    assert "recipeText" in body
    assert "Lightnotes" in body


def test_vendored_react_is_served_with_a_javascript_content_type():
    """The vendored react.production.min.js loads with a JS content-type
    (react@18.3.1, per plan.md's pinned frontend dependency)."""
    response = client.get("/static/vendor/react.production.min.js")

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    assert "React" in response.text


def test_vendored_react_dom_is_served_with_a_javascript_content_type():
    """The vendored react-dom.production.min.js loads with a JS content-type
    and exposes createRoot (React 18's mount API, used by app.js)."""
    response = client.get("/static/vendor/react-dom.production.min.js")

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    assert "createRoot" in response.text


# ---------------------------------------------------------------------------
# feature-3, T2 — the "Try a sample photo" capability is fully removed
# (AC6, operator O1): the three bundled JPEGs are deleted, so their old URL
# now 404s (the app never claims to serve something it can't).
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("filename", ["portrait.jpg", "scenic.jpg", "landscape.jpg"])
def test_removed_sample_assets_now_404(filename):
    """AC6: the three bundled sample JPEGs no longer exist on disk, so a
    request to their old `/static/samples/` path 404s — the intended, tested
    outcome of removing the capability (plan.md Frontend §2), not a stale
    dangling reference."""
    response = client.get(f"/static/samples/{filename}")

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# T10 — auth shell (AC36)
# ---------------------------------------------------------------------------


def test_root_references_the_vendored_firebase_scripts():
    """GET / loads the two new vendored Firebase compat scripts, same-origin,
    same as the existing React script tags — no CDN origin is introduced
    (the CSP's `script-src 'self'` must keep holding)."""
    response = client.get("/")

    assert "/static/vendor/firebase-app-compat.js" in response.text
    assert "/static/vendor/firebase-auth-compat.js" in response.text


def test_vendored_firebase_app_compat_is_served_with_a_javascript_content_type():
    """The vendored firebase-app-compat.js loads with a JS content-type and
    is the real Firebase compat build (exposes `initializeApp`)."""
    response = client.get("/static/vendor/firebase-app-compat.js")

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    assert "initializeApp" in response.text


def test_vendored_firebase_auth_compat_is_served_with_a_javascript_content_type():
    """The vendored firebase-auth-compat.js loads with a JS content-type and
    exposes the specific auth surface app.js depends on: emulator wiring,
    the Google provider, and popup sign-in."""
    response = client.get("/static/vendor/firebase-auth-compat.js")

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    assert "useEmulator" in response.text
    assert "GoogleAuthProvider" in response.text
    assert "signInWithPopup" in response.text


@pytest.mark.parametrize("filename", VENDORED_JS_FILENAMES)
def test_vendored_js_matches_its_sha256_sidecar(filename):
    """Every vendored script (React AND the new Firebase compat builds)
    ships a `.sha256` sidecar per the established vendoring pattern
    (plan.md 'matching the existing vendored-React pattern exactly') — this
    proves the sidecar actually matches the shipped bytes, not just that
    both files happen to exist."""
    js_path = VENDOR_DIR / filename
    sidecar_path = VENDOR_DIR / f"{filename}.sha256"

    actual_digest = hashlib.sha256(js_path.read_bytes()).hexdigest()
    recorded_digest = sidecar_path.read_text().split()[0]

    assert actual_digest == recorded_digest


def test_no_account_no_upload_copy_is_replaced():
    """AC36: the old 'No account, no upload' promise is now false (accounts
    exist and every analysis is saved to the caller's history) and must not
    remain anywhere in the served app.js."""
    response = client.get("/static/app.js")

    assert "No account, no upload" not in response.text
    assert "Saved privately to your own history" in response.text


def test_every_backend_fetch_goes_through_the_bearer_token_facade():
    """AC36: every `/analyze` + `/api/*` fetch attaches
    `Authorization: Bearer`. Structural check: a single `authorizedFetch()`
    facade attaches the header (code-standards — cross-cutting concerns
    through one facade, not inlined per call site), `/analyze` is called
    through it (not a bare `fetch('/analyze'`), and no other bare
    `fetch('/analyze'` call site exists that would bypass the facade."""
    body = client.get("/static/app.js").text

    assert "function authorizedFetch(" in body
    assert "Authorization: Bearer " in body or "'Authorization': 'Bearer '" in body or '"Authorization"' in body
    assert "Authorization" in body and "Bearer" in body
    assert "authorizedFetch('/analyze'" in body
    assert "fetch('/analyze'" not in body  # only reachable via authorizedFetch, not a bare fetch


def test_view_machine_and_signin_screen_are_present():
    """AC36: the new top-level `view` machine (loading|signin|home|history|
    detail|account) and SCREEN-A (Sign in) are wired up — the decorative
    nav pill becomes a functional sign-in/sign-out control."""
    body = client.get("/static/app.js").text

    assert "view: 'loading'" in body
    assert "renderSignIn" in body
    assert "signInWithPopup" in body
    assert "onAuthStateChanged" in body
    assert "Continue with Google" in body
    assert "make auth" in body  # the emulator-down failure message


def test_nav_sign_in_pill_is_a_real_functional_control():
    """The design's nav 'Sign in' pill was explicitly decorative (no
    handlers, design-spec.md §1/§2). T10 makes it functional: a real
    <button> wired to signIn/signOut, not a plain <span>."""
    body = client.get("/static/app.js").text

    assert "this.signIn" in body
    assert "this.signOut" in body
    assert "pillAction" in body


# ---------------------------------------------------------------------------
# T11 — history / detail / account (AC36)
# ---------------------------------------------------------------------------


def test_screen_b_history_is_wired_to_the_real_photos_api():
    """AC36: SCREEN-B (photo history) fetches `GET /api/photos` through the
    bearer-token facade, drives "Load more" off the keyset cursor
    (AC17), and shows plan.md's exact empty-state copy."""
    body = client.get("/static/app.js").text

    assert "renderHistory" in body
    assert "'/api/photos'" in body
    assert "authorizedFetch(url)" in body
    assert "loadMorePhotos" in body
    assert "next_cursor" in body
    assert "No photos yet — analyze your first RAW." in body


def test_screen_c_detail_reuses_the_letter_card_and_supports_rerun_and_delete():
    """AC36: SCREEN-C fetches `GET /api/photos/{id}`, reuses the SAME
    `renderLetter` (CMP-13) SCREEN-3 uses (not a duplicate implementation),
    reuses CMP-12's vibe-tab visuals for a latest/prior switcher, and wires
    both "Re-run analysis" (`POST .../rerun`) and delete-photo
    (`DELETE /api/photos/{id}` — plan.md places delete-photo on SCREEN-C,
    not SCREEN-D)."""
    body = client.get("/static/app.js").text

    assert "renderDetail" in body
    assert "authorizedFetch('/api/photos/' + photoId)" in body
    assert "renderVersionSwitcher" in body
    assert "renderLetter(version.analysis" in body  # same function SCREEN-3 uses, not a copy
    assert "authorizedFetch('/api/photos/' + photo.id + '/rerun'" in body
    assert "authorizedFetch('/api/photos/' + photo.id, { method: 'DELETE' })" in body
    assert "Re-run analysis" in body
    assert "Delete this photo" in body


def test_rerun_failure_preserves_the_prior_letter_on_screen():
    """AC19, made visible in the UI (AC36): a failed re-run must not
    unmount/replace the letter card — only an error line changes. Structural
    proxy: the failure branch sets `detailRerunError` without ever setting
    `detailPhoto`/`detailError` to a value that would blank the card, and
    the letter card's JSX is not conditioned on the rerun error/busy state."""
    body = client.get("/static/app.js").text

    assert "detailRerunError" in body
    assert "detailRerunBusy" in body
    # The letter <div key: 'card' ...> render call must not be gated behind
    # a rerun-busy/rerun-error check — i.e. it isn't wrapped in a ternary on
    # those fields anywhere in the file.
    assert "detailRerunBusy ? null : h('div', { key: 'card'" not in body
    assert "detailRerunError ? null : h('div', { key: 'card'" not in body


def test_screen_d_account_shows_cap_and_storage_note_and_gated_delete():
    """AC36: SCREEN-D shows an honest note about the shared daily Claude cap
    and that data lives in `var/` (plan.md), and gates delete-my-account on
    the EXACT typed confirmation string the backend schema requires
    (`DeleteConfirm.confirm`, T7/T8) — checked client-side too, not just
    left to the server to reject."""
    body = client.get("/static/app.js").text

    assert "renderAccount" in body
    assert "daily Claude budget" in body
    assert "var/" in body
    assert "DELETE MY ACCOUNT" in body
    assert "accountConfirmText" in body
    assert "authorizedFetch('/api/account'" in body


def test_nav_history_and_account_links_are_functional_when_authenticated():
    """AC36: once authenticated, nav gains real History/Account controls
    (plan.md's Frontend section: "authenticated links (History, Account,
    Sign out)") wired to the view machine, not the design's decorative
    pre-auth links."""
    body = client.get("/static/app.js").text

    assert "this.openHistory" in body
    assert "this.openAccount" in body
    assert "'History'" in body
    assert "'Account'" in body


def test_authorized_image_component_exists_for_the_private_photo_endpoints():
    """A plain `<img src>` cannot attach `Authorization: Bearer`, so the
    thumbnail/stored-image views must go through a component that fetches
    the bytes via the token facade and renders an object URL — not a bare
    `<img src="/api/photos/...">` that would silently 401 in a real browser."""
    body = client.get("/static/app.js").text

    assert "class AuthorizedImage" in body
    assert "createObjectURL" in body
    assert "revokeObjectURL" in body
    assert 'img", { src: \'/api/photos/' not in body  # never a bare, unauthenticated <img src>


def test_authorized_image_handles_undecodable_bytes_and_skips_raw_originals():
    """AuthorizedImage must survive two RAW-history failure modes:

    (a) A fetch that succeeds but returns bytes the browser can't render as
        an image (a NEF/CR3/ARW/DNG original, or a corrupt JPEG) currently
        has NO fallback — the `<img>` shows a broken glyph. An `onError`
        handler must flip it to the existing THUMB_PLACEHOLDER 'failed'
        state.
    (b) For a non-browser-renderable extension the component must skip the
        blob fetch ENTIRELY and render the placeholder immediately —
        otherwise every thumbnail downloads the full multi-MB original just
        to fail to render it. Both call sites pass the photo's `extension`
        so the component can consult a RAW-extension skip list."""
    body = client.get("/static/app.js").text

    # (a) the <img> carries an onError -> placeholder fallback.
    assert "onError" in body
    # (b) a RAW-extension skip list is defined and consulted.
    assert "NON_RENDERABLE_EXTENSIONS" in body
    # both AuthorizedImage call sites (history thumbnail + detail image) pass
    # the photo's extension so the skip decision can be made.
    assert body.count("extension: photo.extension") >= 2


def test_analyze_success_invalidates_the_history_cache():
    """A photo analyzed AFTER History's first load must show up the next time
    History opens. The history list is cached (`photosLoaded`) and previously
    only reset on sign-out, so `_advanceToResults` (the shared analyze-success
    tail) must mark the cache stale (`photosLoaded: false`) so `openHistory`
    refetches. Pins the invalidation onto the analyze-success setState
    specifically — not the sign-out reset that already carries the flag."""
    body = client.get("/static/app.js").text

    assert "result: analysisResult, photosLoaded: false" in body


def test_no_bare_fetch_call_bypasses_the_bearer_token_facade_for_api_routes():
    """Structural check mirroring T10's `/analyze` version: no `/api/*` call
    site uses a bare `fetch(` instead of `authorizedFetch(` — the facade is
    the ONLY path to this app's own backend from the frontend."""
    body = client.get("/static/app.js").text

    for bare_call in ("fetch('/api/photos'", "fetch('/api/photos/'", "fetch('/api/account'"):
        assert bare_call not in body, f"found a bare {bare_call} call bypassing authorizedFetch()"


def test_screen_1_2_3_and_the_generative_background_are_not_regressed():
    """Non-regression check against `.pipeline/design-spec.md` §6's
    'must be preserved 1:1' list: the generative aperture-lens background
    contract (lens placement, blade geometry, parallax, drift, re-aperture,
    grain) and the idle/analyzing/done/error analyze state machine must
    still be intact after the T10 auth-shell wiring lands alongside them."""
    body = client.get("/static/app.js").text

    # Background — non-regressable per design-spec.md §6.
    for marker in ("bgCfg", "bladeT", "fireIris", "kfDrift", "kfGrain", "irisReg", "this.offset"):
        assert marker in body, f"background marker {marker!r} missing — background may have regressed"

    # SCREEN-1/2/3 — the pre-existing analyze state machine, untouched by the new view machine.
    for marker in ("renderHomeAndAnalyzing", "renderResults", "renderLetter", "recipeText", "STATUS.length"):
        assert marker in body, f"SCREEN-1/2/3 marker {marker!r} missing — analyze flow may have regressed"

    for stage_value in ("stage: 'idle'", "'analyzing'", "'done'", "'error'"):
        assert stage_value in body


# ---------------------------------------------------------------------------
# Live-browser-session findings (not catchable by jsdom/pytest gates) —
# source-level structural regressions (no JS unit lane, per plan.md/AC8).
# ---------------------------------------------------------------------------


def test_analyze_completion_is_gated_on_response_and_min_animation_not_visibility():
    """Finding #3: results stalled on the analyzing spinner until a tab
    visibilitychange forced a re-render (backend 200 + persisted, console
    empty). The completion handoff must fire on (response arrived AND minimum
    animation elapsed), resolved event-driven from EITHER the fetch settling OR
    a one-shot timer — never from the status ticker's setState, and never
    depending on a visibility/focus event.

    Source-level structural proof (no JS unit lane)."""
    body = client.get("/static/app.js").text

    # A dedicated two-condition finalize gate exists...
    assert "_tryFinalizeAnalysis" in body
    assert "_beginAnalyzePending" in body
    # ...requiring BOTH the arrived result AND the min-animation flag.
    assert "pending.result === null || !pending.minReached" in body
    # A one-shot MINIMUM-animation timer (a macrotask, NOT the status ticker)
    # marks the second condition and re-checks the gate.
    assert "MIN_ANALYZE_ANIMATION_MS" in body
    assert "_minAnimationTimer = setTimeout(" in body
    # The fetch-success path stores the result and defers to the gate — it must
    # NOT advance to results directly (the old stalling handoff is gone).
    assert "this._advanceToResults(analysisResult)" not in body
    assert "this._analyzePending.result = analysisResult" in body
    # Completion never depends on a visibility/focus event.
    assert "visibilitychange" not in body


def test_finalize_commit_is_hardened_with_macrotask_flushsync_and_ticker_backstop():
    """feature-3, T4: defense-in-depth for the UNCONFIRMED "React scheduler
    defers a promise-continuation setState under animation load" mechanism
    (plan.md Frontend §4; `.pipeline/debug-notes.md`'s 2026-07-22 T3/T4
    entries record that three tested repro conditions found no evidence this
    was ever actually needed under Playwright/Chromium — applied anyway
    since it costs nothing and directly targets the theorized mechanism).

    The finalizing commit is delivered on its OWN macrotask (never
    synchronously inside whichever continuation called `_tryFinalizeAnalysis`)
    and forced through immediately via `ReactDOM.flushSync`. The 750ms status
    ticker ALSO re-checks the gate as a bounded self-heal backstop — but
    finding #3's "never depend on the ticker" invariant still holds: the
    ticker's OWN interval body still advances `step` unconditionally first
    (the primary, pre-existing behavior), and the backstop call is a no-op
    unless the primary triggers (the macrotask timer / fetch continuation)
    already failed to finalize.

    Source-level structural proof (no JS unit lane)."""
    body = client.get("/static/app.js").text

    # The commit is deferred onto its own macrotask...
    assert "this._finalizeCommitTimer = setTimeout(function () {" in body
    # ...and forced through via flushSync, not left to ambient scheduling.
    assert "ReactDOM.flushSync(function () { self._advanceToResults(result); });" in body
    # The deferred timer is torn down on unmount, matching every other timer
    # this component owns (belt-and-suspenders — componentWillUnmount already
    # clears _minAnimationTimer via _clearAnalyzePending()).
    assert "clearTimeout(this._finalizeCommitTimer)" in body
    # The ticker backstop re-checks the SAME gate function on its existing
    # 750ms cadence, strictly AFTER its pre-existing `step` advance (the
    # backstop augments the ticker, it doesn't replace or precede the
    # ticker's own unrelated job).
    ticker_start = body.index("this._statusTicker = setInterval(function () {")
    ticker_body = body[ticker_start:ticker_start + 600]
    step_advance_index = ticker_body.index("step: (s.step + 1) % STATUS.length")
    backstop_call_index = ticker_body.index("self._tryFinalizeAnalysis();")
    assert step_advance_index < backstop_call_index


def test_backend_fetches_have_abort_timeouts_with_a_server_not_responding_message():
    """Finding #4: a request to a dead-but-accepting port (a WSL relay that
    ACKs but never answers) hung forever with an empty console. Every backend
    fetch must carry an AbortController deadline — a generous one for /analyze
    (Claude can take ~60s) and a shorter one for the JSON /api/* calls — and an
    abort must surface the existing inline error UI with a 'server not
    responding' message.

    Source-level structural proof (no JS unit lane)."""
    body = client.get("/static/app.js").text

    # AbortController-based deadline wrapper.
    assert "function fetchWithTimeout(" in body
    assert "new AbortController()" in body
    assert "controller.abort()" in body
    assert "signal: controller.signal" in body
    # Two distinct budgets: 120s for analyze, 30s for the JSON API calls.
    assert "ANALYZE_FETCH_TIMEOUT_MS = 120000" in body
    assert "API_FETCH_TIMEOUT_MS = 30000" in body
    # The analyze call passes the long deadline; authorizedFetch defaults to
    # the short API one for every /api/* call.
    assert "authorizedFetch('/analyze', { method: 'POST', body: formData }, ANALYZE_FETCH_TIMEOUT_MS)" in body
    assert "timeoutMs || API_FETCH_TIMEOUT_MS" in body
    # An abort/timeout raises a tagged error whose message the inline error UI
    # shows ("server isn't responding") — same UI every fetch failure uses.
    assert "isTimeout" in body
    assert "isn’t responding" in body


# ---------------------------------------------------------------------------
# feature-3, T2 — the photo-type hint pill (AC1, AC5) and the full removal
# of the "Try a sample photo" capability (AC6, operator O1).
# ---------------------------------------------------------------------------


def test_photo_type_bank_and_pill_exist():
    """AC1/AC5: the `PHOTO_TYPES` data bank (auto/portrait/scenic/landscape,
    matching `app/schemas.py::PhotoTypeHint`'s allowlist) and the new
    `[Type ▾]` shot-detail pill (`renderTypeDropdown`) exist, reusing the
    SAME CMP-7 pattern (`SHOT_DETAIL_BUTTON_STYLE`) the existing Focal/Light
    pills use — a third pill, not a new visual primitive."""
    body = client.get("/static/app.js").text

    assert "var PHOTO_TYPES = [" in body
    assert "{ k: 'auto', label: 'Auto · from photo' }" in body
    assert "{ k: 'portrait', label: 'Portrait' }" in body
    assert "{ k: 'scenic', label: 'Scenic' }" in body
    assert "{ k: 'landscape', label: 'Landscape' }" in body
    assert "renderTypeDropdown" in body
    assert "SHOT_DETAIL_BUTTON_STYLE" in body
    # Idle box renders the three pills together, Type first.
    assert "this.renderTypeDropdown(), this.renderFocalDropdown(), this.renderLightDropdown()" in body


def test_photo_type_selection_only_sets_state_never_runs_analysis():
    """AC1: picking a photo-type hint ONLY sets `state.photoType` and closes
    the menu — no `runAnalysis`/`fetch` call site exists on that path. A mere
    hint pick must spend no money."""
    body = client.get("/static/app.js").text

    assert "self.setState({ photoType: option.k, openMenu: null })" in body
    # The type-select handler's row-click closure is the ONLY thing wired to
    # PHOTO_TYPES.map — no runAnalysis/fetch call appears in that closure.
    type_dropdown_start = body.index("renderTypeDropdown() {")
    type_dropdown_end = body.index("renderFocalDropdown() {")
    type_dropdown_body = body[type_dropdown_start:type_dropdown_end]
    assert "runAnalysis" not in type_dropdown_body
    assert "fetch(" not in type_dropdown_body


def test_run_analysis_appends_photo_type_for_both_real_upload_paths():
    """AC5: `runAnalysis` appends `photo_type` to the outgoing FormData, and
    BOTH real-upload entry paths (`handleDrop`/`handleFileInputChange`) pass
    `this.state.photoType` through as `shotContext.photoType` — the only two
    call sites now that the old sample-run call site is gone."""
    body = client.get("/static/app.js").text

    assert "formData.append('photo_type', shotContext.photoType)" in body
    assert (
        "this.runAnalysis(file, { focal: this.state.focalKey, light: this.state.lightKey, photoType: this.state.photoType })"
        in body
    )
    # Exactly two call sites carry photoType through (handleDrop, handleFileInputChange).
    assert body.count("photoType: this.state.photoType }") == 2


def test_sample_capability_is_fully_removed_from_app_js():
    """AC6 (operator O1): the ENTIRE "Try a sample photo" capability is
    gone — no `SAMPLES` data bank declaration, no `selectSample`/
    `runSelectedSample` function definitions, no `renderSampleDropdown`/
    `renderSampleRunAffordance` render-function definitions, no `curSample()`
    helper definition, and no `sampleKey` state field anywhere in the served
    app.js. Checks actual declarations/usages (not bare substrings) so this
    doesn't spuriously fail on this file's own historical/explanatory
    comments documenting the removal — code-standards' "comment the why"
    legitimately names a removed identifier without resurrecting it."""
    body = client.get("/static/app.js").text

    for removed_declaration in (
        "var SAMPLES = {",
        "SAMPLES[",
        "selectSample = (",
        "self.selectSample(",
        "runSelectedSample = (",
        "self.runSelectedSample",
        "renderSampleDropdown() {",
        "this.renderSampleDropdown()",
        "renderSampleRunAffordance() {",
        "this.renderSampleRunAffordance()",
        "curSample() {",
        "this.curSample()",
        "sampleKey:",
        "state.sampleKey",
    ):
        assert removed_declaration not in body, (
            f"{removed_declaration!r} still present in app.js — sample capability not fully removed"
        )
    # The old dropdown's visible button copy must not render anywhere either.
    assert "'Try a sample photo'" not in body
