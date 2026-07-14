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
 *   - the sample dropdown now fetches the bundled sample JPEG as a Blob and
 *     posts it through the SAME `runAnalysis()` path a real upload takes
 *     (AC9 — exercises the real analyzer, not a mock); `SAMPLES` no longer
 *     carries the old hardcoded mock `vibes`/`headerNote`/`opener`/`file`/
 *     `date` fields (dead now that the real backend generates that content;
 *     removed rather than left unused, per "delete before you add")
 *   - `analyzing` is now driven by the in-flight fetch promise, not a fixed
 *     timer; the STATUS text feed still cycles every 750ms (unchanged
 *     ticker) while the request is outstanding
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
  var OR_TEXT_STYLE = st('font-size:13px;color:#8a867f');
  var SAMPLE_BUTTON_STYLE = hoverMerge(
    st('border:none;cursor:pointer;background:#1f1e1c;color:#f7f6f4;border-radius:999px;padding:12px 24px;font-size:14px;font-weight:500;display:flex;align-items:center;gap:9px;transition:all .2s ease'),
    'transform:translateY(-1px);background:#000000'
  );
  var SAMPLE_CARET_STYLE = st('font-size:11px;opacity:.7');
  var SAMPLE_MENU_STYLE = st('position:absolute;left:50%;transform:translateX(-50%);top:calc(100% + 10px);z-index:10;min-width:272px;background:#ffffff;border:1px solid rgba(31,30,28,.1);border-radius:18px;box-shadow:0 30px 70px -25px rgba(31,30,28,.35);padding:7px;text-align:left;animation:kfUp .2s ease both');
  var SAMPLE_ROW_STYLE = hoverMerge(
    st('display:flex;flex-direction:column;gap:2px;padding:11px 15px;border-radius:12px;cursor:pointer'),
    'background:#f1efeb'
  );
  var SAMPLE_ROW_LABEL_STYLE = st('font-size:14px;font-weight:600;color:#1f1e1c');
  var SAMPLE_ROW_DESC_STYLE = st('font-family:ui-monospace,Menlo,monospace;font-size:10.5px;color:#a09c94');
  var FORMAT_LINE_STYLE = st('font-family:ui-monospace,Menlo,monospace;font-size:11.5px;color:#a09c94');
  var ANALYZING_WRAP_STYLE = st('display:flex;flex-direction:column;align-items:center;gap:14px;padding:8px 0');
  var STATUS_TEXT_STYLE = st('font-size:15px;font-weight:500;animation:kfPulse 1.6s ease-in-out infinite');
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

  // ==========================================================================
  // 1. CONTENT DATA — verbatim from design/Lightnotes App.dc.html's logic
  //    class (design/README.md "Content data"). VIBES/FOCALS/LIGHTS/SIGNOFFS
  //    are permanent UI content (plan.md "Client-side data banks kept from
  //    the design — not backend concerns").
  //
  //    SAMPLES (T8): trimmed to just the dropdown row + shot-context seed
  //    (`label`/`desc`/`focal`/`light`) plus the bundled asset path (`src`)
  //    and the filename sent to the backend (`filename`). The original
  //    design's hardcoded mock `vibes`/`headerNote`/`opener`/`file`/`date`
  //    fields are REMOVED here (not just unused) — the real backend now
  //    generates that content for every analysis, sample or upload alike
  //    (plan.md "Sample-photo flow": "The header file/date come from the
  //    real response... replacing the mock placeholders"), so keeping the
  //    old mock copy around would be dead weight (code-standards "delete
  //    before you add").
  // ==========================================================================

  var STATUS = ['Opening {file}…', 'Reading the histogram…', 'Measuring white balance…', 'Checking noise at 100%…', 'Tracing edges & detail…', 'Writing your note…'];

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

  // Bundled sample photos (plan.md "Sample-photo flow" + approved Q3: three
  // small original JPEGs, app/static/samples/). Picking one fetches the
  // asset as a Blob and posts it through the exact same runAnalysis() path
  // a real upload takes (AC9) — pre-seeded focal/light match the design's
  // original SAMPLES focal/light so Claude leans toward the right genre.
  var SAMPLES = {
    portrait: { label: 'Portrait', desc: '85 mm · window light', focal: '85', light: 'side', src: '/static/samples/portrait.jpg', filename: 'portrait.jpg' },
    scenic: { label: 'Scenic portrait', desc: '35 mm · golden-hour backlight', focal: '35', light: 'back', src: '/static/samples/scenic.jpg', filename: 'scenic.jpg' },
    landscape: { label: 'Landscape', desc: '24 mm · late-afternoon valley', focal: '24', light: 'front', src: '/static/samples/landscape.jpg', filename: 'landscape.jpg' }
  };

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

  class App extends React.Component {
    constructor(props) {
      super(props);
      // stage: 'idle' (home) | 'analyzing' (spinner box) | 'done' (letter
      //        results) | 'error' (inline /analyze failure, T8)
      // result: the AnalysisResult-shaped object driving the letter+clipboard
      //         (null until the first analysis completes)
      // copied: "Copy these notes" feedback · step: STATUS index while analyzing
      // signIdx: SIGNOFFS index; -1 = not analyzed yet -> per-load random _sign0 is used
      // sampleKey: SAMPLES key picked from the dropdown (null for a real
      //            upload — never falls back to a sample for shot-context
      //            display purposes, T8) · vibe: results tab key
      // openMenu: which home dropdown is open (null | 'sample' | 'focal' | 'light')
      // focalKey/lightKey: shot-detail picks ('auto' inherits from the sample photo)
      // dragActive: dragover/dragenter tint on the drop box (T8 §1)
      // errorMessage: the backend's safe error.message for the 'error' stage (T8 §4)
      // pendingFileName: the upload's filename, shown in the analyzing STATUS
      //                  feed (T8 — replaces the mock's SAMPLES-derived file name)
      // reducedMotion: the live prefers-reduced-motion preference (T8 §7)
      this.state = {
        stage: 'idle', copied: false, step: 0, signIdx: -1, sampleKey: null,
        vibe: 'natural', openMenu: null, focalKey: 'auto', lightKey: 'auto', result: null,
        dragActive: false, errorMessage: null, pendingFileName: null,
        reducedMotion: readReducedMotionQuery().matches
      };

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

      // status ticker: advances the analyzing feedback every 750 ms
      this._statusTicker = setInterval(function () {
        if (self.state.stage !== 'analyzing') return;
        self.setState(function (s) { return { step: (s.step + 1) % STATUS.length }; });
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
      this._timers.forEach(clearTimeout);
      clearTimeout(this._copyTimer);
      clearInterval(this._statusTicker);
    }

    /** The currently-picked sample record, or null when no sample was picked
        (e.g. a real file-input/drag upload, T8) — deliberately never falls
        back to a default sample: a plain upload has no sample to infer
        shot-context DISPLAY from (see resolvedFocalRecord/resolvedLightRecord). */
    curSample() {
      return this.state.sampleKey ? SAMPLES[this.state.sampleKey] : null;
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
        wins; 'auto' inherits from a picked sample; 'auto' with no sample (a
        plain upload) resolves to null so the letter can honestly omit what
        it doesn't know (T8 — renderLetter skips an empty shot-note). */
    resolvedFocalRecord() {
      var sample = this.curSample();
      var key = this.state.focalKey !== 'auto' ? this.state.focalKey : (sample ? sample.focal : null);
      return key ? (FOCALS.filter(function (f) { return f.k === key; })[0] || null) : null;
    }
    resolvedLightRecord() {
      var sample = this.curSample();
      var key = this.state.lightKey !== 'auto' ? this.state.lightKey : (sample ? sample.light : null);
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

    /** Toggle one home dropdown ('sample' | 'focal' | 'light'); opening one closes the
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
      this.setState({ stage: 'done', step: 0, signIdx: nextIndex, result: analysisResult });
      try { window.scrollTo({ top: 0, behavior: 'smooth' }); } catch (error) { window.scrollTo(0, 0); }
    }

    /**
     * T8 — the real analysis pipeline: POST `file` to `/analyze` and drive
     * the idle -> analyzing -> done/error state machine, now genuinely
     * driven by the request's promise (plan.md open item #2) rather than a
     * fixed timer. `shotContext.focal`/`.light` are sent exactly as given
     * ('auto' included) — the backend resolves 'auto' itself. Every failure
     * mode (4xx validation, 503 missing-key, 429 rate-limit, or a network
     * failure) lands in the inline 'error' stage with the backend's own
     * safe `error.message` (plan.md open item #3, AC5/AC6's envelope —
     * never a raw exception or internal detail).
     */
    runAnalysis = (file, shotContext) => {
      if (this.state.stage === 'analyzing') return; // one in-flight request at a time
      var extension = extensionOf(file.name);
      if (ACCEPTED_UPLOAD_EXTENSIONS.indexOf(extension) === -1) {
        this.setState({ stage: 'error', errorMessage: 'That file type isn’t supported. Try a NEF, CR3, ARW, DNG, JPG or PNG.' });
        return;
      }
      this.setState({
        stage: 'analyzing', step: 0, vibe: 'natural', openMenu: null,
        errorMessage: null, pendingFileName: file.name || 'your photo'
      });
      var formData = new FormData();
      formData.append('file', file, file.name || 'upload');
      formData.append('focal', shotContext.focal);
      formData.append('light', shotContext.light);
      fetch('/analyze', { method: 'POST', body: formData })
        .then((response) => response.json().catch(function () { return {}; }).then((body) => {
          if (!response.ok) {
            var backendError = new Error((body && body.error && body.error.message) || 'Something went wrong. Please try again.');
            backendError.isAnalysisError = true;
            throw backendError;
          }
          return body;
        }))
        .then((analysisResult) => this._advanceToResults(analysisResult))
        .catch((error) => {
          var message = (error && error.isAnalysisError)
            ? error.message
            : 'Couldn’t reach the analyzer. Check your connection and try again.';
          this.setState({ stage: 'error', errorMessage: message });
        });
    };

    /** Sample-pick flow (T8, AC9): fetches the bundled sample JPEG as a Blob
        and runs it through the EXACT SAME runAnalysis() a real upload
        takes — no separate mock path, so samples exercise the real
        analyzer end to end, not canned data. */
    analyze = (styleKey) => {
      if (this.state.stage === 'analyzing') return;
      var key = SAMPLES[styleKey] ? styleKey : 'landscape';
      var sample = SAMPLES[key];
      // Finding #5 — keep "what was analyzed" == "what is shown": picking a
      // sample OVERRIDES focalKey/lightKey to the sample's own focal/light
      // (its true shot data), so the same values are BOTH sent to the backend
      // below AND displayed by resolvedFocalRecord()/resolvedLightRecord() in
      // the results letter. Previously a leftover explicit dropdown pick would
      // be displayed while the sample's own focal/light were the ones sent —
      // a silent mismatch between the analyzed and the shown shot-context.
      this.setState({ sampleKey: key, focalKey: sample.focal, lightKey: sample.light, openMenu: null });
      fetch(sample.src)
        .then((response) => {
          // Finding #6 — a missing sample asset returns a 404 HTML page, which
          // would otherwise be posted as a "photo" and come back as a
          // confusing "unreadable image" error. Fail honestly instead.
          if (!response.ok) throw new Error('sample asset fetch failed: ' + response.status);
          return response.blob();
        })
        .then((blob) => {
          var file = new File([blob], sample.filename, { type: 'image/jpeg' });
          this.runAnalysis(file, { focal: sample.focal, light: sample.light });
        })
        .catch(() => {
          this.setState({ stage: 'error', errorMessage: 'Couldn’t load that sample photo. Please try again.' });
        });
    };

    /** Opens the hidden file picker (T8 §1) — only reachable from idle;
        clicking the record-mark/drag-text area triggers this. */
    openFilePicker = () => {
      if (this.state.stage !== 'idle') return;
      if (this.fileInputRef.current) this.fileInputRef.current.click();
    };

    /** The hidden <input type=file>'s onChange — routes the picked file
        through the same runAnalysis() path as drag/drop and sample picks. */
    handleFileInputChange = (event) => {
      var file = event.target.files && event.target.files[0];
      event.target.value = ''; // allow re-selecting the same file later
      // Finding #4 — a real upload has no sample: clear any lingering
      // sampleKey so curSample() honors its "null for a real upload"
      // invariant (otherwise a previously-picked sample's focal/light would
      // still show on this upload's letter). focalKey/lightKey are left as-is
      // here — they carry the user's own explicit dropdown picks for THIS
      // upload; reset() is what returns them to 'auto' for a fresh start.
      if (file) {
        this.setState({ sampleKey: null });
        this.runAnalysis(file, { focal: this.state.focalKey, light: this.state.lightKey });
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
        runAnalysis() — the same path a picked file or sample takes. */
    handleDrop = (event) => {
      event.preventDefault();
      this.setState({ dragActive: false });
      if (this.state.stage !== 'idle') return;
      var file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
      // Finding #4 — same as handleFileInputChange: a dropped real file has no
      // sample, so clear any lingering sampleKey to keep curSample() null.
      if (file) {
        this.setState({ sampleKey: null });
        this.runAnalysis(file, { focal: this.state.focalKey, light: this.state.lightKey });
      }
    };

    /** "Analyze another RAW" / "Try another photo" — back to the idle home
        screen from either 'done' or the T8 'error' stage. */
    reset = () => {
      // Finding #4 — returning to idle is a clean slate: clear the picked
      // sample and return the shot-detail dropdowns to their 'auto' defaults,
      // so a sample analyzed just now can't leak its focal/light (which a
      // sample pick writes into focalKey/lightKey, see analyze()) into the
      // next real upload. curSample()'s "null for a real upload" invariant
      // depends on sampleKey being cleared here.
      this.setState({
        stage: 'idle', copied: false, step: 0, openMenu: null, errorMessage: null,
        dragActive: false, sampleKey: null, focalKey: 'auto', lightKey: 'auto'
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

    renderNav() {
      return h('div', { style: NAV_BAR_STYLE },
        h('div', { key: 'wordmark', style: WORDMARK_WRAP_STYLE },
          h('div', { style: WORDMARK_RING_STYLE }, h('div', { style: WORDMARK_DOT_STYLE })),
          h('span', { style: WORDMARK_TEXT_STYLE }, 'Lightnotes')
        ),
        h('div', { key: 'links', style: NAV_LINKS_WRAP_STYLE },
          h(Hoverable, { key: 'how', render: function (hovered, onEnter, onLeave) {
            return h('span', { style: NAV_LINK_STYLE(hovered), onMouseEnter: onEnter, onMouseLeave: onLeave }, 'How it works');
          } }),
          h(Hoverable, { key: 'examples', render: function (hovered, onEnter, onLeave) {
            return h('span', { style: NAV_LINK_STYLE(hovered), onMouseEnter: onEnter, onMouseLeave: onLeave }, 'Examples');
          } }),
          h(Hoverable, { key: 'signin', render: function (hovered, onEnter, onLeave) {
            return h('span', { style: NAV_SIGNIN_STYLE(hovered), onMouseEnter: onEnter, onMouseLeave: onLeave }, 'Sign in');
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

    renderSampleDropdown() {
      var open = this.state.openMenu === 'sample';
      var self = this;
      var activateOnKey = function (key) {
        return function (event) {
          if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); self.analyze(key); }
        };
      };
      return h('div', { style: DROPDOWN_WRAP_STYLE },
        h(Hoverable, { render: function (hovered, onEnter, onLeave) {
          return h('button', {
            type: 'button', onClick: function (e) { self.toggleMenu('sample', e); },
            onMouseEnter: onEnter, onMouseLeave: onLeave, style: SAMPLE_BUTTON_STYLE(hovered)
          }, 'Try a sample photo ', h('span', { key: 'caret', style: SAMPLE_CARET_STYLE }, '▾'));
        } }),
        open ? h('div', { style: withMotion(SAMPLE_MENU_STYLE, this.state.reducedMotion) },
          Object.keys(SAMPLES).map(function (key) {
            return h(Hoverable, { key: key, render: function (hovered, onEnter, onLeave) {
              return h('div', {
                onClick: function () { self.analyze(key); }, onKeyDown: activateOnKey(key),
                onMouseEnter: onEnter, onMouseLeave: onLeave, tabIndex: 0, role: 'menuitem',
                style: SAMPLE_ROW_STYLE(hovered)
              },
                h('span', { key: 'label', style: SAMPLE_ROW_LABEL_STYLE }, SAMPLES[key].label),
                h('span', { key: 'desc', style: SAMPLE_ROW_DESC_STYLE }, SAMPLES[key].desc)
              );
            } });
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
        // dropdowns/sample button below have their own onClick and are left
        // out of this clickable group so they don't also open the picker.
        h('div', {
          key: 'clickable-mark', onClick: this.openFilePicker,
          style: { cursor: 'pointer', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 13 }
        },
          h('div', { key: 'mark', style: RECORD_MARK_RING_STYLE }, h('div', { style: RECORD_MARK_DOT_STYLE })),
          h('div', { key: 'drag-text', style: DRAG_TEXT_STYLE }, 'Drag your RAW file here')
        ),
        h('div', { key: 'shot-details', style: SHOT_DETAILS_ROW_STYLE }, this.renderFocalDropdown(), this.renderLightDropdown()),
        h('div', { key: 'or', style: OR_TEXT_STYLE }, 'or'),
        this.renderSampleDropdown(),
        h('div', { key: 'format-line', style: FORMAT_LINE_STYLE }, 'NEF · CR3 · ARW · DNG — nothing leaves your device')
      );
    }

    /** T8 §2/§3: the STATUS feed's `{file}` now resolves to the real
        upload/sample filename (`pendingFileName`) instead of a mock
        SAMPLES lookup — the ticker itself (componentDidMount) is
        unchanged, it just keeps cycling for as long as `stage` stays
        'analyzing', which is now genuinely however long the request takes. */
    renderAnalyzingBoxContent() {
      var reduced = this.state.reducedMotion;
      var step = Math.min(this.state.step, STATUS.length - 1);
      var statusText = STATUS[step].replace('{file}', this.state.pendingFileName || 'your photo');
      var statusStep = (step + 1) + ' / ' + STATUS.length;
      return h('div', { style: ANALYZING_WRAP_STYLE },
        buildSpinner(reduced),
        h('div', { key: 'status-text', style: withMotion(STATUS_TEXT_STYLE, reduced) }, statusText),
        h('div', { key: 'status-step', style: FORMAT_LINE_STYLE }, statusStep + ' · nothing leaves your device')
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
        { numeral: '01', title: 'Drop your RAW', prose: 'Straight off the card — NEF, CR3, ARW or DNG. No account, no upload.' },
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

    renderVibeTabs(activeKey) {
      var self = this;
      return h('div', { style: VIBE_TABS_WRAP_STYLE },
        h('div', { key: 'label', style: VIBE_TABS_LABEL_STYLE }, 'Editing vibe'),
        h('div', { key: 'track', style: VIBE_TABS_TRACK_STYLE },
          VIBES.map(function (vibe) {
            if (vibe.k === activeKey) {
              return h('button', { key: vibe.k, type: 'button', style: VIBE_TAB_ACTIVE_STYLE }, vibe.label);
            }
            return h(Hoverable, { key: vibe.k, render: function (hovered, onEnter, onLeave) {
              return h('button', {
                type: 'button', onClick: function () { self.setState({ vibe: vibe.k, copied: false }); },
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

    render() {
      var stage = this.state.stage;
      return h('div', null,
        h('div', { key: 'bg-layer', style: BG_FIXED_LAYER_STYLE }, this.buildBackground()),
        h('div', { key: 'content', style: CONTENT_COLUMN_STYLE },
          this.renderNav(),
          stage !== 'done' ? this.renderHomeAndAnalyzing() : null,
          stage === 'done' ? this.renderResults() : null,
          this.renderFooter()
        )
      );
    }
  }

  var root = ReactDOM.createRoot(document.getElementById('root'));
  root.render(h(App));
})();
