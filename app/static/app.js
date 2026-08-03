/**
 * LIGHTNOTES — ported UI (T7 structural port + T8 real routing/interactive states).
 *
 * Authored in plain React.createElement (no JSX, no build step — vendored UMD
 * React/ReactDOM, see plan.md "Frontend — Runtime & build decision"). Source of
 * truth for every value/geometry/comment below is design/Lightnotes App.dc.html
 * + design/README.md; the porting mechanics (template -> createElement,
 * sc-if -> &&, sc-for -> .map, style="" -> style object, style-hover -> hover
 * state) follow README's "Porting notes" section exactly.
 *
 * T7 (structural port): the idle -> analyzing -> done state machine, the
 * persistent shell (nav / background / footer), the generative aperture-lens
 * background ported VERBATIM (bladeT/bgCfg/parallax/drift/re-aperture/grain —
 * see the "Animated background" section below), and the single-source
 * letter<->clipboard contract (renderLetter/recipeText both read the same
 * `result` object, shaped exactly like the backend's AnalysisResult).
 *
 * T8 (this segment — real routing + the interactive states the design left
 * open, plan.md "Open items I must design" §1/§2/§5/§6):
 *   - real drag/drop + hidden <input type=file> (openFilePicker/handleDrop/
 *     handleFileInputChange), routed through `runAnalysis()` -> a real
 *     `POST /analyze` call
 *   - (superseded — see the feature-3 T2 note below) a sample-photo chooser
 *     originally posted a bundled asset through the SAME `runAnalysis()`
 *     path a real upload takes; that whole capability was later removed
 *     entirely (operator O1), so it is not described here by name anymore
 *   - `analyzing` is now driven by the in-flight fetch promise, not a fixed
 *     timer; T8 replaced the old cycling six-string status feed with one
 *     static, honest panel (headline + the four metric families the backend
 *     really computes) — the 750ms interval survives only as a bounded
 *     completion-gate backstop (`_analyzeBackstopTicker`), not a text ticker
 *   - an inline `error` stage (`renderErrorBoxContent`) for any `/analyze`
 *     failure — corrupt/oversized/wrong-type (4xx), missing-key (503),
 *     rate-limit (429), or a network failure — always showing the backend's
 *     own safe `error.message` (app/errors.py's envelope), never internals
 *   - `:focus-visible` outlines + Escape-to-close (index.html's helmet
 *     `<style>` + a document keydown listener) and focusable menu rows
 *   - `prefers-reduced-motion`: read once at mount (and kept live via a
 *     MediaQueryList change listener) into `this.state.reducedMotion`,
 *     threaded explicitly into `anim()`/`withMotion()`/`buildSpinner()`
 *     rather than a hidden module-level flag, so every render reflects the
 *     current OS preference. Scope note: the scroll-parallax listener and
 *     the initial iris re-aperture scheduling are gated by the preference's
 *     value AT MOUNT (and the parallax listener also reacts to a live
 *     change via componentDidUpdate); the already-scheduled iris timers are
 *     not retroactively cancelled if the OS preference changes mid-session
 *     — a disclosed, low-impact scope trade-off for a personal-use app.
 *
 * T10 (this segment — the auth shell, plan.md "Frontend" + Feature 2's
 * account layer, AC36): a new top-level `view` state machine
 * ('loading'|'signin'|'home'|'history'|'detail'|'account') alongside the
 * unchanged `stage` machine above — accounts are a screen you're IN, not a
 * stage of analysis. Firebase Auth (vendored compat SDK,
 * `firebase-app-compat.js` + `firebase-auth-compat.js`) runs entirely
 * against a LOCAL EMULATOR (`auth.useEmulator`, plan.md "Auth"); Google is
 * the only sign-in provider (against the emulator every provider renders an
 * identical fake chooser, design-spec.md's Sign-in-provider note). SCREEN-A
 * (Sign in) has no design source — freely designed from the established
 * visual language (flagged for human review, plan.md O4). The nav's
 * previously-decorative "Sign in" pill is now a real, functional control
 * (Sign in ↔ Sign out); every request to this app's own backend goes
 * through one `authorizedFetch()` facade that attaches
 * `Authorization: Bearer <idToken>`; and the `app.js` "No account, no
 * upload" copy — now false — is replaced (O5). 'history'/'detail'/'account'
 * are reserved `view` values with no reachable screen yet (T11).
 *
 * T11 (this segment — history/detail/account, AC36, plan.md "Frontend"):
 * SCREEN-B (photo history, `GET /api/photos` keyset-paginated, "Load more",
 * the exact empty-state copy), SCREEN-C (photo detail — the stored image
 * via the new `AuthorizedImage` component, a latest/prior version switcher
 * reusing CMP-12's tab visuals, the SAME `renderLetter`/CMP-13 letter card
 * SCREEN-3 uses, "Re-run analysis" with AC19's preserve-on-failure made
 * visible — the prior letter/image never leave the screen — and
 * "Delete this photo", which plan.md's Frontend section places on SCREEN-C
 * rather than SCREEN-D), and SCREEN-D (account — the daily-cap/local-
 * storage note, delete-my-account gated on the exact typed confirmation
 * string the backend schema requires). Nav gains functional History/Account
 * links once authenticated (replacing the decorative "How it
 * works"/"Examples" pair, which stay decorative pre-auth); the wordmark
 * becomes a click-to-home affordance since the design gives no other way
 * back to the analyze flow from these screens. Every new fetch goes through
 * the SAME `authorizedFetch()` facade T10 introduced — no second call site
 * attaches its own header.
 *
 * feature-3-analysis-flow, T2 (this segment — the photo-type hint pill +
 * removal of the "Try a sample photo" capability, operator O1, plan.md
 * "Frontend §1/§2"):
 *   - a new `[Type ▾]` shot-detail pill (`state.photoType`, the `PHOTO_TYPES`
 *     data bank, `renderTypeDropdown`) reuses the EXACT SAME CMP-7
 *     `renderShotDetailRow`/`SHOT_DETAIL_BUTTON_STYLE` pattern the existing
 *     `[Focal ▾]`/`[Light ▾]` pills use — a third pill, not a new visual
 *     primitive. Selecting a value ONLY sets `state.photoType` and closes
 *     the menu (AC1) — never `runAnalysis`/`fetch`; the hint is sent with
 *     every analysis as `formData.append('photo_type', ...)` on both real-
 *     upload paths (`handleDrop`/`handleFileInputChange`, AC5).
 *   - the ENTIRE "Try a sample photo" capability is removed (operator O1 —
 *     "no point, the person will get their feedback when they use the tool
 *     after uploading their actual picture", AC6): `SAMPLES`, the
 *     `SAMPLE_*_STYLE` constants, `selectSample`/`runSelectedSample`/
 *     `renderSampleDropdown`/`renderSampleRunAffordance`, `curSample()`, the
 *     `sampleKey` state field, and the "or"/sample UI between the shot-detail
 *     pills and the format line are all deleted, not just unreferenced — the
 *     bundled `app/static/samples/*.jpg` assets are deleted too (a served-
 *     but-unreachable asset would be dishonest). `'auto'` for focal/light is
 *     now simply "no hint" — there is no sample left to inherit from, and a
 *     real upload never had one to inherit from either (feature-2 finding
 *     #4 already cleared `sampleKey` on upload), so `resolvedFocalRecord`/
 *     `resolvedLightRecord` drop their `curSample()` lookup with no change
 *     in real-upload behavior.
 */
(function () {
  'use strict';

  var h = React.createElement;

  // ==========================================================================
  // Inline-style parsing — the design rule is "styling is inline on every
  // element" (design/README.md). Rather than hand-transcribing every
  // style="..."/style-hover="..." attribute into a JS object (transcription-
  // error-prone), `st()` parses the EXACT CSS text copied verbatim from
  // design/Lightnotes App.dc.html into a React style object, and `hoverMerge`
  // composes a base + hover pair into the style-fn every hoverable element
  // uses. This mirrors README's own instruction: "style=... (compiled to
  // React style objects)... style-hover=... port as CSS :hover rules or hover
  // state" — hover *state* (via the Hoverable wrapper below) rather than
  // injected CSS classes, so the "everything is inline" invariant holds with
  // zero stylesheet rules beyond the helmet's fonts/keyframes/reset.
  // ==========================================================================

  function st(cssText) {
    var style = {};
    cssText.split(';').forEach(function (declaration) {
      var colonIndex = declaration.indexOf(':');
      if (colonIndex === -1) return;
      var property = declaration.slice(0, colonIndex).trim();
      var value = declaration.slice(colonIndex + 1).trim();
      if (!property || !value) return;
      var camelProperty = property.replace(/-([a-z])/g, function (_, letter) {
        return letter.toUpperCase();
      });
      style[camelProperty] = value;
    });
    return style;
  }

  function hoverMerge(baseStyle, hoverCss) {
    var hoverStyle = st(hoverCss);
    return function (hovered) {
      return hovered ? Object.assign({}, baseStyle, hoverStyle) : baseStyle;
    };
  }

  /** Tracks hover state for one element and hands (hovered, onEnter, onLeave)
      to a render prop — the "hover state" alternative README's porting notes
      call out for style-hover, keeping every style inline (no CSS classes). */
  class Hoverable extends React.Component {
    constructor(props) {
      super(props);
      this.state = { hovered: false };
      this.onEnter = this.onEnter.bind(this);
      this.onLeave = this.onLeave.bind(this);
    }
    onEnter() { this.setState({ hovered: true }); }
    onLeave() { this.setState({ hovered: false }); }
    render() { return this.props.render(this.state.hovered, this.onEnter, this.onLeave); }
  }

  // ==========================================================================
  // Style constants — one per distinct style="..."/style-hover="..." pair in
  // the source template, in template order. Copied verbatim as CSS text.
  // ==========================================================================

  var NAV_BAR_STYLE = st('position:sticky;top:0;z-index:6;display:flex;align-items:center;justify-content:space-between;padding:15px 36px;background:rgba(247,246,244,.82);backdrop-filter:blur(12px);border-bottom:1px solid rgba(31,30,28,.07)');
  var WORDMARK_WRAP_STYLE = st('display:flex;align-items:center;gap:9px');
  var WORDMARK_RING_STYLE = st('width:15px;height:15px;border-radius:50%;border:2px solid #1f1e1c;display:grid;place-items:center');
  var WORDMARK_DOT_STYLE = st('width:5px;height:5px;border-radius:50%;background:#1f1e1c');
  var WORDMARK_TEXT_STYLE = st("font-family:'Instrument Serif',serif;font-style:italic;font-size:21px");
  var NAV_LINKS_WRAP_STYLE = st('display:flex;align-items:center;gap:26px;font-size:13.5px;color:#6e6a64');
  var NAV_LINK_STYLE = hoverMerge(st('cursor:pointer'), 'color:#1f1e1c');
  var NAV_SIGNIN_STYLE = hoverMerge(
    st('cursor:pointer;color:#1f1e1c;border:1px solid rgba(31,30,28,.25);border-radius:999px;padding:7px 16px'),
    'background:#ffffff'
  );

  var HOME_WRAP_STYLE = st('max-width:820px;margin:0 auto;padding:68px 40px 26px;text-align:center');
  var EYEBROW_STYLE = st('font-size:11.5px;letter-spacing:2.4px;text-transform:uppercase;color:#8a867f;font-weight:600');
  var H1_IDLE_STYLE = st("margin:18px 0 0;font-family:'Instrument Serif',serif;font-weight:400;font-size:58px;line-height:1.04");
  var HERO_SUB_STYLE = st('margin:18px auto 0;max-width:520px;font-size:16.5px;line-height:1.6;color:#6e6a64');
  var DROP_BOX_STYLE = st('max-width:620px;margin:38px auto 0;border:1.5px dashed rgba(31,30,28,.28);border-radius:26px;background:rgba(255,255,255,.66);padding:44px 40px;transition:all .25s ease');
  // T8 §1: dragover/dragenter tint — border -> ink, background -> a brighter
  // translucent white (plan.md's "Real file-input path" open item).
  var DROP_BOX_ACTIVE_EXTRA_STYLE = st('border-color:#1f1e1c;background:rgba(255,255,255,.85)');
  // T8 §1(3): the error state reuses the record-mark ring geometry as its
  // glyph (plan.md: "reuse the record-mark ring as an error glyph") — same
  // design tokens (ink, no new color), no dedicated "error" color exists in
  // the design's token set.
  var ERROR_MARK_RING_STYLE = st('width:54px;height:54px;border-radius:50%;border:2.5px solid #1f1e1c;display:grid;place-items:center');
  var ERROR_MARK_GLYPH_STYLE = st("font-family:'Instrument Serif',serif;font-style:italic;font-size:26px;line-height:1;color:#1f1e1c");
  var ERROR_MESSAGE_STYLE = st('font-size:15px;font-weight:500;text-align:center;max-width:420px');
  var IDLE_CONTENT_WRAP_STYLE = st('display:flex;flex-direction:column;align-items:center;gap:13px');
  var RECORD_MARK_RING_STYLE = st('width:54px;height:54px;border-radius:50%;border:2.5px solid #1f1e1c;display:grid;place-items:center');
  var RECORD_MARK_DOT_STYLE = st('width:16px;height:16px;border-radius:50%;background:#1f1e1c');
  var DRAG_TEXT_STYLE = st('font-size:16px;font-weight:600');
  var SHOT_DETAILS_ROW_STYLE = st('display:flex;align-items:center;justify-content:center;gap:10px;flex-wrap:wrap');
  var DROPDOWN_WRAP_STYLE = st('position:relative');
  var SHOT_DETAIL_BUTTON_STYLE = hoverMerge(
    st('border:1px solid rgba(31,30,28,.18);cursor:pointer;background:rgba(255,255,255,.85);color:#1f1e1c;border-radius:999px;padding:9px 16px;font-size:13px;font-weight:600;display:flex;align-items:center;gap:8px;transition:all .2s ease'),
    'background:#ffffff;border-color:rgba(31,30,28,.35)'
  );
  var SHOT_DETAIL_LABEL_STYLE = st('color:#8a867f;font-weight:500');
  var SHOT_DETAIL_CARET_STYLE = st('font-size:10px;opacity:.6');
  var SHOT_MENU_STYLE = st('position:absolute;left:50%;transform:translateX(-50%);top:calc(100% + 8px);z-index:11;min-width:176px;background:#ffffff;border:1px solid rgba(31,30,28,.1);border-radius:16px;box-shadow:0 30px 70px -25px rgba(31,30,28,.35);padding:6px;text-align:left;animation:kfUp .2s ease both');
  var MENU_ROW_SELECTED_STYLE = st('padding:9px 14px;border-radius:10px;font-size:13px;font-weight:600;background:#f1efeb;color:#1f1e1c');
  var MENU_ROW_UNSELECTED_STYLE = hoverMerge(
    st('padding:9px 14px;border-radius:10px;font-size:13px;font-weight:500;color:#3a3833;cursor:pointer'),
    'background:#f7f6f4'
  );
  var FORMAT_LINE_STYLE = st('font-family:ui-monospace,Menlo,monospace;font-size:11.5px;color:#a09c94');
  var ANALYZING_WRAP_STYLE = st('display:flex;flex-direction:column;align-items:center;gap:14px;padding:8px 0');
  var STATUS_TEXT_STYLE = st('font-size:15px;font-weight:500;animation:kfPulse 1.6s ease-in-out infinite');
  // T8's static analyzing panel (plan.md Frontend Part 2): the filename line
  // and the "Looking at" family list are new elements the design left open
  // (design-spec.md's CMP-10 was a cycling status line + counter, not this
  // shape) — reusing the visual language already established by
  // FORMAT_LINE_STYLE/VIBE_TABS_LABEL_STYLE rather than inventing new
  // primitives. Deliberately no `animation:` on any of these three — a
  // permanently-visible block that pulses forever reads worse than the
  // cycling text it replaces (plan.md "Pulse decision").
  var ANALYZING_FILENAME_STYLE = st('font-family:ui-monospace,Menlo,monospace;font-size:12px;color:#8a867f');
  var ANALYZING_LOOKING_AT_WRAP_STYLE = st('display:flex;flex-direction:column;align-items:center;gap:8px;margin-top:2px');
  var ANALYZING_LOOKING_AT_LABEL_STYLE = st('font-size:10.5px;letter-spacing:2px;text-transform:uppercase;color:#a09c94;font-weight:600');
  var ANALYZING_FAMILY_LIST_STYLE = st('list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:6px;text-align:left');
  var ANALYZING_FAMILY_ITEM_STYLE = st('font-size:13px;line-height:1.55;color:#3a3833');
  var HOW_IT_WORKS_OUTER_STYLE = st('max-width:860px;margin:0 auto;padding:40px 40px 70px');
  var HOW_IT_WORKS_GRID_STYLE = st('border-top:1px solid rgba(31,30,28,.1);padding-top:36px;display:grid;grid-template-columns:1fr 1fr 1fr;gap:30px');
  var HOW_IT_WORKS_NUMERAL_STYLE = st('font-family:ui-monospace,Menlo,monospace;font-size:11px;color:#a09c94');
  var HOW_IT_WORKS_TITLE_STYLE = st('margin-top:10px;font-size:15px;font-weight:600');
  var HOW_IT_WORKS_PROSE_STYLE = st('margin:6px 0 0;font-size:13.5px;line-height:1.6;color:#6e6a64');

  var RESULTS_HEADER_WRAP_STYLE = st('text-align:center;padding:52px 40px 0');
  var H1_RESULTS_STYLE = st("margin:16px 0 0;font-family:'Instrument Serif',serif;font-style:italic;font-weight:400;font-size:52px;line-height:1.05");
  var RESULTS_SUB_STYLE = st('margin:16px auto 0;max-width:500px;font-size:15.5px;line-height:1.6;color:#6e6a64');
  var VIBE_TABS_WRAP_STYLE = st('display:flex;flex-direction:column;align-items:center;gap:10px;margin:30px auto 0');
  var VIBE_TABS_LABEL_STYLE = st('font-size:10.5px;letter-spacing:2px;text-transform:uppercase;color:#a09c94;font-weight:600');
  var VIBE_TABS_TRACK_STYLE = st('display:flex;gap:4px;background:#f1efeb;border-radius:999px;padding:4px');
  var VIBE_TAB_ACTIVE_STYLE = st('border:none;cursor:default;background:#ffffff;color:#1f1e1c;border-radius:999px;padding:8px 16px;font-size:13px;font-weight:600;box-shadow:0 1px 4px rgba(31,30,28,.14)');
  var VIBE_TAB_INACTIVE_STYLE = hoverMerge(
    st('border:none;cursor:pointer;background:transparent;color:#6e6a64;border-radius:999px;padding:8px 16px;font-size:13px;font-weight:500;transition:color .15s ease'),
    'color:#1f1e1c'
  );
  var LETTER_CARD_STYLE = st('max-width:660px;margin:26px auto 0;background:#fffefc;border:1px solid rgba(31,30,28,.09);border-radius:26px;box-shadow:0 40px 90px -45px rgba(31,30,28,.25);padding:50px 58px');
  var LETTER_HEADER_ROW_STYLE = st('display:flex;justify-content:space-between;align-items:center;gap:14px;padding-bottom:20px;border-bottom:1px solid rgba(31,30,28,.08)');
  // Same style string as the results letter header's label pill AND each
  // recipe section marker (design source uses this exact string twice).
  var LABEL_PILL_STYLE = st('font-size:11px;font-weight:600;letter-spacing:1.6px;text-transform:uppercase;background:#f1efeb;border-radius:999px;padding:6px 13px;color:#6e6a64');
  var LETTER_META_STYLE = st('font-family:ui-monospace,Menlo,monospace;font-size:11.5px;color:#a09c94');
  var LETTER_BODY_STYLE = st('font-size:15.5px;line-height:1.75;color:#3a3833');
  var LETTER_OPENER_STYLE = st('margin:24px 0 0');
  var LETTER_VIBE_INTRO_STYLE = st("margin:16px 0 0;font-family:'Instrument Serif',serif;font-style:italic;font-size:17.5px;color:#6e6a64");
  var LETTER_SHOT_NOTE_STYLE = st('margin:12px 0 0;font-size:13.5px;line-height:1.65;color:#8a867f');
  var SECTION_MARKER_WRAP_STYLE = st('margin:28px 0 0');
  var SECTION_PROSE_STYLE = st('margin:14px 0 0');
  var CHIP_STYLE = st('font-family:ui-monospace,Menlo,monospace;font-weight:600;font-size:12.5px;background:#f1efeb;border-radius:6px;padding:2px 7px;white-space:nowrap');
  var LETTER_CLOSING_STYLE = st('margin:26px 0 0');
  var LETTER_SIGNOFF_STYLE = st('margin:28px 0 0;font-style:italic;font-size:17px');
  var PS_ROW_STYLE = st('margin-top:26px;padding-top:18px;border-top:1px solid rgba(31,30,28,.08);font-size:13px;line-height:1.6;color:#8a867f');
  var ACTIONS_ROW_STYLE = st('display:flex;align-items:center;justify-content:center;gap:12px;margin:30px 0 60px');
  var COPY_BUTTON_STYLE = hoverMerge(
    st('border:none;cursor:pointer;background:#1f1e1c;color:#f7f6f4;border-radius:999px;padding:12px 22px;font-size:13.5px;font-weight:500;transition:all .2s ease'),
    'background:#000000;transform:translateY(-1px)'
  );
  var RESET_BUTTON_STYLE = hoverMerge(
    st('cursor:pointer;background:transparent;border:1px solid rgba(31,30,28,.25);border-radius:999px;padding:11px 20px;font-size:13.5px;font-weight:500;color:#1f1e1c;transition:all .2s ease'),
    'background:#ffffff'
  );
  var FOOTER_STYLE = st('margin-top:auto;padding:26px 40px 30px;text-align:center;font-family:ui-monospace,Menlo,monospace;font-size:11px;letter-spacing:1.5px;color:#a09c94');
  var BG_FIXED_LAYER_STYLE = st('position:fixed;inset:0;overflow:hidden;pointer-events:none;z-index:0');
  var CONTENT_COLUMN_STYLE = st('position:relative;z-index:1;min-height:100vh;display:flex;flex-direction:column');

  // T10 — SCREEN-A (Sign in) has NO design source (design-spec.md explicitly
  // records "no empty/returning-user, auth, or Sign in screen"; the nav pill
  // was decorative). Designed freely from the established visual language —
  // warm paper, ink pill, the letter-card surface/shadow, Instrument Serif
  // headline — reusing tokens rather than inventing new ones. Flagged for
  // human review at plan.md's O4, per the "Frontend design source" rule.
  var SIGNIN_WRAP_STYLE = st('max-width:460px;margin:0 auto;padding:120px 40px 100px;text-align:center');
  var SIGNIN_HEADLINE_STYLE = st("margin:18px 0 0;font-family:'Instrument Serif',serif;font-weight:400;font-size:44px;line-height:1.08");
  var SIGNIN_CARD_STYLE = st('margin-top:34px;background:#fffefc;border:1px solid rgba(31,30,28,.09);border-radius:26px;box-shadow:0 40px 90px -45px rgba(31,30,28,.25);padding:46px 42px;display:flex;flex-direction:column;align-items:center;gap:16px');
  var SIGNIN_ERROR_WRAP_STYLE = st('display:flex;flex-direction:column;align-items:center;gap:13px');
  var SIGNIN_NOTE_STYLE = st('margin:0;font-size:13px;line-height:1.6;color:#8a867f');
  var GOOGLE_BUTTON_STYLE = hoverMerge(
    st('border:none;cursor:pointer;background:#1f1e1c;color:#f7f6f4;border-radius:999px;padding:13px 26px;font-size:14.5px;font-weight:500;display:flex;align-items:center;gap:9px;transition:all .2s ease'),
    'transform:translateY(-1px);background:#000000'
  );
  var GOOGLE_BUTTON_DISABLED_EXTRA_STYLE = st('opacity:.55;cursor:default');
  var LOADING_WRAP_STYLE = st('max-width:460px;margin:0 auto;padding:180px 40px;text-align:center');

  // T11 — SCREEN-B (history), SCREEN-C (detail/re-run), SCREEN-D (account).
  // Same "no design source, designed freely from the established visual
  // language" note as SCREEN-A (plan.md O4) — reuses CMP-4 hero, CMP-8/15
  // button tokens, CMP-12 vibe-tab tokens (VIBE_TABS_*), and CMP-13/14
  // letter-card tokens rather than inventing new primitives, per plan.md
  // "Frontend": "reuse existing components... no new visual primitives".
  var NAV_LINK_BUTTON_RESET_STYLE = { border: 'none', background: 'transparent', padding: 0, margin: 0, font: 'inherit' };

  var HISTORY_WRAP_STYLE = st('max-width:760px;margin:0 auto;padding:68px 40px 90px');
  var HISTORY_LIST_STYLE = st('display:flex;flex-direction:column;gap:12px;margin-top:30px');
  var HISTORY_ROW_STYLE = hoverMerge(
    st('display:flex;align-items:center;gap:16px;padding:14px 16px;border:1px solid rgba(31,30,28,.09);border-radius:16px;background:#ffffff;cursor:pointer;text-align:left;width:100%;transition:all .15s ease'),
    'border-color:rgba(31,30,28,.25);background:#fffefc'
  );
  var HISTORY_THUMB_STYLE = { width: 56, height: 56, borderRadius: 10, objectFit: 'cover', flexShrink: 0 };
  var HISTORY_ROW_FILENAME_STYLE = st('font-size:14.5px;font-weight:600;color:#1f1e1c');
  var HISTORY_ROW_META_STYLE = st('font-family:ui-monospace,Menlo,monospace;font-size:11px;color:#a09c94;margin-top:3px');
  var HISTORY_EMPTY_STYLE = st('margin-top:60px;text-align:center;font-size:14.5px;color:#8a867f');
  var THUMB_PLACEHOLDER_STYLE = { background: '#f1efeb' };

  var DETAIL_WRAP_STYLE = st('max-width:760px;margin:0 auto;padding:52px 40px 90px');
  var DETAIL_BACK_LINK_STYLE = hoverMerge(
    st('cursor:pointer;border:none;background:transparent;padding:0;font-size:13px;color:#6e6a64;display:inline-flex;align-items:center;gap:6px;font-family:inherit'),
    'color:#1f1e1c'
  );
  var DETAIL_IMAGE_WRAP_STYLE = st('margin-top:22px;border-radius:20px;overflow:hidden;max-width:660px;margin-left:auto;margin-right:auto');
  var DETAIL_ACTIONS_ROW_STYLE = st('display:flex;align-items:center;justify-content:center;gap:12px;margin:26px 0 0;flex-wrap:wrap');
  var DETAIL_STATUS_ROW_STYLE = st('display:flex;align-items:center;justify-content:center;gap:10px;margin-top:16px');
  var DETAIL_RERUN_ERROR_STYLE = st('font-size:13.5px;font-weight:500;color:#1f1e1c;text-align:center;max-width:480px;margin:14px auto 0');

  var ACCOUNT_WRAP_STYLE = st('max-width:560px;margin:0 auto;padding:68px 40px 90px');
  var ACCOUNT_NOTE_STYLE = st('font-size:13.5px;line-height:1.65;color:#6e6a64;margin:14px 0 0');
  var ACCOUNT_CARD_STYLE = st('margin-top:30px;background:#fffefc;border:1px solid rgba(31,30,28,.09);border-radius:26px;box-shadow:0 40px 90px -45px rgba(31,30,28,.25);padding:40px 42px;display:flex;flex-direction:column;gap:14px');
  var ACCOUNT_LABEL_STYLE = st('font-size:11px;font-weight:600;letter-spacing:1.6px;text-transform:uppercase;color:#8a867f');
  var ACCOUNT_CONFIRM_INPUT_STYLE = st('border:1px solid rgba(31,30,28,.2);border-radius:10px;padding:10px 13px;font-size:14px;font-family:inherit;color:#1f1e1c;background:#ffffff;width:100%;box-sizing:border-box');
  var ACCOUNT_DANGER_BUTTON_STYLE = hoverMerge(
    st('border:none;cursor:pointer;background:#1f1e1c;color:#f7f6f4;border-radius:999px;padding:12px 22px;font-size:13.5px;font-weight:500;transition:all .2s ease;align-self:flex-start'),
    'background:#000000'
  );
  var ACCOUNT_DANGER_BUTTON_DISABLED_EXTRA_STYLE = st('opacity:.4;cursor:default');

  // ==========================================================================
  // 1. CONTENT DATA — verbatim from design/Lightnotes App.dc.html's logic
  //    class (design/README.md "Content data"). VIBES/FOCALS/LIGHTS/SIGNOFFS
  //    are permanent UI content (plan.md "Client-side data banks kept from
  //    the design — not backend concerns").
  //
  //    PHOTO_TYPES (feature-3, T2): the new pre-upload genre hint bank,
  //    mirroring FOCALS/LIGHTS' `{k, label}` shape exactly — a third
  //    shot-detail pill, not a new data primitive. `k` is the literal value
  //    sent as the `photo_type` form field (`app/schemas.py::PhotoTypeHint`
  //    allowlist); `auto` sends no genre hint (the backend's
  //    `_describe_shot_context` omits the phrase for `auto`).
  //
  //    The "Try a sample photo" capability (its SAMPLES data bank, the
  //    SAMPLE_*_STYLE constants, and every function that read them) is
  //    REMOVED entirely as of feature-3 T2 (operator O1) — see this file's
  //    header docstring.
  // ==========================================================================

  // T8's static analyzing panel (plan.md Frontend Part 2, replacing the old
  // cycling `STATUS` feed): the four metric FAMILIES `_build_user_prompt`
  // actually sends (app/services/recipe.py), one label per bulleted line in
  // that prompt — verified by test_analyzing_panel_families_match_the_prompt
  // so this list can never claim work the backend doesn't do (the old
  // ticker's `'Checking noise at 100%…'` line named a metric that does not
  // exist in ImageMetrics and a percentage that was never actually 100%).
  var ANALYZING_METRIC_FAMILIES = [
    { label: 'Exposure', detail: 'brightness, and clipping in the highlights and shadows' },
    { label: 'Contrast', detail: 'the tonal spread across the frame' },
    { label: 'White balance', detail: 'the colour cast, and how warm or cool it reads' },
    { label: 'Sharpness', detail: 'edge detail, measured at full resolution' }
  ];

  // T8's static analyzing panel renders `pendingFileName` (plain `file.name`
  // off the browser File object) as its own line — a new DISPLAY sink for
  // untrusted input (plan.md Input surface row 6, threat T2). Defined here in
  // T7, ahead of that render, so the sink never ships without its guard.
  // `file.name` is never sanitized client-side (the server's
  // `sanitize_filename` shapes only the STORED/returned name — it remains
  // authoritative, ASVS 2.2.2). React renders this as a plain TEXT CHILD —
  // this file never opts out of React's default escaping anywhere — so
  // HTML/JS injection is structurally impossible regardless of this
  // function; the clamp below exists for LAYOUT (a pathological name must
  // not wreck it) and Trojan-Source / RTL-spoof resistance, not XSS.
  var DISPLAY_FILE_NAME_MAX_LENGTH = 64;
  // Strips ASCII control chars (incl. DEL) and the Unicode bidirectional
  // format/override/isolate characters the "Trojan Source" attack class
  // abuses (ALM, LRM/RLM, LRE/RLE/PDF/LRO/RLO, LRI/RLI/FSI/PDI) to make a
  // filename visually read as something other than its real byte sequence.
  // The set is the FULL Unicode Bidi_Control property, not a subset: U+061C
  // (ARABIC LETTER MARK) is a bidi control too, and U+200B-U+200D (the
  // zero-width space/non-joiner/joiner) are invisible code points JS `\s`
  // does NOT collapse - both would otherwise survive a clamp whose stated
  // job is that no bidi or invisible code point reaches the DOM.
  var UNSAFE_DISPLAY_CHAR_PATTERN = /[\u0000-\u001f\u007f\u061c\u200b-\u200d\u200e\u200f\u202a-\u202e\u2066-\u2069]/g;

  function displayFileName(rawName) {
    var cleaned = String(rawName || '')
      .replace(UNSAFE_DISPLAY_CHAR_PATTERN, '')
      .replace(/\s+/g, ' ')
      .trim();
    if (!cleaned) return 'your photo';
    if (cleaned.length <= DISPLAY_FILE_NAME_MAX_LENGTH) return cleaned;
    return cleaned.slice(0, DISPLAY_FILE_NAME_MAX_LENGTH) + '…';
  }

  // Finding #3 — the minimum time the analyzing spinner shows before results
  // may replace it, so a fast response doesn't flash the spinner/panel past
  // the user before they can register it — long enough to read as an
  // intentional beat, short enough not to feel like a stall on an already-
  // fast reply. This is a floor, never a wait: results appear as soon as
  // BOTH the response has arrived AND this has elapsed. It is enforced by a
  // one-shot timer, independent of the 750ms backstop interval (see
  // runAnalysis / _beginAnalyzePending).
  var MIN_ANALYZE_ANIMATION_MS = 1400;

  var SIGNOFFS = [
    'Happy developing, — L.',
    'Stay sharp, — L.',
    'Yours in good light, — L.',
    "Don't be negative, — L.",
    'Everything develops in time, — L.',
    'f/8 and be there, — L.',
    'Chase the light, — L.',
    'Focus on the good parts, — L.',
    'Till the next frame, — L.',
    "You've got great composure, — L.",
    "Golden hour's calling, — L.",
    'Zoom out, breathe, zoom in, — L.',
    'I shutter to think how good this will look printed, — L.',
    'Make every pixel count, — L.',
    'Chin up, highlights down, — L.'
  ];

  var VIBES = [
    { k: 'natural', label: 'Natural' },
    { k: 'contrast', label: 'High contrast' },
    { k: 'cinematic', label: 'Cinematic' },
    { k: 'film', label: 'Film · vintage' }
  ];

  var FOCALS = [
    { k: 'auto', label: 'Auto · from photo' },
    { k: '16', label: '16 mm', note: 'At 16 mm everything leans — expect stretched corners and a huge sky' },
    { k: '24', label: '24 mm', note: 'At 24 mm the frame swallows the scene whole, foreground doing the talking' },
    { k: '35', label: '35 mm', note: 'At 35 mm the frame sits close to how you saw it standing there' },
    { k: '50', label: '50 mm', note: 'At 50 mm the perspective is honest — what you framed is what you get' },
    { k: '85', label: '85 mm', note: 'At 85 mm the background stacks up soft and close behind the subject' },
    { k: '135', label: '135 mm', note: 'At 135 mm the layers compress toward each other — lovely for isolation' },
    { k: '200', label: '200 mm', note: 'At 200 mm the air itself shows up — expect a little haze between the layers' }
  ];

  var LIGHTS = [
    { k: 'auto', label: 'Auto · from photo', short: '', note: '' },
    { k: 'front', label: 'Front light', short: 'front light', note: 'front light keeps everything open and even, so the contrast is yours to add' },
    { k: 'side', label: 'Side light', short: 'side light', note: 'side light is doing the sculpting — protect those shadow gradients' },
    { k: 'back', label: 'Backlight', short: 'backlight', note: 'backlight rims the edges and starves the core, so lift shadows with intent' },
    { k: 'shade', label: 'Open shade', short: 'open shade', note: 'open shade runs flat and cool — the warmth will have to come from you' }
  ];

  // feature-3, T2 — the pre-upload photo-type/genre hint (plan.md "Frontend
  // §1"), a third shot-detail pill alongside FOCALS/LIGHTS. `k` values match
  // `app/schemas.py::PhotoTypeHint`'s allowlist exactly (auto/portrait/
  // scenic/landscape) — the server rejects anything else with a 422.
  var PHOTO_TYPES = [
    { k: 'auto', label: 'Auto · from photo' },
    { k: 'portrait', label: 'Portrait' },
    { k: 'scenic', label: 'Scenic' },
    { k: 'landscape', label: 'Landscape' }
  ];

  // Inline SVG feTurbulence noise tile (180px) — the film-grain overlay texture.
  var GRAIN = 'url("data:image/svg+xml;utf8,<svg xmlns=\'http://www.w3.org/2000/svg\' width=\'180\' height=\'180\'><filter id=\'n\'><feTurbulence type=\'fractalNoise\' baseFrequency=\'0.8\' numOctaves=\'2\' stitchTiles=\'stitch\'/></filter><rect width=\'180\' height=\'180\' filter=\'url(%23n)\' opacity=\'0.55\'/></svg>")';

  // Shipped defaults for the design tool's dev-only `motion`/`grain` tweaks —
  // there is no tweak-prop system in the real app (plan.md drops `screen`/
  // `sample`/`motion`/`grain` as dev preview overrides), so this constant
  // simply fixes the ambient-speed value the design ships with.
  // Whether motion is OFF entirely is now driven by `prefers-reduced-motion`
  // (this.state.reducedMotion, plan.md open item #6) — threaded explicitly
  // into anim()/withMotion()/buildSpinner() below rather than a hidden
  // module-level flag, so it reacts correctly to a live OS-preference change.
  var MOTION_MULTIPLIER = 1.5;
  var GRAIN_ENABLED = true;

  // ==========================================================================
  // 2. Animated background — aperture-blade geometry + generative layout,
  //    ported VERBATIM from design/Lightnotes App.dc.html. See
  //    design/README.md "Animated background" for the full non-regression
  //    contract (3-5 lenses, S/M/L size buckets, >=60% initial visibility,
  //    no two lenses ever visually overlap at any scroll/drift phase, lens
  //    centers out of the content column).
  // ==========================================================================

  /**
   * Transform for one aperture blade (thin horizontal bar rotated about the lens center).
   *   a  — base angle in degrees (i * 60 for the six blades)
   *   s  — lens diameter in px
   *   dF — aperture fraction: the blade chord sits dF·s from center.
   *        0.21 = wide open (rest). fireIris() animates dF within [0.12, 0.26].
   * Geometry is tuned as a set — changing one term alone re-creates a hexagram-star bug:
   *   rotate(a + (0.21−dF)·220)  blades twist as the iris stops down, like a real lens
   *   translate(s·dF/3, −s·dF)   pinwheel offset: each blade extends past ONE hexagon
   *                              vertex only, so blades overlap like leaves, never a star
   *   scaleX(dF/0.21)            blade length scales with the opening, keeping the
   *                              pinwheel valid at every f-stop
   * Blade bar at rest: width 0.36·s, height max(1.5, 0.004·s), centered via margin −0.18·s.
   */
  function bladeT(a, s, dF) {
    return 'rotate(' + (a + (0.21 - dF) * 220).toFixed(1) + 'deg) translate(' + (s * dF / 3).toFixed(1) + 'px,' + (-s * dF).toFixed(1) + 'px) scaleX(' + (dF / 0.21).toFixed(3) + ')';
  }

  /** CSS animation shorthand, speed-scaled by MOTION_MULTIPLIER — 'none' when
      `reduced` is true (prefers-reduced-motion, plan.md open item #6). */
  function anim(name, dur, delay, ease, reduced) {
    if (reduced) return 'none';
    return name + ' ' + (dur / MOTION_MULTIPLIER).toFixed(2) + 's ' + (ease || 'ease-in-out') + ' ' + (delay || 0) + 's infinite';
  }

  /** Strips a baked-in `animation` from an `st()`-parsed style constant when
      `reduced` is true — used for the few static style constants that embed
      a fixed keyframe animation (dropdown-open kfUp, the analyzing status
      pulse, the results-screen kfUp entrance) that prefers-reduced-motion
      must also disable. Returns the original object unchanged otherwise
      (no allocation on the common, motion-enabled path). */
  function withMotion(styleObject, reduced) {
    if (!reduced || !styleObject || !styleObject.animation) return styleObject;
    return Object.assign({}, styleObject, { animation: 'none' });
  }

  // ==========================================================================
  // 3. Single-source letter <-> clipboard contract (plan.md "Letter <->
  //    clipboard single-source contract"): renderLetter and recipeText both
  //    read the SAME `result` object (shaped exactly like the backend's
  //    AnalysisResult) so the letter card and the copied text can never
  //    drift apart from each other.
  // ==========================================================================

  /** Builds the letter card's content column (opener, italic vibe intro, the
      client-composed shot-note line, the three recipe sections, the fixed
      closing line, and the sign-off) — reads result.vibes[vibeKey].sections,
      the same segment arrays recipeText() below reads for the clipboard.
      `shotNote` is omitted entirely when empty — a real upload with no
      known/picked focal or light (T8) has nothing honest to say there,
      unlike the mock's always-seeded sample data. */
  function renderLetter(result, vibeKey, shotNote, signOff) {
    var vibe = result.vibes[vibeKey] || result.vibes.natural;
    var sectionElements = vibe.sections.map(function (section, sectionIndex) {
      return h('div', { key: 'section-' + sectionIndex },
        h('div', { key: 'marker', style: SECTION_MARKER_WRAP_STYLE }, h('span', { style: LABEL_PILL_STYLE }, section.label)),
        h('p', { key: 'prose', style: SECTION_PROSE_STYLE }, section.segs.map(function (segment, segmentIndex) {
          return segment.c !== undefined
            ? h('strong', { key: segmentIndex, style: CHIP_STYLE }, segment.c)
            : h('span', { key: segmentIndex }, segment.t);
        }))
      );
    });
    var openingElements = [
      h('p', { key: 'opener', style: LETTER_OPENER_STYLE }, result.opener),
      h('p', { key: 'intro', style: LETTER_VIBE_INTRO_STYLE }, vibe.intro)
    ];
    if (shotNote) {
      openingElements.push(h('p', { key: 'shot-note', style: LETTER_SHOT_NOTE_STYLE }, shotNote));
    }
    return openingElements.concat(sectionElements, [
      h('p', { key: 'closing', style: LETTER_CLOSING_STYLE }, 'If it still feels shy of finished, walk away for ten minutes and look again. It won’t be.'),
      h('p', { key: 'sign-off', style: LETTER_SIGNOFF_STYLE }, signOff)
    ]);
  }

  /** Plain-text recipe for the clipboard — generated from the SAME `result`
      object + vibe key the letter renders, so copy and letter can never
      drift apart (mirrors design/Lightnotes App.dc.html's recipeText()). */
  function recipeText(result, vibeKey) {
    var vibe = result.vibes[vibeKey] || result.vibes.natural;
    var vibeLabel = (VIBES.filter(function (tab) { return tab.k === vibeKey; })[0] || {}).label || vibeKey;
    var sectionBlocks = vibe.sections.map(function (section) {
      var chipLines = section.segs
        .filter(function (segment) { return segment.c !== undefined; })
        .map(function (segment) { return '  • ' + segment.c; });
      return section.label.replace(' · ', ' ').toUpperCase() + '\n' + chipLines.join('\n');
    });
    return 'LIGHTNOTES — ' + result.file + '\nVibe: ' + vibeLabel + '\n\n' + sectionBlocks.join('\n\n');
  }

  /** The "record button" spinner — the analyzing morph of the idle drop-zone
      mark (same 54px footprint): pulsing ink dot + rotating top-arc ring,
      always at a fixed speed (kfSpin .9s / kfPulse 1.2s) independent of the
      ambient motion multiplier — matches the design source exactly. When
      `reduced` is true (prefers-reduced-motion, T8) both animations are
      disabled entirely — a static, non-spinning "analyzing" mark. */
  function buildSpinner(reduced) {
    return h('div', { style: { position: 'relative', width: 54, height: 54, display: 'grid', placeItems: 'center' } },
      h('div', { key: 'ring', style: { position: 'absolute', inset: 0, borderRadius: '50%', border: '2.5px solid rgba(31,30,28,.15)', borderTopColor: '#1f1e1c', animation: reduced ? 'none' : 'kfSpin .9s linear infinite' } }),
      h('div', { key: 'dot', style: { width: 16, height: 16, borderRadius: '50%', background: '#1f1e1c', animation: reduced ? 'none' : 'kfPulse 1.2s ease-in-out infinite' } })
    );
  }

  // ==========================================================================
  // Auth — Firebase Auth against a LOCAL EMULATOR ONLY (T10, plan.md "Auth" +
  // CLAUDE.md's Auth provider note). This app has no real Firebase project;
  // FIREBASE_CONFIG is a PUBLIC, load-bearing PLACEHOLDER — the `demo-`
  // project-id prefix is what makes the Firebase SDK treat every call as
  // emulator-only, and `apiKey` carries no privilege in that mode. It is
  // safe to commit (see plan.md "Frontend Firebase config is not a secret").
  //
  // `auth.useEmulator(url)` is firebase-compat's equivalent of the modular
  // API's `connectAuthEmulator` — the compat build (vendored below) exposes
  // no global `connectAuthEmulator` function, only `Auth#useEmulator`
  // (confirmed against the vendored bundle before wiring this up).
  // ==========================================================================

  var FIREBASE_CONFIG = {
    apiKey: 'demo-api-key',
    projectId: 'demo-lightnotes',
    authDomain: 'demo-lightnotes.firebaseapp.com'
  };
  var AUTH_EMULATOR_URL = 'http://127.0.0.1:9099';

  firebase.initializeApp(FIREBASE_CONFIG);
  var auth = firebase.auth();
  auth.useEmulator(AUTH_EMULATOR_URL, { disableWarnings: true });

  // Fetch timeouts (finding #4 — a real browser session hung forever with an
  // EMPTY console against a dead-but-accepting port, a WSL relay that ACKs the
  // connection but never answers). A generous ceiling for /analyze (Claude
  // alone can take ~60s) and a shorter one for the small JSON /api/* calls.
  var ANALYZE_FETCH_TIMEOUT_MS = 120000;
  var API_FETCH_TIMEOUT_MS = 30000;
  // The single user-facing message for any aborted/timed-out backend call —
  // shown through the SAME inline error UI every fetch failure already uses
  // (the analyze 'error' stage; each /api/* screen's own error line).
  var SERVER_NOT_RESPONDING_MESSAGE = 'The server isn’t responding. Please try again in a moment.';

  /** Wraps `fetch` with an AbortController deadline so a request against a
      dead-but-accepting socket can never hang forever (finding #4). On the
      deadline the request is aborted and the promise rejects with a tagged
      (`isTimeout`) Error carrying SERVER_NOT_RESPONDING_MESSAGE, which every
      caller's existing `.catch` surfaces as inline error text. Degrades to a
      plain `fetch` where `AbortController` is unavailable (never worse than
      today's behavior). */
  function fetchWithTimeout(url, options, timeoutMs) {
    if (typeof AbortController === 'undefined') return fetch(url, options);
    var controller = new AbortController();
    var requestOptions = Object.assign({}, options, { signal: controller.signal });
    var timedOut = false;
    var timer = setTimeout(function () { timedOut = true; controller.abort(); }, timeoutMs);
    return fetch(url, requestOptions).then(
      function (response) { clearTimeout(timer); return response; },
      function (error) {
        clearTimeout(timer);
        if (timedOut || (error && error.name === 'AbortError')) {
          var timeoutError = new Error(SERVER_NOT_RESPONDING_MESSAGE);
          timeoutError.isTimeout = true;
          throw timeoutError;
        }
        throw error;
      }
    );
  }

  /**
   * The single fetch wrapper every call to this app's own backend goes
   * through (`/analyze` here; `/api/*` in T11) — attaches
   * `Authorization: Bearer <idToken>` for the CURRENTLY signed-in user
   * (AC36's token-attachment requirement, kept in one facade rather than
   * inlined at each call site per code-standards). Rejects if no user is
   * signed in; every caller only runs from a `view`/`stage` that already
   * requires an authenticated user, so that should be unreachable in
   * practice, not a normal error path.
   *
   * `timeoutMs` (finding #4) defaults to the short API deadline; the analyze
   * call passes ANALYZE_FETCH_TIMEOUT_MS for its much longer budget.
   */
  function authorizedFetch(url, options, timeoutMs) {
    var user = auth.currentUser;
    if (!user) return Promise.reject(new Error('Not signed in.'));
    return user.getIdToken().then(function (idToken) {
      var requestOptions = Object.assign({}, options);
      requestOptions.headers = Object.assign({}, options && options.headers, { Authorization: 'Bearer ' + idToken });
      return fetchWithTimeout(url, requestOptions, timeoutMs || API_FETCH_TIMEOUT_MS);
    });
  }

  /** Turns a `signInWithPopup` rejection into the same honest, plain-
      language style the analyze flow's error stage uses (T8's
      renderErrorBoxContent). The overwhelmingly common cause in this
      local-only app is the auth emulator not running, so every unexpected
      code funnels to that message rather than surfacing a raw Firebase
      error code; a user-initiated cancel is not a failure worth showing. */
  function describeAuthError(error) {
    var code = (error && error.code) || '';
    if (code === 'auth/popup-closed-by-user' || code === 'auth/cancelled-popup-request') {
      return null;
    }
    if (code === 'auth/popup-blocked') {
      return 'Your browser blocked the sign-in popup. Allow popups for this site and try again.';
    }
    return 'Couldn’t reach the sign-in service. Make sure the local auth emulator is running (`make auth`) and try again.';
  }

  /**
   * Renders an image from a URL that requires `Authorization: Bearer` (T11
   * — `/api/photos/{id}/image`). A plain `<img src>` cannot attach that
   * header, so this fetches the bytes through `authorizedFetch()`, turns
   * them into an object URL, and revokes it on unmount/src change (no
   * leaked blob URLs). One component, two call sites (the history list's
   * thumbnails and SCREEN-C's stored-image display) — SOLID's single
   * responsibility, not duplicated per screen.
   */
  // A browser's <img> cannot decode a RAW camera original (the stored bytes
  // for these extensions), so fetching one only downloads up to ~50MB to end
  // in a broken glyph. These are skipped fetch-first and shown as the
  // placeholder instead (mirrors app/services/decode.py's RAW_EXTENSIONS).
  var NON_RENDERABLE_EXTENSIONS = ['nef', 'cr3', 'arw', 'dng'];

  class AuthorizedImage extends React.Component {
    constructor(props) {
      super(props);
      this.state = { objectUrl: null, failed: false };
    }
    componentDidMount() { this._load(this.props.src); }
    componentDidUpdate(prevProps) {
      if (prevProps.src !== this.props.src) this._load(this.props.src);
    }
    componentWillUnmount() { this._revokeCurrent(); }
    _revokeCurrent() {
      if (this.state.objectUrl) URL.revokeObjectURL(this.state.objectUrl);
    }
    _isNonRenderable() {
      var ext = (this.props.extension || '').toLowerCase();
      return NON_RENDERABLE_EXTENSIONS.indexOf(ext) !== -1;
    }
    _load(src) {
      this._revokeCurrent();
      this.setState({ objectUrl: null, failed: false });
      // A RAW original can't be shown in an <img>: skip the (potentially
      // huge) fetch entirely and render the placeholder immediately. jpg/
      // jpeg/png/webp/etc. still fetch as before.
      if (this._isNonRenderable()) {
        this.setState({ failed: true });
        return;
      }
      authorizedFetch(src)
        .then((response) => {
          if (!response.ok) throw new Error('image fetch failed');
          return response.blob();
        })
        .then((blob) => this.setState({ objectUrl: URL.createObjectURL(blob) }))
        .catch(() => this.setState({ failed: true }));
    }
    render() {
      var placeholderStyle = Object.assign({}, this.props.style, THUMB_PLACEHOLDER_STYLE);
      if (this.state.failed || !this.state.objectUrl) return h('div', { style: placeholderStyle });
      // onError catches the fetch-succeeded-but-undecodable case (a corrupt
      // JPEG, or a raster route that returned bytes the browser can't
      // render): flip to the same 'failed' placeholder instead of leaving a
      // broken-image glyph on screen.
      return h('img', {
        src: this.state.objectUrl,
        alt: this.props.alt || '',
        style: this.props.style,
        onError: () => this.setState({ failed: true })
      });
    }
  }

  /** Shot-context meta line + note for a STORED ResultVersion's own
      focal/light columns (T11, SCREEN-C) — same derivation as the
      just-analyzed results screen's resolvedFocalRecord()/
      resolvedLightRecord() (App methods below), but reading a version's
      own recorded values rather than live component state, since a stored
      photo's shot context doesn't change after the fact. Kept as a
      standalone pure function rather than refactoring those two methods,
      to avoid touching the already-verified SCREEN-3 code path. */
  function buildShotMetaAndNote(focalKey, lightKey) {
    var focalRecord = focalKey && focalKey !== 'auto' ? (FOCALS.filter(function (f) { return f.k === focalKey; })[0] || null) : null;
    var lightRecord = lightKey && lightKey !== 'auto' ? (LIGHTS.filter(function (l) { return l.k === lightKey; })[0] || null) : null;
    var shotMeta = (focalRecord ? focalRecord.label : 'Focal length not specified') + ' · ' + (lightRecord ? lightRecord.short : 'light not specified');
    var noteParts = [];
    if (focalRecord && focalRecord.note) noteParts.push(focalRecord.note);
    if (lightRecord && lightRecord.note) noteParts.push(lightRecord.note);
    var shotNote = noteParts.length ? noteParts.join(', and ') + '. I’ve folded that into the moves below.' : '';
    return { shotMeta: shotMeta, shotNote: shotNote };
  }

  /** Readable date for a photo row/detail header — `created_at` is an ISO
      timestamp from the DB, shown in the caller's own locale. */
  function formatPhotoDate(isoTimestamp) {
    var parsed = new Date(isoTimestamp);
    return isNaN(parsed.getTime()) ? isoTimestamp : parsed.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
  }

  /** Readable file size (bytes/KB/MB) for a photo row. */
  function formatByteSize(byteSize) {
    if (byteSize >= 1024 * 1024) return (byteSize / (1024 * 1024)).toFixed(1) + ' MB';
    if (byteSize >= 1024) return Math.round(byteSize / 1024) + ' KB';
    return byteSize + ' B';
  }

  /** Extracts the backend's safe `error.message` from a JSON error
      envelope (app/errors.py's shape), falling back to `fallbackMessage`
      for a network failure or an unparseable body — the same pattern T8's
      `runAnalysis` established, reused by T11's history/detail/account
      fetches rather than re-implemented per call site. */
  function readErrorEnvelope(response, body, fallbackMessage) {
    if (response.ok) return null;
    return (body && body.error && body.error.message) || fallbackMessage;
  }

  // ==========================================================================
  // 4. The App component — state machine + persistent shell + the generative
  //    background, ported from design/Lightnotes App.dc.html's Component class.
  // ==========================================================================

  /** Reads the current `prefers-reduced-motion` OS preference, tolerating
      environments without `matchMedia` (returns a MediaQueryList-shaped
      stand-in with `matches: false` so callers never need a null check). */
  function readReducedMotionQuery() {
    if (typeof window.matchMedia !== 'function') return { matches: false };
    return window.matchMedia('(prefers-reduced-motion: reduce)');
  }

  // Client pre-check allowlist (plan.md §1: "cheap client-side pre-check") —
  // advisory only, purely for fast user feedback on an obviously wrong file;
  // the backend (app/services/decode.py) is the actual authority and
  // re-validates every upload regardless of what the client already checked.
  var ACCEPTED_UPLOAD_EXTENSIONS = ['nef', 'cr3', 'arw', 'dng', 'jpg', 'jpeg', 'png'];

  function extensionOf(filename) {
    var parts = (filename || '').split('.');
    return parts.length > 1 ? parts[parts.length - 1].toLowerCase() : '';
  }

  // The session-scoped fields, at their initial values (finding-ledger row
  // 25). The constructor initializer and the sign-out branch of the
  // onAuthStateChanged handler are the ONLY two consumers; both spread this,
  // so a new session-scoped field cannot be added to one and forgotten in
  // the other the way `pendingFileName`/`vibe`/`signIdx` used to drift —
  // those three survived sign-out into the next sign-in (possibly a
  // different account on a shared machine), which is exactly the bug this
  // factory makes structurally impossible to reintroduce.
  //
  function initialSessionState() {
    return {
      stage: 'idle', copied: false, signIdx: -1,
      vibe: 'natural', openMenu: null, photoType: 'auto', focalKey: 'auto', lightKey: 'auto',
      result: null, dragActive: false, errorMessage: null, pendingFileName: null,
      photosList: [], photosNextCursor: null, photosLoading: false, photosLoaded: false,
      photosError: null, detailPhotoId: null, detailPhoto: null, detailLoading: false,
      detailError: null, detailVersionIndex: 0, detailVibe: 'natural', detailRerunBusy: false,
      detailRerunError: null, detailDeleteBusy: false, detailDeleteError: null,
      accountConfirmText: '', accountDeleteBusy: false, accountDeleteError: null
    };
  }

  class App extends React.Component {
    constructor(props) {
      super(props);
      // stage: 'idle' (home) | 'analyzing' (spinner box) | 'done' (letter
      //        results) | 'error' (inline /analyze failure, T8)
      // result: the AnalysisResult-shaped object driving the letter+clipboard
      //         (null until the first analysis completes)
      // copied: "Copy these notes" feedback
      // signIdx: SIGNOFFS index; -1 = not analyzed yet -> per-load random _sign0 is used
      // vibe: results tab key
      // openMenu: which home dropdown is open (null | 'type' | 'focal' | 'light')
      // photoType: the pre-upload genre hint pick (feature-3, T2 — the
      //            `[Type ▾]` pill; 'auto' = no hint, sent as-is to the
      //            backend, which resolves 'auto' server-side)
      // focalKey/lightKey: shot-detail picks ('auto' = no hint — the "Try a
      //            sample photo" capability this used to inherit from was
      //            removed entirely in feature-3 T2, operator O1)
      // dragActive: dragover/dragenter tint on the drop box (T8 §1)
      // errorMessage: the backend's safe error.message for the 'error' stage (T8 §4)
      // pendingFileName: the upload's filename, shown as its own line on the
      //                  analyzing panel (T8 — replaces the mock's
      //                  SAMPLES-derived file name)
      // reducedMotion: the live prefers-reduced-motion preference (T8 §7)
      // view: the new top-level screen machine (T10), separate from `stage`
      //       (plan.md "Architecture decision — one new top-level view, not
      //       a router"): 'loading' (auth state not yet resolved) | 'signin'
      //       (SCREEN-A) | 'home' (the idle/analyzing/done analyze flow
      //       above) | 'history' (SCREEN-B) | 'detail' (SCREEN-C) |
      //       'account' (SCREEN-D, all T11).
      // user: the signed-in firebase.User, or null · authBusy/authError:
      //       SCREEN-A's sign-in-in-flight / sign-in-failure state (T10)
      //
      // T11 — SCREEN-B (history): photosList/photosNextCursor/photosLoading/
      //       photosLoaded/photosError. SCREEN-C (detail): detailPhotoId/
      //       detailPhoto (the fetched PhotoDetail) / detailLoading/
      //       detailError, detailVersionIndex (0 latest, 1 prior) /
      //       detailVibe (this DETAIL screen's own vibe-tab pick, separate
      //       from the analyze flow's `vibe` above), detailRerunBusy/
      //       detailRerunError (AC19's preserve-on-failure — the prior
      //       letter stays mounted; only this error line changes),
      //       detailDeleteBusy/detailDeleteError (delete-photo, which
      //       plan.md's Frontend section places on SCREEN-C). SCREEN-D
      //       (account): accountConfirmText/accountDeleteBusy/
      //       accountDeleteError.
      this.state = Object.assign(initialSessionState(), {
        reducedMotion: readReducedMotionQuery().matches,
        view: 'loading', user: null, authBusy: false, authError: null
      });

      this.layers = [];   // parallax registry [{rate, el}] — rebuilt each render, moved on scroll
      this.offset = 0;    // last scrollTop, so re-renders reproduce the current parallax offset
      this.irisReg = {};  // per-lens blade registry: key -> { s: diameter, els: [6 blade divs] }
      this.irisDF = {};   // per-lens current aperture fraction (survives re-renders)
      this._timers = [];  // every setTimeout id from schedule(), cleared on unmount
      this.fileInputRef = React.createRef(); // the hidden <input type=file> (T8 §1)

      this.toggleMenu = this.toggleMenu.bind(this);
    }

    /** Self-rescheduling random timer: fires fn after `initial` ms, then every 11-19 s. */
    schedule(fn, initial) {
      var self = this;
      var loop = function (delay) {
        self._timers.push(setTimeout(function () { fn(); loop(11000 + Math.random() * 8000); }, delay));
      };
      loop(initial);
    }

    /** Re-aperture one lens to a random f-stop; blades ease over 1.1 s (CSS
        transition). Called by each lens's ~11-19 s scheduler. dF persists in
        irisDF so a React re-render can't snap blades back to the rest aperture. */
    fireIris(key) {
      var rec = this.irisReg[key];
      if (!rec) return;
      var dF = 0.12 + Math.random() * 0.14;
      this.irisDF[key] = dF;
      rec.els.forEach(function (el, i) { if (el) el.style.transform = bladeT(i * 60, rec.s, dF); });
    }

    /**
     * Generative background layout — computed ONCE per page load (memoized in _cfg).
     *
     * CONTRACT (user requirements — preserve when extending):
     *   • 3-5 aperture lenses, always >=1 from each size bucket:
     *     S [100-180] · M [220-340] · L [400-560, capped at 42% of viewport width]
     *   • every lens >=60% visible in the initial viewport
     *     (center clamped to [0.2r, W-0.2r] x [70, H-60])
     *   • lenses never overlap - at ANY scroll position and ANY drift phase:
     *     required static gap = r1 + r2 + gapFloor(80-90 px, > worst relative drift ~71 px)
     *                           + |rateA - rateB| x expected max scroll (parallax budget)
     *   • lens centers keep out of the central content column (+-mx around W/2, y 40-720)
     *
     * Placement strategy, tried in order:
     *   1. rejection sampling through three relaxation tiers (see `tiers`)
     *   2. shrink the lens within its size bucket (x0.85 steps, never below bucket min)
     *   3. exhaustive 21x17 grid search maximizing the worst pairwise gap (never blind)
     *   4. drift-sync post-pass: any pair left with <85 px slack gets IDENTICAL drift
     *      keyframe/duration/delay and parallax rate -> zero relative motion forever
     */
    bgCfg() {
      if (this._cfg) return this._cfg;
      var R = Math.random;
      var doc = document.documentElement;
      var W = Math.max(900, (doc && doc.clientWidth) || window.innerWidth || 1400);
      var H = Math.max(560, Math.min(1100, (doc && doc.clientHeight) || window.innerHeight || 850));
      var count = 3 + Math.floor(R() * 3); // 3..5 lenses per load
      var Lmax = Math.min(560, W * 0.42);
      var Lmin = Math.min(400, Lmax - 40);
      var buckets = [[100, 180], [220, 340], [Lmin, Lmax]];
      var order = buckets.slice().sort(function () { return R() - 0.5; });
      var picks = [];
      for (var pickIndex = 0; pickIndex < count; pickIndex++) {
        picks.push(pickIndex < 3 ? order[pickIndex] : buckets[Math.floor(R() * 3)]);
      }
      picks.sort(function (a, b) { return b[0] - a[0]; }); // place largest first — better packing odds
      var placed = [];
      // true if a lens CENTER falls inside the protected content column
      var inContent = function (x, y, mx) { return x > W / 2 - mx && x < W / 2 + mx && y > 40 && y < 720; };
      // pairwise separation test; `allow` budgets parallax differential over expected scroll
      var clear = function (x, y, r, rate, gap, allow) {
        return placed.every(function (p) {
          return Math.hypot(p.x - x, p.y - y) > p.r + r + gap + Math.abs(p.rate - rate) * allow;
        });
      };
      // relaxation tiers — gap floors (90/85/80) all exceed worst-case relative drift (~71 px)
      var tiers = [
        { mx: 360, gap: 90, allow: 700, yx: 0 },
        { mx: 300, gap: 85, allow: 350, yx: 0 },
        { mx: 260, gap: 80, allow: 0, yx: 250 }
      ];
      var tryPlace = function (r, rate) {
        for (var ti = 0; ti < tiers.length; ti++) {
          var T = tiers[ti];
          for (var t = 0; t < 200; t++) {
            var x = 0.2 * r + R() * (W - 0.4 * r);
            var y = 70 + R() * (H - 130 + T.yx);
            if (inContent(x, y, T.mx)) continue;
            if (clear(x, y, r, rate, T.gap, T.allow)) return { x: x, y: y };
          }
        }
        return null;
      };
      var lenses = picks.map(function (b, i) {
        var s = b[0] + R() * Math.max(0, b[1] - b[0]);
        var rate = 0.06 + R() * 0.16;
        var pos = tryPlace(s / 2, rate);
        var guard = 0;
        while (!pos && guard++ < 5) {
          var shrunk = Math.max(b[0], s * 0.85);
          if (shrunk >= s - 0.5) break;
          s = shrunk;
          pos = tryPlace(s / 2, rate);
        }
        if (!pos) {
          var r0 = s / 2;
          var bx = W * 0.5, by = H + 220, bScore = -1e9;
          for (var gx = 0; gx <= 20; gx++) {
            for (var gy = 0; gy <= 16; gy++) {
              var x = 0.2 * r0 + (gx / 20) * (W - 0.4 * r0);
              var y = 70 + (gy / 16) * (H + 180);
              var gap = 1e9;
              placed.forEach(function (p) { gap = Math.min(gap, Math.hypot(p.x - x, p.y - y) - p.r - r0); });
              var score = gap - (inContent(x, y, 300) ? 300 : 0) - (y > H ? 120 : 0);
              if (score > bScore) { bScore = score; bx = x; by = y; }
            }
          }
          pos = { x: bx, y: by };
        }
        var r = s / 2;
        placed.push({ x: pos.x, y: pos.y, r: r, rate: rate });
        return {
          key: 'g' + i,
          s: s,
          left: Math.round(pos.x - r),
          top: Math.round(pos.y - r),
          rate: rate,
          dur: 18 + R() * 12,
          delay: R() * 3,
          kf: R() < 0.5 ? 'kfDrift' : 'kfDrift2',
          op: s > 380 ? 0.06 + R() * 0.015 : s > 200 ? 0.085 + R() * 0.025 : 0.11 + R() * 0.04
        };
      });
      // drift-sync post-pass (contract #4): tight pairs move in lockstep so gaps never close
      for (var i = 0; i < placed.length; i++) {
        for (var j = i + 1; j < placed.length; j++) {
          var a = placed[i], c = placed[j];
          var slack = Math.hypot(a.x - c.x, a.y - c.y) - a.r - c.r;
          if (slack < 85) {
            lenses[j].kf = lenses[i].kf;
            lenses[j].dur = lenses[i].dur;
            lenses[j].delay = lenses[i].delay;
            lenses[j].rate = lenses[i].rate;
            c.rate = a.rate;
          }
        }
      }
      // optional soft bokeh dot in the lower half — skipped when no clear spot exists
      var dx = 0, dy = 0, dok = false;
      for (var t2 = 0; t2 < 80 && !dok; t2++) {
        dx = 60 + R() * (W - 120); dy = H * 0.5 + R() * (H * 0.45);
        dok = !inContent(dx, dy, 330) && clear(dx, dy, 150, 0.2, 85, 350);
      }
      this._cfg = { lenses: lenses, dot: dok ? { left: Math.round(dx - 150), top: Math.round(dy - 150) } : null };
      return this._cfg;
    }

    /** Assembles the fixed background layer: soft top wash -> generative
        lenses -> optional bokeh dot -> film grain. Rebuilds the parallax
        `layers` and `irisReg` registries every render (React re-renders are
        cheap here; the animation STATE itself — offset/irisDF — survives via
        the instance fields above, not via React state). */
    buildBackground() {
      var self = this;
      var reduced = this.state.reducedMotion;
      this.layers = [];
      this.irisReg = {};

      var layerEl = function (rate, pos, child) {
        var rec = { rate: rate, el: null };
        self.layers.push(rec);
        var style = Object.assign(
          { position: 'absolute', transform: 'translate3d(0,' + (-self.offset * rate).toFixed(1) + 'px,0)', willChange: 'transform' },
          pos
        );
        return h('div', { key: 'L' + self.layers.length, ref: function (el) { if (el) rec.el = el; }, style: style }, child);
      };
      var driftEl = function (child, dur, delay, name) {
        return h('div', { style: { animation: anim(name || 'kfDrift', dur, delay, undefined, reduced) } }, child);
      };
      var dotEl = function (size, blur, color) {
        return h('div', { style: { width: size, height: size, borderRadius: '50%', background: color, filter: 'blur(' + blur + 'px)' } });
      };
      var washEl = function (size, color) {
        return h('div', { style: { width: size, height: size, borderRadius: '50%', background: 'radial-gradient(circle, ' + color + ' 0%, rgba(255,255,255,0) 65%)' } });
      };
      // aperture lens: 1.5px ring + six pinwheel blades (see bladeT). Blades carry
      // refs so fireIris can animate them directly, without triggering a React re-render.
      var irisEl = function (key, size, opacity) {
        var rec = { s: size, els: [] };
        self.irisReg[key] = rec;
        var bladeWidth = Math.max(1.5, size * 0.004);
        var blades = [];
        var _loop = function (i) {
          blades.push(h('div', {
            key: i,
            ref: function (el) { if (el) rec.els[i] = el; },
            style: {
              position: 'absolute', left: '50%', top: '50%', width: size * 0.36, height: bladeWidth,
              marginLeft: -size * 0.18, background: 'rgba(31,30,28,' + opacity + ')',
              transform: bladeT(i * 60, size, self.irisDF[key] || 0.21),
              transition: 'transform 1.1s cubic-bezier(.55,.05,.25,1)'
            }
          }));
        };
        for (var i = 0; i < 6; i++) _loop(i);
        return h('div', { style: { position: 'relative', width: size, height: size, borderRadius: '50%', border: '1.5px solid rgba(31,30,28,' + opacity + ')' } }, blades);
      };
      // T8 §7: the grain layer is a MOTION effect (a jittering shimmer), so
      // prefers-reduced-motion hides it entirely rather than just stopping
      // its animation — matches plan.md's "disable... film grain" wording.
      var grainEl = function (opacity) {
        return (GRAIN_ENABLED && !reduced) ? h('div', {
          key: 'grain',
          style: { position: 'absolute', inset: '-12%', backgroundImage: GRAIN, backgroundSize: '180px 180px', opacity: opacity, filter: 'grayscale(1)', mixBlendMode: 'multiply', animation: anim('kfGrain', 0.8, 0, 'steps(2)', reduced) }
        }) : null;
      };

      var cfg = this.bgCfg();
      var kids = [layerEl(0.04, { left: '50%', top: -360, marginLeft: -480 }, washEl(960, 'rgba(255,255,255,.85)'))];
      cfg.lenses.forEach(function (lens) {
        kids.push(layerEl(lens.rate, { left: lens.left, top: lens.top }, driftEl(irisEl(lens.key, lens.s, lens.op), lens.dur, lens.delay, lens.kf)));
      });
      if (cfg.dot) kids.push(layerEl(0.2, { left: cfg.dot.left, top: cfg.dot.top }, driftEl(dotEl(300, 70, 'rgba(255,255,255,.8)'), 26)));
      kids.push(grainEl(0.045));
      return h('div', { style: { position: 'absolute', inset: 0 } }, kids);
    }

    componentDidMount() {
      var self = this;
      // PARALLAX: on window scroll, translate every background layer by −scrollTop × rate.
      // DOM is mutated directly (no re-render); `offset` is stashed so any real re-render
      // rebuilds the layers at the same displacement. Disabled entirely under
      // prefers-reduced-motion (T8 §7) — never attached in that case.
      this._onScroll = function () {
        var scrollingElement = document.scrollingElement || document.documentElement;
        var scrollTop = scrollingElement.scrollTop;
        self.offset = scrollTop;
        self.layers.forEach(function (layerRecord) {
          if (layerRecord.el) layerRecord.el.style.transform = 'translate3d(0,' + (-scrollTop * layerRecord.rate).toFixed(1) + 'px,0)';
        });
      };
      if (!this.state.reducedMotion) {
        window.addEventListener('scroll', this._onScroll, { passive: true });
      }

      // click-away closes the open dropdown (the toggle button stops propagation)
      this._onDocClick = function () { if (self.state.openMenu) self.setState({ openMenu: null }); };
      document.addEventListener('click', this._onDocClick);

      // Escape also closes an open dropdown (T8 §6 — the design only had
      // click-away; this is the accessibility addition plan.md calls for).
      this._onDocKeyDown = function (event) {
        if (event.key === 'Escape' && self.state.openMenu) self.setState({ openMenu: null });
      };
      document.addEventListener('keydown', this._onDocKeyDown);

      // each lens re-apertures on its own random ~11-19 s cycle (first fire
      // 3-15 s in) — never scheduled under prefers-reduced-motion, so every
      // lens simply stays at its rest aperture (dF defaults to 0.21 when
      // irisDF has no entry) for the life of the page (T8 §7).
      if (!this.state.reducedMotion) {
        this.bgCfg().lenses.forEach(function (lens) {
          self.schedule(function () { self.fireIris(lens.key); }, 3000 + Math.random() * 12000);
        });
      }

      // Analyze completion BACKSTOP (T8 renamed from `_statusTicker`: it no
      // longer advances any text — that whole cycling feed is gone — but the
      // 750 ms interval itself must survive). feature-3, T4: this is a
      // bounded self-heal — it re-checks the completion gate on this
      // existing low-frequency cadence (plan.md Frontend §4), so a
      // complete-but-not-yet-committed result can never be permanently
      // stranded on the spinner. This is deliberately NOT the primary
      // trigger — that stays the macrotask timer / fetch continuation in
      // `_beginAnalyzePending`/`runAnalysis` below, preserving finding #3's
      // "never depend on the ticker" invariant (`_tryFinalizeAnalysis` is a
      // no-op here in the overwhelmingly common case where nothing upstream
      // has gone wrong — it only ever does anything if the primary triggers
      // somehow failed to).
      this._analyzeBackstopTicker = setInterval(function () {
        if (self.state.stage !== 'analyzing') return;
        self._tryFinalizeAnalysis();
      }, 750);

      // Live prefers-reduced-motion changes (T8 §7) — keeps every render's
      // anim()/withMotion()/buildSpinner() calls honoring the CURRENT OS
      // preference, not just its value at first mount.
      this._reducedMotionQuery = readReducedMotionQuery();
      this._onReducedMotionChange = function (event) { self.setState({ reducedMotion: event.matches }); };
      if (this._reducedMotionQuery.addEventListener) {
        this._reducedMotionQuery.addEventListener('change', this._onReducedMotionChange);
      } else if (this._reducedMotionQuery.addListener) {
        this._reducedMotionQuery.addListener(this._onReducedMotionChange); // older Safari
      }

      // T10 — the view machine is driven entirely by Firebase's own auth
      // state (local persistence resolves without a network call, so this
      // fires promptly even with the emulator down): signed in -> 'home',
      // signed out -> 'signin'. Signing out also resets the analyze flow so
      // a later sign-in (possibly a different account) never shows a stale
      // result from the previous session — accounts make that a real
      // privacy boundary, not just a UX nicety.
      this._unsubscribeAuth = auth.onAuthStateChanged(function (user) {
        if (user) {
          self.setState({ user: user, view: 'home', authBusy: false, authError: null });
        } else {
          // finding-ledger row 25 — the ENTIRE session-scoped reset is one
          // shared factory (initialSessionState(), defined above the App
          // class), spread here with ONLY `user`/`view` added on top. This
          // is what makes `pendingFileName`/`vibe`/`signIdx` reset on
          // sign-out too: a signed-out session must never leak into a later
          // sign-in (possibly a different account, on a shared machine).
          self.setState(Object.assign(initialSessionState(), { user: null, view: 'signin' }));
        }
      });
    }

    /** Keeps the scroll-parallax listener in sync with a LIVE
        prefers-reduced-motion change (T8 §7 — see this file's header
        docstring for the disclosed scope boundary: already-scheduled iris
        re-aperture timers are not retroactively cancelled). */
    componentDidUpdate(prevProps, prevState) {
      if (prevState.reducedMotion === this.state.reducedMotion) return;
      if (this.state.reducedMotion) {
        window.removeEventListener('scroll', this._onScroll);
      } else {
        window.addEventListener('scroll', this._onScroll, { passive: true });
      }
    }

    componentWillUnmount() {
      window.removeEventListener('scroll', this._onScroll);
      document.removeEventListener('click', this._onDocClick);
      document.removeEventListener('keydown', this._onDocKeyDown);
      if (this._reducedMotionQuery) {
        if (this._reducedMotionQuery.removeEventListener) {
          this._reducedMotionQuery.removeEventListener('change', this._onReducedMotionChange);
        } else if (this._reducedMotionQuery.removeListener) {
          this._reducedMotionQuery.removeListener(this._onReducedMotionChange);
        }
      }
      if (this._unsubscribeAuth) this._unsubscribeAuth();
      this._timers.forEach(clearTimeout);
      clearTimeout(this._copyTimer);
      clearInterval(this._analyzeBackstopTicker);
      this._clearAnalyzePending(); // finding #3 — drop the completion-gate timer
      clearTimeout(this._finalizeCommitTimer); // feature-3 T4 — drop the deferred finalize commit, if scheduled
    }

    /** Current vibe tab key, guarded against data mismatches (falls back to
        'natural' — README "Extension recipes": "Missing keys fall back to
        natural, so a partial rollout won't crash"). */
    curVibeKey() {
      if (!this.state.result) return this.state.vibe;
      return this.state.result.vibes[this.state.vibe] ? this.state.vibe : 'natural';
    }

    /** Resolved shot-context records for the results letter's header chip +
        shot-notes line (DISPLAY only — the OUTGOING /analyze request always
        sends state.focalKey/lightKey as-is, 'auto' included; the backend's
        AnalyzeForm resolves 'auto' server-side). An explicit dropdown pick
        wins; 'auto' resolves to null so the letter can honestly omit what
        it doesn't know (T8 — renderLetter skips an empty shot-note).
        feature-3, T2: no longer inherits from a picked sample — the "Try a
        sample photo" capability is gone (operator O1), and a real upload
        never had a sample to inherit from either, so this is a
        simplification with no behavior change for a real upload. */
    resolvedFocalRecord() {
      var key = this.state.focalKey !== 'auto' ? this.state.focalKey : null;
      return key ? (FOCALS.filter(function (f) { return f.k === key; })[0] || null) : null;
    }
    resolvedLightRecord() {
      var key = this.state.lightKey !== 'auto' ? this.state.lightKey : null;
      return key ? (LIGHTS.filter(function (l) { return l.k === key; })[0] || null) : null;
    }

    /** The sign-off shown in the results letter: the analysis-time pick
        (signIdx), else a per-load random pick lazily memoized in _sign0 (see
        design source's identical lazy-init pattern). */
    currentSignOff() {
      if (this.state.signIdx >= 0) return SIGNOFFS[this.state.signIdx % SIGNOFFS.length];
      if (this._sign0 === undefined) this._sign0 = Math.floor(Math.random() * SIGNOFFS.length);
      return SIGNOFFS[this._sign0 % SIGNOFFS.length];
    }

    /** Toggle one home dropdown ('type' | 'focal' | 'light'); opening one closes the
        others. stopPropagation keeps the document-level click-away listener from
        immediately re-closing it. */
    toggleMenu(key, event) {
      if (event && event.stopPropagation) event.stopPropagation();
      this.setState(function (s) { return { openMenu: s.openMenu === key ? null : key }; });
    }

    /** Rolls the sign-off to the analysis-completion pick and smooth-scrolls
        to the top — the shared "an analysis just finished" tail shared by
        every runAnalysis() success (design source: analyze()'s completion
        behavior, ported unchanged). */
    _advanceToResults(analysisResult) {
      var previousIndex = this.state.signIdx < 0 ? (this._sign0 || 0) : this.state.signIdx;
      var nextIndex = (previousIndex + 1 + Math.floor(Math.random() * (SIGNOFFS.length - 1))) % SIGNOFFS.length;
      // photosLoaded:false invalidates the cached history list so the next
      // History open refetches: this just-analyzed photo was persisted server-
      // side, but the client's cached list (only otherwise reset on sign-out)
      // would never show it. openHistory() refetches from scratch when
      // !photosLoaded, replacing photosList, so this one flag is the whole
      // (minimal) invalidation — no need to also clear photosList/cursor here.
      this.setState({ stage: 'done', signIdx: nextIndex, result: analysisResult, photosLoaded: false });
      try { window.scrollTo({ top: 0, behavior: 'smooth' }); } catch (error) { window.scrollTo(0, 0); }
    }

    /**
     * T8 — the real analysis pipeline: POST `file` to `/analyze` and drive
     * the idle -> analyzing -> done/error state machine, now genuinely
     * driven by the request's promise (plan.md open item #2) rather than a
     * fixed timer. `shotContext.focal`/`.light`/`.photoType` are sent
     * exactly as given ('auto' included) — the backend resolves 'auto'
     * itself. Every failure mode (4xx validation, 503 missing-key, 429
     * rate-limit, or a network failure) lands in the inline 'error' stage
     * with the backend's own safe `error.message` (plan.md open item #3,
     * AC5/AC6's envelope — never a raw exception or internal detail).
     *
     * feature-3, T2: `shotContext.photoType` (the new `[Type ▾]` pill's
     * pick) is appended to the request as `photo_type` (AC5) — the SAME two
     * real-upload call sites as `focal`/`light` (`handleDrop`/
     * `handleFileInputChange`; the old sample-run call site is gone,
     * operator O1).
     */
    runAnalysis = (file, shotContext) => {
      if (this.state.stage === 'analyzing') return; // one in-flight request at a time
      var extension = extensionOf(file.name);
      if (ACCEPTED_UPLOAD_EXTENSIONS.indexOf(extension) === -1) {
        this.setState({ stage: 'error', errorMessage: 'That file type isn’t supported. Try a NEF, CR3, ARW, DNG, JPG or PNG.' });
        return;
      }
      this.setState({
        stage: 'analyzing', vibe: 'natural', openMenu: null,
        errorMessage: null, pendingFileName: file.name || 'your photo'
      });
      // Finding #3 — arm the two-condition completion gate (response arrived
      // AND minimum animation elapsed), resolved event-driven from either the
      // fetch settling or a one-shot timer, never from the status ticker.
      this._beginAnalyzePending();
      var formData = new FormData();
      formData.append('file', file, file.name || 'upload');
      formData.append('focal', shotContext.focal);
      formData.append('light', shotContext.light);
      formData.append('photo_type', shotContext.photoType);
      // T10 (AC36): every call to this app's own backend attaches
      // `Authorization: Bearer` through the one authorizedFetch() facade.
      // Finding #4: the analyze call carries the generous 120s deadline.
      authorizedFetch('/analyze', { method: 'POST', body: formData }, ANALYZE_FETCH_TIMEOUT_MS)
        .then((response) => response.json().catch(function () { return {}; }).then((body) => {
          if (!response.ok) {
            var backendError = new Error((body && body.error && body.error.message) || 'Something went wrong. Please try again.');
            backendError.isAnalysisError = true;
            throw backendError;
          }
          return body;
        }))
        .then((analysisResult) => {
          // Store the arrived result and try to finalize; the gate holds it
          // until the minimum animation has elapsed too (finding #3). Never
          // calls _advanceToResults directly — the gate owns the handoff.
          if (this._analyzePending) {
            this._analyzePending.result = analysisResult;
            this._tryFinalizeAnalysis();
          }
        })
        .catch((error) => {
          this._clearAnalyzePending();
          var message;
          if (error && error.isAnalysisError) {
            message = error.message;             // the backend's own safe envelope text
          } else if (error && error.isTimeout) {
            message = error.message;             // finding #4 — "server isn’t responding"
          } else {
            message = 'Couldn’t reach the analyzer. Check your connection and try again.';
          }
          this.setState({ stage: 'error', errorMessage: message });
        });
    };

    /** Finding #3 — start the completion gate for one analyze run: clear any
        prior pending state and arm the minimum-animation timer. */
    _beginAnalyzePending() {
      this._clearAnalyzePending();
      var pending = { result: null, minReached: false };
      this._analyzePending = pending;
      // A one-shot MACROTASK timer (NOT the status-ticker setState) marks the
      // minimum-animation condition and re-checks the gate — so completion can
      // never be stranded by a throttled/stopped ticker, and results still
      // don't flash past a fast response.
      this._minAnimationTimer = setTimeout(() => {
        if (this._analyzePending === pending) {
          pending.minReached = true;
          this._tryFinalizeAnalysis();
        }
      }, MIN_ANALYZE_ANIMATION_MS);
    }

    /** Finding #3 — advance to results only once BOTH conditions hold: the
        response has arrived AND the minimum animation has elapsed. Idempotent;
        safe to call from either trigger (the macrotask timer, the fetch
        continuation, or the ticker backstop below); a no-op if the run was
        already finalized/cleared or is no longer 'analyzing' (e.g. an
        error). No dependence on any visibility/focus event.
        feature-3, T4 — defense-in-depth (UNCONFIRMED mechanism; see
        `.pipeline/debug-notes.md`'s 2026-07-22 entry: three tested repro
        conditions — a plain slow response, a genuinely backgrounded tab, an
        8x CPU throttle — found no evidence this commit is EVER actually
        deferred under Playwright/Chromium; this is applied anyway per
        plan.md Frontend §4 because it costs nothing and directly targets
        the theorized "React scheduler defers a promise-continuation
        setState under animation load" mechanism, not because a harness
        reproduced the bug it targets): the finalizing commit is delivered
        on its OWN macrotask — never synchronously inside whichever
        continuation (fetch `.then`, timer, or ticker) called this function
        — and forced through immediately via `ReactDOM.flushSync`, so it
        never depends on scheduler goodwill under load. */
    _tryFinalizeAnalysis() {
      var pending = this._analyzePending;
      if (!pending || pending.result === null || !pending.minReached) return;
      if (this.state.stage !== 'analyzing') return;
      var result = pending.result;
      this._clearAnalyzePending();
      var self = this;
      this._finalizeCommitTimer = setTimeout(function () {
        // Re-check stage at execution time, not just at schedule time — the
        // component could theoretically have been reset/unmounted in the
        // near-zero gap before this macrotask runs (componentWillUnmount
        // also clears this timer directly, belt-and-suspenders).
        if (self.state.stage !== 'analyzing') return;
        ReactDOM.flushSync(function () { self._advanceToResults(result); });
      }, 0);
    }

    /** Finding #3 — tear down the completion gate (pending result + the
        minimum-animation timer). Called on finalize, error, reset, and unmount
        so no stale timer fires into an unmounted or reset component. */
    _clearAnalyzePending() {
      this._analyzePending = null;
      clearTimeout(this._minAnimationTimer);
    }

    /** Opens the hidden file picker (T8 §1) — only reachable from idle;
        clicking the record-mark/drag-text area triggers this. */
    openFilePicker = () => {
      if (this.state.stage !== 'idle') return;
      if (this.fileInputRef.current) this.fileInputRef.current.click();
    };

    /** The hidden <input type=file>'s onChange — routes the picked file
        through the same runAnalysis() path as drag/drop. */
    handleFileInputChange = (event) => {
      var file = event.target.files && event.target.files[0];
      event.target.value = ''; // allow re-selecting the same file later
      // focalKey/lightKey/photoType are left as-is here — they carry the
      // user's own explicit dropdown picks for THIS upload; reset() is what
      // returns them to 'auto' for a fresh start.
      if (file) {
        this.runAnalysis(file, { focal: this.state.focalKey, light: this.state.lightKey, photoType: this.state.photoType });
      }
    };

    /** dragover/dragenter tint the drop box (T8 §1: border -> ink,
        background -> a brighter translucent white). */
    handleDragOver = (event) => {
      event.preventDefault();
      if (this.state.stage !== 'idle') return;
      if (!this.state.dragActive) this.setState({ dragActive: true });
    };

    /** dragleave clears the tint. */
    handleDragLeave = (event) => {
      event.preventDefault();
      if (this.state.dragActive) this.setState({ dragActive: false });
    };

    /** drop clears the tint and, from idle, routes the dropped file through
        runAnalysis() — the same path a picked file takes. */
    handleDrop = (event) => {
      event.preventDefault();
      this.setState({ dragActive: false });
      if (this.state.stage !== 'idle') return;
      var file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
      if (file) {
        this.runAnalysis(file, { focal: this.state.focalKey, light: this.state.lightKey, photoType: this.state.photoType });
      }
    };

    /** "Analyze another RAW" / "Try another photo" — back to the idle home
        screen from either 'done' or the T8 'error' stage. */
    reset = () => {
      // Finding #4 — returning to idle is a clean slate: return every
      // shot-detail dropdown (type/focal/light) to its 'auto' default so a
      // just-analyzed pick can't leak into the next real upload.
      this._clearAnalyzePending(); // finding #3 — no stale completion-gate timer survives a reset
      this.setState({
        stage: 'idle', copied: false, openMenu: null, errorMessage: null,
        dragActive: false, photoType: 'auto', focalKey: 'auto', lightKey: 'auto'
      });
      try { window.scrollTo({ top: 0, behavior: 'smooth' }); } catch (error) { window.scrollTo(0, 0); }
    };

    /** Clipboard write (recipeText, the same data the letter renders) + 1.8 s
        "Copied ✓" button feedback. Graceful no-crash if the Clipboard API is
        unavailable (plan.md "Web idioms preserved 1:1"). */
    copy = () => {
      var vibeKey = this.curVibeKey();
      try {
        if (navigator.clipboard && this.state.result) navigator.clipboard.writeText(recipeText(this.state.result, vibeKey));
      } catch (error) { /* no clipboard access — fall through, still show feedback */ }
      this.setState({ copied: true });
      clearTimeout(this._copyTimer);
      this._copyTimer = setTimeout(() => this.setState({ copied: false }), 1800);
    };

    /** SCREEN-A's "Continue with Google" action (T10) — the ONLY sign-in
        provider (design-spec.md's Sign-in-provider note: against the
        emulator every provider renders an identical fake chooser, so a
        second button would be pure decoration). Success is handled entirely
        by the onAuthStateChanged listener above (it flips `view` to
        'home'); this only owns the busy/error UI around the popup call. */
    signIn = () => {
      this.setState({ authBusy: true, authError: null });
      var provider = new firebase.auth.GoogleAuthProvider();
      auth.signInWithPopup(provider).then(
        () => { this.setState({ authBusy: false }); },
        (error) => { this.setState({ authBusy: false, authError: describeAuthError(error) }); }
      );
    };

    /** Nav "Sign out" action — the onAuthStateChanged listener does the
        actual state reset (view -> 'signin', analyze flow cleared); this
        just tells Firebase the session is over. */
    signOut = () => {
      auth.signOut();
    };

    /** Wordmark click (T11) — returns to the analyze flow (`view: 'home'`)
        from any authenticated screen; the design gives no other way back
        from history/detail/account, so this is the freely-designed
        resolution (logo-returns-home is a standard enough web idiom that
        it needs no further explanation on the sign-in-less screens). */
    goHome = () => {
      if (this.state.user) this.setState({ view: 'home' });
    };

    /** SCREEN-B — fetches ONE page of the caller's photo history through
        `GET /api/photos` (AC17's keyset cursor). `cursor` is `null` for the
        first page; passing the previous page's `next_cursor` appends
        (T11's "Load more"). Owner-scoping happens entirely server-side
        (the route reads `claims.uid`, T5) — nothing photo-specific is sent
        beyond the cursor itself. */
    loadPhotos = (cursor) => {
      if (this.state.photosLoading) return;
      this.setState({ photosLoading: true, photosError: null });
      var url = '/api/photos' + (cursor ? ('?cursor=' + encodeURIComponent(cursor)) : '');
      authorizedFetch(url)
        .then((response) => response.json().catch(() => ({})).then((body) => {
          var errorMessage = readErrorEnvelope(response, body, 'Could not load your photo history.');
          if (errorMessage) throw new Error(errorMessage);
          return body;
        }))
        .then((body) => {
          this.setState(function (state) {
            return {
              photosLoading: false,
              photosLoaded: true,
              photosList: cursor ? state.photosList.concat(body.photos) : body.photos,
              photosNextCursor: body.next_cursor
            };
          });
        })
        .catch((error) => {
          this.setState({ photosLoading: false, photosLoaded: true, photosError: error.message });
        });
    };

    /** "Load more" — the next page keyed off the last-seen `next_cursor`. */
    loadMorePhotos = () => {
      if (this.state.photosNextCursor) this.loadPhotos(this.state.photosNextCursor);
    };

    /** Nav "History" action — switches to SCREEN-B and fetches the first
        page when the cached list is stale (`!photosLoaded`). The cache is
        invalidated on sign-out (a fresh session) and on a successful
        analyze (`_advanceToResults` sets `photosLoaded:false`, since that
        new photo isn't in the cached list); delete keeps `photosList` in
        sync in place, and a re-run doesn't change which photos exist. So a
        return visit re-uses the cache unless one of those invalidations
        fired. */
    openHistory = () => {
      this.setState({ view: 'history' });
      if (!this.state.photosLoaded && !this.state.photosLoading) this.loadPhotos(null);
    };

    /** SCREEN-B row click / re-entry point for SCREEN-C — fetches one
        photo's full detail (`GET /api/photos/{id}`, its ≤2 result
        versions) and resets the per-visit detail state (version/vibe pick,
        any earlier re-run/delete error) so re-opening a different photo
        never shows a stale error banner from the last one. */
    openPhoto = (photoId) => {
      this._detailSignOff = SIGNOFFS[Math.floor(Math.random() * SIGNOFFS.length)];
      this.setState({
        view: 'detail', detailPhotoId: photoId, detailPhoto: null,
        detailLoading: true, detailError: null, detailVersionIndex: 0, detailVibe: 'natural',
        detailRerunBusy: false, detailRerunError: null, detailDeleteBusy: false, detailDeleteError: null
      });
      authorizedFetch('/api/photos/' + photoId)
        .then((response) => response.json().catch(() => ({})).then((body) => {
          var errorMessage = readErrorEnvelope(response, body, 'Could not load this photo.');
          if (errorMessage) throw new Error(errorMessage);
          return body;
        }))
        .then((detail) => this.setState({ detailLoading: false, detailPhoto: detail }))
        .catch((error) => this.setState({ detailLoading: false, detailError: error.message }));
    };

    /** SCREEN-C "Re-run analysis" — re-analyzes the CURRENT latest version's
        own focal/light (`POST /api/photos/{id}/rerun`, AC18-21). The prior
        letter/image are never removed from the screen while this runs or
        if it fails (AC19's preserve-on-failure MADE VISIBLE — only the
        status/error line changes); on success the whole detail is
        re-fetched rather than hand-assembling the new ResultVersion, since
        the backend alone owns its id/created_at and the 2-version
        eviction. */
    rerunPhoto = () => {
      var photo = this.state.detailPhoto;
      if (!photo || !photo.results.length || this.state.detailRerunBusy) return;
      var latestVersion = photo.results[0];
      this.setState({ detailRerunBusy: true, detailRerunError: null });
      authorizedFetch('/api/photos/' + photo.id + '/rerun', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ focal: latestVersion.focal, light: latestVersion.light })
      })
        .then((response) => response.json().catch(() => ({})).then((body) => {
          var errorMessage = readErrorEnvelope(response, body, 'Re-run failed. Please try again.');
          if (errorMessage) throw new Error(errorMessage);
          return body;
        }))
        .then(() => { this.setState({ detailRerunBusy: false }); this.openPhoto(photo.id); })
        .catch((error) => { this.setState({ detailRerunBusy: false, detailRerunError: error.message }); });
    };

    /** SCREEN-C "Delete this photo" (plan.md's Frontend section places
        delete-photo on SCREEN-C, not SCREEN-D). A native `window.confirm`
        is the whole confirmation step — deliberately lighter than delete-
        ACCOUNT's typed confirmation (plan.md: that one defends the
        realistic misclick risk on an irreversible, much heavier action;
        this is one photo, and "no new visual primitives" rules out
        building a bespoke modal for it). On success, drops the photo from
        the cached history list (if present) and returns to it. */
    deletePhoto = () => {
      var photo = this.state.detailPhoto;
      if (!photo || this.state.detailDeleteBusy) return;
      if (!window.confirm('Delete this photo and its analysis history? This can’t be undone.')) return;
      this.setState({ detailDeleteBusy: true, detailDeleteError: null });
      authorizedFetch('/api/photos/' + photo.id, { method: 'DELETE' })
        .then((response) => {
          if (response.ok || response.status === 204) return null;
          return response.json().catch(() => ({})).then((body) => {
            throw new Error(readErrorEnvelope(response, body, 'Could not delete this photo. Please try again.'));
          });
        })
        .then(() => {
          this.setState(function (state) {
            return { photosList: state.photosList.filter(function (row) { return row.id !== photo.id; }) };
          });
          this.openHistory();
        })
        .catch((error) => {
          this.setState({ detailDeleteBusy: false, detailDeleteError: error.message });
        });
    };

    /** Nav "Account" action — always starts SCREEN-D with a blank
        confirmation field and no stale error, whether this is the first
        visit or a return trip. */
    openAccount = () => {
      this.setState({ view: 'account', accountConfirmText: '', accountDeleteError: null });
    };

    /** SCREEN-D "Delete my account" — gated on the EXACT typed
        confirmation string matching the backend schema's literal
        (`DeleteConfirm.confirm`, T7/T8) client-side too, so the button is
        disabled rather than merely rejecting the request after a click.
        On success, signs out client-side as well — the account (and its
        Firebase user) is already gone server-side, so the SDK's local
        session must not keep pointing at a uid that no longer exists. */
    deleteAccount = () => {
      if (this.state.accountConfirmText !== 'DELETE MY ACCOUNT' || this.state.accountDeleteBusy) return;
      this.setState({ accountDeleteBusy: true, accountDeleteError: null });
      authorizedFetch('/api/account', {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm: this.state.accountConfirmText })
      })
        .then((response) => {
          if (response.ok || response.status === 204) return this.signOut();
          return response.json().catch(() => ({})).then((body) => {
            throw new Error(readErrorEnvelope(response, body, 'Could not delete your account. Please try again.'));
          });
        })
        .catch((error) => {
          this.setState({ accountDeleteBusy: false, accountDeleteError: error.message });
        });
    };

    /** One authenticated-nav text link (T11's History/Account) — a real
        `<button>` reset to look like the plain-text nav link style, so
        History/Account are keyboard-focusable/activatable exactly like the
        Sign in/out pill became in T10 (not the design's decorative plain
        `<span>` links, which stay `<span>`s below since they remain
        non-interactive on the pre-auth screens). */
    renderNavActionLink(key, label, onClick) {
      return h(Hoverable, { key: key, render: function (hovered, onEnter, onLeave) {
        return h('button', {
          type: 'button', onClick: onClick, onMouseEnter: onEnter, onMouseLeave: onLeave,
          style: Object.assign({}, NAV_LINK_BUTTON_RESET_STYLE, NAV_LINK_STYLE(hovered))
        }, label);
      } });
    }

    renderNav() {
      var signedIn = !!this.state.user;
      var pillLabel = signedIn ? 'Sign out' : 'Sign in';
      var pillAction = signedIn ? this.signOut : this.signIn;
      // T11 — once authenticated, the design's decorative "How it
      // works"/"Examples" marketing links no longer make sense inside the
      // app shell; they're replaced by the real History/Account
      // destinations plan.md's Frontend section calls for. Signed-out
      // visitors (SCREEN-A/loading) still see the original decorative pair.
      var navLinkElements = signedIn
        ? [this.renderNavActionLink('history', 'History', this.openHistory), this.renderNavActionLink('account', 'Account', this.openAccount)]
        : [
            h(Hoverable, { key: 'how', render: function (hovered, onEnter, onLeave) {
              return h('span', { style: NAV_LINK_STYLE(hovered), onMouseEnter: onEnter, onMouseLeave: onLeave }, 'How it works');
            } }),
            h(Hoverable, { key: 'examples', render: function (hovered, onEnter, onLeave) {
              return h('span', { style: NAV_LINK_STYLE(hovered), onMouseEnter: onEnter, onMouseLeave: onLeave }, 'Examples');
            } })
          ];
      return h('div', { style: NAV_BAR_STYLE },
        h('div', {
          key: 'wordmark', style: signedIn ? Object.assign({}, WORDMARK_WRAP_STYLE, { cursor: 'pointer' }) : WORDMARK_WRAP_STYLE,
          onClick: signedIn ? this.goHome : undefined
        },
          h('div', { style: WORDMARK_RING_STYLE }, h('div', { style: WORDMARK_DOT_STYLE })),
          h('span', { style: WORDMARK_TEXT_STYLE }, 'Lightnotes')
        ),
        h('div', { key: 'links', style: NAV_LINKS_WRAP_STYLE },
          navLinkElements,
          // T10 — the decorative pill becomes functional: toggles Sign in /
          // Sign out by auth state (AC36). A real <button> (not the design's
          // plain span) so it is natively keyboard-focusable/activatable,
          // matching every other real control in this file (Copy/Reset/
          // Try-another-photo) — the design never depicted focus states for
          // its decorative version (design-spec.md §2 open items).
          h(Hoverable, { key: 'signin', render: function (hovered, onEnter, onLeave) {
            return h('button', {
              type: 'button', onClick: pillAction, onMouseEnter: onEnter, onMouseLeave: onLeave,
              style: NAV_SIGNIN_STYLE(hovered)
            }, pillLabel);
          } })
        )
      );
    }

    /** One shot-detail dropdown row: selected rows are a static highlighted
        div, unselected rows are clickable with a hover tint — the design's
        canonical dropdown pattern (each state is a separate element, since
        the original template can't compute conditionals inline). T8 §6:
        unselected rows are keyboard-focusable (tabIndex + role=menuitem)
        and activate on Enter/Space, not just click — the design had hover
        only; `:focus-visible` styling itself lives in index.html's helmet
        `<style>` (inline styles can't express a pseudo-class). */
    renderShotDetailRow(option, selectedKey, onPick) {
      if (option.k === selectedKey) {
        return h('div', { key: option.k, style: MENU_ROW_SELECTED_STYLE }, option.label);
      }
      var activateOnKey = function (event) {
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onPick(); }
      };
      return h(Hoverable, { key: option.k, render: function (hovered, onEnter, onLeave) {
        return h('div', {
          onClick: onPick, onKeyDown: activateOnKey, onMouseEnter: onEnter, onMouseLeave: onLeave,
          tabIndex: 0, role: 'menuitem', style: MENU_ROW_UNSELECTED_STYLE(hovered)
        }, option.label);
      } });
    }

    /** feature-3, T2 — the new `[Type ▾]` pre-upload genre-hint pill,
        reusing the SAME CMP-7 pattern (`SHOT_DETAIL_BUTTON_STYLE`,
        `renderShotDetailRow`) `renderFocalDropdown`/`renderLightDropdown`
        already use — a third pill, not a new visual primitive (plan.md
        "Frontend §1", O1 resolved: separate controls). Picking a row ONLY
        sets `state.photoType` and closes the menu (AC1) — never
        `runAnalysis`/`fetch`. */
    renderTypeDropdown() {
      var open = this.state.openMenu === 'type';
      var self = this;
      var label = this.state.photoType === 'auto' ? 'Auto' : (PHOTO_TYPES.filter(function (o) { return o.k === self.state.photoType; })[0] || {}).label;
      return h('div', { style: DROPDOWN_WRAP_STYLE },
        h(Hoverable, { render: function (hovered, onEnter, onLeave) {
          return h('button', {
            type: 'button', onClick: function (e) { self.toggleMenu('type', e); },
            onMouseEnter: onEnter, onMouseLeave: onLeave, style: SHOT_DETAIL_BUTTON_STYLE(hovered)
          },
            h('span', { key: 'label', style: SHOT_DETAIL_LABEL_STYLE }, 'Photo type'),
            label,
            h('span', { key: 'caret', style: SHOT_DETAIL_CARET_STYLE }, '▾')
          );
        } }),
        open ? h('div', { style: withMotion(SHOT_MENU_STYLE, this.state.reducedMotion) },
          PHOTO_TYPES.map(function (option) {
            return self.renderShotDetailRow(option, self.state.photoType, function () { self.setState({ photoType: option.k, openMenu: null }); });
          })
        ) : null
      );
    }

    renderFocalDropdown() {
      var open = this.state.openMenu === 'focal';
      var label = this.state.focalKey === 'auto' ? 'Auto' : this.state.focalKey + ' mm';
      var self = this;
      return h('div', { style: DROPDOWN_WRAP_STYLE },
        h(Hoverable, { render: function (hovered, onEnter, onLeave) {
          return h('button', {
            type: 'button', onClick: function (e) { self.toggleMenu('focal', e); },
            onMouseEnter: onEnter, onMouseLeave: onLeave, style: SHOT_DETAIL_BUTTON_STYLE(hovered)
          },
            h('span', { key: 'label', style: SHOT_DETAIL_LABEL_STYLE }, 'Focal length'),
            label,
            h('span', { key: 'caret', style: SHOT_DETAIL_CARET_STYLE }, '▾')
          );
        } }),
        open ? h('div', { style: withMotion(SHOT_MENU_STYLE, this.state.reducedMotion) },
          FOCALS.map(function (option) {
            return self.renderShotDetailRow(option, self.state.focalKey, function () { self.setState({ focalKey: option.k, openMenu: null }); });
          })
        ) : null
      );
    }

    renderLightDropdown() {
      var open = this.state.openMenu === 'light';
      var self = this;
      var label = this.state.lightKey === 'auto' ? 'Auto' : (LIGHTS.filter(function (l) { return l.k === self.state.lightKey; })[0] || {}).label;
      return h('div', { style: DROPDOWN_WRAP_STYLE },
        h(Hoverable, { render: function (hovered, onEnter, onLeave) {
          return h('button', {
            type: 'button', onClick: function (e) { self.toggleMenu('light', e); },
            onMouseEnter: onEnter, onMouseLeave: onLeave, style: SHOT_DETAIL_BUTTON_STYLE(hovered)
          },
            h('span', { key: 'label', style: SHOT_DETAIL_LABEL_STYLE }, 'Light'),
            label,
            h('span', { key: 'caret', style: SHOT_DETAIL_CARET_STYLE }, '▾')
          );
        } }),
        open ? h('div', { style: withMotion(SHOT_MENU_STYLE, this.state.reducedMotion) },
          LIGHTS.map(function (option) {
            return self.renderShotDetailRow(option, self.state.lightKey, function () { self.setState({ lightKey: option.k, openMenu: null }); });
          })
        ) : null
      );
    }

    /** The hidden native file input (T8 §1) — the actual file-picker UI;
        opened programmatically by openFilePicker(). `accept` is a client
        hint only, not a security boundary (the backend re-validates every
        upload regardless, app/services/decode.py). */
    renderHiddenFileInput() {
      return h('input', {
        key: 'file-input', ref: this.fileInputRef, type: 'file',
        accept: '.nef,.cr3,.arw,.dng,.jpg,.jpeg,.png',
        style: { display: 'none' }, onChange: this.handleFileInputChange
      });
    }

    renderIdleBoxContent() {
      return h('div', { style: IDLE_CONTENT_WRAP_STYLE },
        this.renderHiddenFileInput(),
        // T8 §1: clicking the mark/drag-text opens the file picker — the
        // dropdowns below have their own onClick and are left out of this
        // clickable group so they don't also open the picker.
        h('div', {
          key: 'clickable-mark', onClick: this.openFilePicker,
          style: { cursor: 'pointer', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 13 }
        },
          h('div', { key: 'mark', style: RECORD_MARK_RING_STYLE }, h('div', { style: RECORD_MARK_DOT_STYLE })),
          h('div', { key: 'drag-text', style: DRAG_TEXT_STYLE }, 'Drag your RAW file here')
        ),
        // feature-3, T2: [Type ▾] [Focal ▾] [Light ▾] — three pre-upload
        // shot-detail hints side by side (plan.md O1's idle-box mock). The
        // "or"/sample-chooser UI that used to follow this row is gone
        // entirely (operator O1 — the sample capability is removed).
        h('div', { key: 'shot-details', style: SHOT_DETAILS_ROW_STYLE }, this.renderTypeDropdown(), this.renderFocalDropdown(), this.renderLightDropdown()),
        h('div', { key: 'format-line', style: FORMAT_LINE_STYLE }, 'NEF · CR3 · ARW · DNG — nothing leaves your device')
      );
    }

    /** T8 (plan.md Frontend Part 2): the static analyzing panel — a fixed
        headline, the upload's filename (through `displayFileName`'s clamp,
        AC28), and the four metric families `ANALYZING_METRIC_FAMILIES`
        mirrors from `_build_user_prompt`, all shown at once for the whole
        'analyzing' stage. No cycling text, no `n / m` counter — the old
        six-string status feed looped through its own length every 750ms, so
        any call slower than 4.5s showed the last entry then the first again,
        and it claimed work the backend never does ('Checking noise at
        100%…' — there is no noise metric and metrics never ran at 100%).
        The 750ms interval that used to drive that cycle survives unchanged
        as `_analyzeBackstopTicker` (componentDidMount) — this render no
        longer reads a per-step index, which T8 removed entirely from
        state. */
    renderAnalyzingBoxContent() {
      var reduced = this.state.reducedMotion;
      return h('div', { style: ANALYZING_WRAP_STYLE },
        buildSpinner(reduced),
        h('div', { key: 'headline', style: withMotion(STATUS_TEXT_STYLE, reduced) }, 'Analyzing uploaded image'),
        h('div', { key: 'filename', style: ANALYZING_FILENAME_STYLE }, displayFileName(this.state.pendingFileName)),
        h('div', { key: 'looking-at', style: ANALYZING_LOOKING_AT_WRAP_STYLE },
          h('div', { key: 'label', style: ANALYZING_LOOKING_AT_LABEL_STYLE }, 'Looking at'),
          h('ul', { key: 'list', style: ANALYZING_FAMILY_LIST_STYLE },
            ANALYZING_METRIC_FAMILIES.map(function (family) {
              return h('li', { key: family.label, style: ANALYZING_FAMILY_ITEM_STYLE },
                '· ', h('strong', null, family.label), ' — ' + family.detail
              );
            })
          )
        ),
        h('div', { key: 'format-line', style: FORMAT_LINE_STYLE }, 'nothing leaves your device')
      );
    }

    /** T8 §4: the inline error state for any /analyze failure — the
        backend's own safe error.message (app/errors.py's envelope), never
        internals, plus a "Try another photo" button back to idle. */
    renderErrorBoxContent() {
      return h('div', { style: ANALYZING_WRAP_STYLE },
        h('div', { key: 'mark', style: ERROR_MARK_RING_STYLE }, h('span', { style: ERROR_MARK_GLYPH_STYLE }, '!')),
        h('div', { key: 'message', style: ERROR_MESSAGE_STYLE }, this.state.errorMessage || 'Something went wrong. Please try again.'),
        h(Hoverable, { key: 'retry', render: (hovered, onEnter, onLeave) => h('button', {
          type: 'button', onClick: this.reset, onMouseEnter: onEnter, onMouseLeave: onLeave, style: RESET_BUTTON_STYLE(hovered)
        }, 'Try another photo') })
      );
    }

    renderHowItWorks() {
      var columns = [
        // T10 (AC36, O5): the old "no accounts, no uploads" promise is now
        // false — accounts exist and every analysis is saved to the
        // caller's private history. Replaced, not left in place.
        { numeral: '01', title: 'Drop your RAW', prose: 'Straight off the card — NEF, CR3, ARW or DNG. Saved privately to your own history.' },
        { numeral: '02', title: 'We read the light', prose: 'Histogram, white balance, noise and edges — the boring part, done for you.' },
        { numeral: '03', title: 'Follow the recipe', prose: 'A dozen friendly moves, in plain words, in the order you’d do them in Lightroom.' }
      ];
      return h('div', { style: HOW_IT_WORKS_OUTER_STYLE },
        h('div', { style: HOW_IT_WORKS_GRID_STYLE },
          columns.map(function (column) {
            return h('div', { key: column.numeral },
              h('div', { key: 'numeral', style: HOW_IT_WORKS_NUMERAL_STYLE }, column.numeral),
              h('div', { key: 'title', style: HOW_IT_WORKS_TITLE_STYLE }, column.title),
              h('p', { key: 'prose', style: HOW_IT_WORKS_PROSE_STYLE }, column.prose)
            );
          })
        )
      );
    }

    renderHomeAndAnalyzing() {
      var stage = this.state.stage;
      // T8 §1: the drop box itself is the dragover/dragenter/dragleave/drop
      // target; handlers guard on stage==='idle' internally (analyzing/error
      // ignore drops). The tint merges the same DROP_BOX_STYLE base the
      // design uses everywhere else, never a separate style object.
      var dropBoxStyle = this.state.dragActive
        ? Object.assign({}, DROP_BOX_STYLE, DROP_BOX_ACTIVE_EXTRA_STYLE)
        : DROP_BOX_STYLE;
      return h('div', null,
        h('div', { key: 'home', 'data-screen-label': 'Home', style: HOME_WRAP_STYLE },
          h('div', { key: 'eyebrow', style: EYEBROW_STYLE }, 'RAW in → recipe out'),
          h('h1', { key: 'headline', style: H1_IDLE_STYLE }, 'Better edits, ', h('em', null, 'before'), ' you open Lightroom.'),
          h('p', { key: 'sub', style: HERO_SUB_STYLE }, 'Drop in a RAW file and get a friendly, human-readable editing recipe — exposure, color and detail, explained like a patient teacher.'),
          h('div', {
            key: 'drop-box', style: dropBoxStyle,
            onDragOver: this.handleDragOver, onDragEnter: this.handleDragOver,
            onDragLeave: this.handleDragLeave, onDrop: this.handleDrop
          },
            stage === 'idle' ? this.renderIdleBoxContent() : null,
            stage === 'analyzing' ? this.renderAnalyzingBoxContent() : null,
            stage === 'error' ? this.renderErrorBoxContent() : null
          )
        ),
        this.renderHowItWorks()
      );
    }

    /** CMP-12, the vibe-tab segmented control — reused as-is by SCREEN-C's
        letter (T11) via the optional `onSelect` param (defaults to the
        analyze flow's own `this.state.vibe` when omitted, so the existing
        SCREEN-3 call site below is byte-for-byte unchanged — no regression
        risk on an already-verified path). */
    renderVibeTabs(activeKey, onSelect) {
      var self = this;
      var selectVibe = onSelect || function (key) { self.setState({ vibe: key, copied: false }); };
      return h('div', { style: VIBE_TABS_WRAP_STYLE },
        h('div', { key: 'label', style: VIBE_TABS_LABEL_STYLE }, 'Editing vibe'),
        h('div', { key: 'track', style: VIBE_TABS_TRACK_STYLE },
          VIBES.map(function (vibe) {
            if (vibe.k === activeKey) {
              return h('button', { key: vibe.k, type: 'button', style: VIBE_TAB_ACTIVE_STYLE }, vibe.label);
            }
            return h(Hoverable, { key: vibe.k, render: function (hovered, onEnter, onLeave) {
              return h('button', {
                type: 'button', onClick: function () { selectVibe(vibe.k); },
                onMouseEnter: onEnter, onMouseLeave: onLeave, style: VIBE_TAB_INACTIVE_STYLE(hovered)
              }, vibe.label);
            } });
          })
        )
      );
    }

    renderResults() {
      var result = this.state.result;
      if (!result) return null;
      var vibeKey = this.curVibeKey();
      // T8: fRec/lRec can each independently be null now (a real upload with
      // no sample and no explicit pick has no known focal/light) — build the
      // header chip's shotMeta and the letter's shotNote gracefully from
      // whatever is actually known, rather than assuming both are present
      // (the mock always had a sample selected, so both always existed).
      var fRec = this.resolvedFocalRecord();
      var lRec = this.resolvedLightRecord();
      var shotMeta = (fRec ? fRec.label : 'Focal length not specified') + ' · ' + (lRec ? lRec.short : 'light not specified');
      var shotNoteParts = [];
      if (fRec && fRec.note) shotNoteParts.push(fRec.note);
      if (lRec && lRec.note) shotNoteParts.push(lRec.note);
      var shotNote = shotNoteParts.length ? shotNoteParts.join(', and ') + '. I’ve folded that into the moves below.' : '';
      var signOff = this.currentSignOff();
      return h('div', { 'data-screen-label': "Results — editor's note", style: withMotion({ animation: 'kfUp .55s ease both' }, this.state.reducedMotion) },
        h('div', { key: 'header', style: RESULTS_HEADER_WRAP_STYLE },
          h('div', { key: 'eyebrow', style: EYEBROW_STYLE }, 'Your recipe, in plain words'),
          h('h1', { key: 'headline', style: H1_RESULTS_STYLE }, 'A note about your photo.'),
          h('p', { key: 'sub', style: RESULTS_SUB_STYLE }, result.headerNote)
        ),
        this.renderVibeTabs(vibeKey),
        h('div', { key: 'card', style: LETTER_CARD_STYLE },
          h('div', { key: 'card-header', style: LETTER_HEADER_ROW_STYLE },
            h('span', { key: 'label', style: LABEL_PILL_STYLE }, 'From your Lightnotes editor'),
            h('span', { key: 'meta', style: LETTER_META_STYLE }, result.file + ' · ' + result.date + ' · ' + shotMeta)
          ),
          h('div', { key: 'card-body', style: LETTER_BODY_STYLE }, renderLetter(result, vibeKey, shotNote, signOff)),
          h('div', { key: 'ps', style: PS_ROW_STYLE }, 'P.S. These are starting points, not laws — trust your eye over my math.')
        ),
        h('div', { key: 'actions', style: ACTIONS_ROW_STYLE },
          h(Hoverable, { key: 'copy', render: (hovered, onEnter, onLeave) => h('button', {
            type: 'button', onClick: this.copy, onMouseEnter: onEnter, onMouseLeave: onLeave, style: COPY_BUTTON_STYLE(hovered)
          }, this.state.copied ? 'Copied ✓' : 'Copy these notes') }),
          h(Hoverable, { key: 'reset', render: (hovered, onEnter, onLeave) => h('button', {
            type: 'button', onClick: this.reset, onMouseEnter: onEnter, onMouseLeave: onLeave, style: RESET_BUTTON_STYLE(hovered)
          }, 'Analyze another RAW') })
        )
      );
    }

    renderFooter() {
      return h('div', { style: FOOTER_STYLE }, 'LIGHTNOTES · YOUR RAW STAYS ON YOUR DEVICE');
    }

    /** `view === 'loading'` — the brief window before Firebase's local
        persistence resolves the initial auth state (T10). Deliberately
        minimal (no spinner/motion): this resolves promptly off local
        storage with no network round-trip, so a heavier loading treatment
        would mostly just flash. */
    renderLoading() {
      return h('div', { key: 'loading', 'data-screen-label': 'Loading', style: LOADING_WRAP_STYLE },
        h('p', { style: SIGNIN_NOTE_STYLE }, 'Loading…')
      );
    }

    /** SCREEN-A — Sign in (T10, AC36). Centered card in the existing shell:
        eyebrow + serif headline + a single "Continue with Google" ink pill
        (the only provider — see signIn()'s docstring) + an honest note that
        this runs against a local emulator. A sign-in failure — almost
        always the emulator not running — reuses the exact error-box visual
        language (ERROR_MARK_RING/GLYPH/MESSAGE) the analyze flow's
        renderErrorBoxContent uses, per plan.md's "Frontend" section. */
    renderSignIn() {
      var busy = this.state.authBusy;
      var googleButtonStyle = function (hovered) {
        var base = GOOGLE_BUTTON_STYLE(hovered);
        return busy ? Object.assign({}, base, GOOGLE_BUTTON_DISABLED_EXTRA_STYLE) : base;
      };
      return h('div', { key: 'signin', 'data-screen-label': 'Sign in', style: SIGNIN_WRAP_STYLE },
        h('div', { key: 'eyebrow', style: EYEBROW_STYLE }, 'Private, per-account history'),
        h('h1', { key: 'headline', style: SIGNIN_HEADLINE_STYLE }, 'Sign in to Lightnotes.'),
        h('p', { key: 'sub', style: HERO_SUB_STYLE }, 'Your uploads, results and re-runs are kept private to your account.'),
        h('div', { key: 'card', style: SIGNIN_CARD_STYLE },
          this.state.authError
            ? h('div', { key: 'error', style: SIGNIN_ERROR_WRAP_STYLE },
                h('div', { key: 'mark', style: ERROR_MARK_RING_STYLE }, h('span', { style: ERROR_MARK_GLYPH_STYLE }, '!')),
                h('div', { key: 'message', style: ERROR_MESSAGE_STYLE }, this.state.authError)
              )
            : null,
          h(Hoverable, { key: 'google', render: (hovered, onEnter, onLeave) => h('button', {
            type: 'button', disabled: busy, onClick: this.signIn,
            onMouseEnter: onEnter, onMouseLeave: onLeave, style: googleButtonStyle(hovered)
          }, busy ? 'Signing in…' : 'Continue with Google') }),
          h('p', { key: 'note', style: SIGNIN_NOTE_STYLE }, 'Runs against a local Firebase Auth emulator — no real Google account is contacted.')
        )
      );
    }

    /** One SCREEN-B row: thumbnail (CMP-4-adjacent, via AuthorizedImage) +
        filename + date/size meta, the whole row clickable through to
        SCREEN-C. NOTE — plan.md's Frontend prose calls for a "latest-result
        summary" per row, but `PhotoSummary` (T5, ASVS 15.3.1 "minimal
        response fields") deliberately carries metadata only, no analysis
        content; the full letter is one click away via the detail endpoint
        the design/plan for that schema already settled. This row shows
        every field the list response actually has. */
    renderHistoryRow(photo) {
      var self = this;
      return h(Hoverable, { key: photo.id, render: function (hovered, onEnter, onLeave) {
        return h('button', {
          type: 'button', onClick: function () { self.openPhoto(photo.id); },
          onMouseEnter: onEnter, onMouseLeave: onLeave, style: HISTORY_ROW_STYLE(hovered)
        },
          h(AuthorizedImage, { key: 'thumb', src: '/api/photos/' + photo.id + '/image', extension: photo.extension, style: HISTORY_THUMB_STYLE, alt: photo.display_filename }),
          h('div', { key: 'meta' },
            h('div', { style: HISTORY_ROW_FILENAME_STYLE }, photo.display_filename),
            h('div', { style: HISTORY_ROW_META_STYLE }, formatPhotoDate(photo.created_at) + ' · ' + formatByteSize(photo.byte_size))
          )
        );
      } });
    }

    /** SCREEN-B — Photo history (T11, AC36). `GET /api/photos`, keyset-
        paginated (AC17); "Load more" drives the cursor. Empty state per
        plan.md's exact copy. */
    renderHistory() {
      var self = this;
      var showEmptyState = !this.state.photosLoading && this.state.photosLoaded && this.state.photosList.length === 0 && !this.state.photosError;
      return h('div', { key: 'history', 'data-screen-label': 'Photo history', style: HISTORY_WRAP_STYLE },
        h('div', { key: 'eyebrow', style: EYEBROW_STYLE }, 'Your photos'),
        h('h1', { key: 'headline', style: H1_RESULTS_STYLE }, 'Photo history.'),
        this.state.photosError ? h('p', { key: 'error', style: ERROR_MESSAGE_STYLE }, this.state.photosError) : null,
        showEmptyState ? h('p', { key: 'empty', style: HISTORY_EMPTY_STYLE }, 'No photos yet — analyze your first RAW.') : null,
        (this.state.photosLoading && this.state.photosList.length === 0) ? h('p', { key: 'loading', style: SIGNIN_NOTE_STYLE }, 'Loading…') : null,
        h('div', { key: 'list', style: HISTORY_LIST_STYLE },
          this.state.photosList.map(function (photo) { return self.renderHistoryRow(photo); })
        ),
        this.state.photosNextCursor ? h('div', { key: 'load-more', style: { textAlign: 'center', marginTop: 22 } },
          h(Hoverable, { render: (hovered, onEnter, onLeave) => h('button', {
            type: 'button', disabled: this.state.photosLoading, onClick: this.loadMorePhotos,
            onMouseEnter: onEnter, onMouseLeave: onLeave, style: RESET_BUTTON_STYLE(hovered)
          }, this.state.photosLoading ? 'Loading…' : 'Load more') })
        ) : null
      );
    }

    /** SCREEN-C's latest/prior switcher — CMP-12's exact visual pattern
        (VIBE_TABS_*), reused for two static options rather than the
        analyze flow's four VIBES (plan.md: "reusing CMP-12 tabs"). Renders
        nothing when there's only one stored version — a fresh photo with
        no re-run yet has nothing to switch between. */
    renderVersionSwitcher(resultsCount) {
      if (resultsCount < 2) return null;
      var self = this;
      var options = [{ index: 0, label: 'Latest' }, { index: 1, label: 'Prior version' }];
      return h('div', { key: 'version-switcher', style: VIBE_TABS_WRAP_STYLE },
        h('div', { key: 'label', style: VIBE_TABS_LABEL_STYLE }, 'Version'),
        h('div', { key: 'track', style: VIBE_TABS_TRACK_STYLE },
          options.map(function (option) {
            if (option.index === self.state.detailVersionIndex) {
              return h('button', { key: option.index, type: 'button', style: VIBE_TAB_ACTIVE_STYLE }, option.label);
            }
            return h(Hoverable, { key: option.index, render: function (hovered, onEnter, onLeave) {
              return h('button', {
                type: 'button', onClick: function () { self.setState({ detailVersionIndex: option.index, detailVibe: 'natural' }); },
                onMouseEnter: onEnter, onMouseLeave: onLeave, style: VIBE_TAB_INACTIVE_STYLE(hovered)
              }, option.label);
            } });
          })
        )
      );
    }

    /** SCREEN-C — Photo detail / re-run (T11, AC36). The stored image
        (AuthorizedImage) + the latest/prior switcher + CMP-13's exact
        letter card (`renderLetter`/LETTER_CARD_STYLE, unchanged from
        SCREEN-3) + "Re-run analysis" + "Delete this photo". Re-run in
        flight or failed NEVER unmounts the letter — AC19's preserve-on-
        failure made visible; only the status/error line below the actions
        row changes. */
    renderDetail() {
      var self = this;
      if (this.state.detailLoading) {
        return h('div', { key: 'detail', 'data-screen-label': 'Photo detail', style: LOADING_WRAP_STYLE },
          h('p', { style: SIGNIN_NOTE_STYLE }, 'Loading…')
        );
      }
      if (this.state.detailError) {
        return h('div', { key: 'detail', 'data-screen-label': 'Photo detail', style: LOADING_WRAP_STYLE },
          h('div', { key: 'error', style: SIGNIN_ERROR_WRAP_STYLE },
            h('div', { key: 'mark', style: ERROR_MARK_RING_STYLE }, h('span', { style: ERROR_MARK_GLYPH_STYLE }, '!')),
            h('div', { key: 'message', style: ERROR_MESSAGE_STYLE }, this.state.detailError)
          ),
          h(Hoverable, { render: (hovered, onEnter, onLeave) => h('button', {
            type: 'button', onClick: this.openHistory, onMouseEnter: onEnter, onMouseLeave: onLeave, style: RESET_BUTTON_STYLE(hovered)
          }, 'Back to history') })
        );
      }
      var photo = this.state.detailPhoto;
      if (!photo || !photo.results.length) return null;

      var versionIndex = Math.min(this.state.detailVersionIndex, photo.results.length - 1);
      var version = photo.results[versionIndex];
      var vibeKey = version.analysis.vibes[this.state.detailVibe] ? this.state.detailVibe : 'natural';
      var shotMetaAndNote = buildShotMetaAndNote(version.focal, version.light);
      var signOff = this._detailSignOff || SIGNOFFS[0];
      var rerunDisabled = this.state.detailRerunBusy || this.state.detailDeleteBusy;

      return h('div', { key: 'detail', 'data-screen-label': 'Photo detail', style: DETAIL_WRAP_STYLE },
        h(Hoverable, { key: 'back', render: (hovered, onEnter, onLeave) => h('button', {
          type: 'button', onClick: this.openHistory, onMouseEnter: onEnter, onMouseLeave: onLeave, style: DETAIL_BACK_LINK_STYLE(hovered)
        }, '← Back to history') }),
        h('div', { key: 'eyebrow', style: Object.assign({}, EYEBROW_STYLE, { marginTop: 14 }) }, 'Photo detail'),
        h('h1', { key: 'headline', style: H1_RESULTS_STYLE }, photo.display_filename),
        h('div', { key: 'image', style: DETAIL_IMAGE_WRAP_STYLE },
          h(AuthorizedImage, { src: '/api/photos/' + photo.id + '/image', extension: photo.extension, alt: photo.display_filename, style: { width: '100%', maxHeight: 420, objectFit: 'cover', display: 'block' } })
        ),
        this.renderVersionSwitcher(photo.results.length),
        this.renderVibeTabs(vibeKey, function (key) { self.setState({ detailVibe: key }); }),
        h('div', { key: 'card', style: LETTER_CARD_STYLE },
          h('div', { key: 'card-header', style: LETTER_HEADER_ROW_STYLE },
            h('span', { key: 'label', style: LABEL_PILL_STYLE }, 'From your Lightnotes editor'),
            h('span', { key: 'meta', style: LETTER_META_STYLE }, version.analysis.file + ' · ' + version.analysis.date + ' · ' + shotMetaAndNote.shotMeta)
          ),
          h('div', { key: 'card-body', style: LETTER_BODY_STYLE }, renderLetter(version.analysis, vibeKey, shotMetaAndNote.shotNote, signOff)),
          h('div', { key: 'ps', style: PS_ROW_STYLE }, 'P.S. These are starting points, not laws — trust your eye over my math.')
        ),
        h('div', { key: 'actions', style: DETAIL_ACTIONS_ROW_STYLE },
          h(Hoverable, { key: 'rerun', render: (hovered, onEnter, onLeave) => h('button', {
            type: 'button', disabled: rerunDisabled, onClick: this.rerunPhoto,
            onMouseEnter: onEnter, onMouseLeave: onLeave, style: COPY_BUTTON_STYLE(hovered)
          }, this.state.detailRerunBusy ? 'Re-running…' : 'Re-run analysis') }),
          h(Hoverable, { key: 'delete', render: (hovered, onEnter, onLeave) => h('button', {
            type: 'button', disabled: rerunDisabled, onClick: this.deletePhoto,
            onMouseEnter: onEnter, onMouseLeave: onLeave, style: RESET_BUTTON_STYLE(hovered)
          }, this.state.detailDeleteBusy ? 'Deleting…' : 'Delete this photo') })
        ),
        this.state.detailRerunBusy ? h('div', { key: 'rerun-status', style: DETAIL_STATUS_ROW_STYLE },
          buildSpinner(this.state.reducedMotion),
          h('span', { style: STATUS_TEXT_STYLE }, 'Re-running analysis…')
        ) : null,
        this.state.detailRerunError ? h('p', { key: 'rerun-error', style: DETAIL_RERUN_ERROR_STYLE }, this.state.detailRerunError) : null,
        this.state.detailDeleteError ? h('p', { key: 'delete-error', style: DETAIL_RERUN_ERROR_STYLE }, this.state.detailDeleteError) : null
      );
    }

    /** SCREEN-D — Account (T11, AC36). An honest note about the shared
        daily Claude cap and where data lives (plan.md's "an honest note
        about the daily Claude cap and where data lives (`var/`)"), plus
        delete-my-account gated on the exact typed confirmation the backend
        schema requires (`DeleteConfirm.confirm`). */
    renderAccount() {
      var confirmed = this.state.accountConfirmText === 'DELETE MY ACCOUNT';
      var busy = this.state.accountDeleteBusy;
      var buttonStyle = function (hovered) {
        var base = ACCOUNT_DANGER_BUTTON_STYLE(hovered);
        return (!confirmed || busy) ? Object.assign({}, base, ACCOUNT_DANGER_BUTTON_DISABLED_EXTRA_STYLE) : base;
      };
      return h('div', { key: 'account', 'data-screen-label': 'Account', style: ACCOUNT_WRAP_STYLE },
        h('div', { key: 'eyebrow', style: EYEBROW_STYLE }, 'Account'),
        h('h1', { key: 'headline', style: H1_RESULTS_STYLE }, 'Your account.'),
        h('p', { key: 'cap-note', style: ACCOUNT_NOTE_STYLE }, 'Every analysis and re-run counts against this app’s shared daily Claude budget — once it’s reached, new analyses are refused until it resets. Your photos and results live locally in this app’s own storage (var/) — nothing is sent anywhere else.'),
        h('div', { key: 'card', style: ACCOUNT_CARD_STYLE },
          h('div', { key: 'label', style: ACCOUNT_LABEL_STYLE }, 'Delete your account'),
          h('p', { key: 'warn', style: ACCOUNT_NOTE_STYLE }, 'This permanently deletes every photo and result and signs you out for good — there is no undo. Type ', h('strong', { key: 'strong' }, 'DELETE MY ACCOUNT'), ' to confirm.'),
          h('input', {
            key: 'confirm-input', type: 'text', value: this.state.accountConfirmText,
            onChange: (event) => this.setState({ accountConfirmText: event.target.value }),
            placeholder: 'DELETE MY ACCOUNT', style: ACCOUNT_CONFIRM_INPUT_STYLE
          }),
          this.state.accountDeleteError ? h('p', { key: 'error', style: Object.assign({}, ERROR_MESSAGE_STYLE, { textAlign: 'left' }) }, this.state.accountDeleteError) : null,
          h(Hoverable, { key: 'delete-button', render: (hovered, onEnter, onLeave) => h('button', {
            type: 'button', disabled: !confirmed || busy, onClick: this.deleteAccount,
            onMouseEnter: onEnter, onMouseLeave: onLeave, style: buttonStyle(hovered)
          }, busy ? 'Deleting…' : 'Delete my account') })
        )
      );
    }

    render() {
      var view = this.state.view;
      var stage = this.state.stage;
      return h('div', null,
        h('div', { key: 'bg-layer', style: BG_FIXED_LAYER_STYLE }, this.buildBackground()),
        h('div', { key: 'content', style: CONTENT_COLUMN_STYLE },
          this.renderNav(),
          view === 'loading' ? this.renderLoading() : null,
          view === 'signin' ? this.renderSignIn() : null,
          view === 'home' && stage !== 'done' ? this.renderHomeAndAnalyzing() : null,
          view === 'home' && stage === 'done' ? this.renderResults() : null,
          view === 'history' ? this.renderHistory() : null,
          view === 'detail' ? this.renderDetail() : null,
          view === 'account' ? this.renderAccount() : null,
          this.renderFooter()
        )
      );
    }
  }

  var root = ReactDOM.createRoot(document.getElementById('root'));
  root.render(h(App));
})();
