# Lightnotes — build spec & handoff notes
RAW photo in → human-readable Lightroom editing recipe out. Desktop web, soft consumer
tone, white/gray palette, animated camera-lens background. Analysis is **mocked** (canned
advice for a sample NEF); no file parsing exists yet.
## Files
- `Lightnotes App.dc.html` — **the product.** Single-page app: template (inline-styled
   HTML with `{{ hole }}` bindings) + a `Component` logic class in the trailing script.
   Both are heavily commented; the comments are the source of truth for geometry and
   placement math.
- `Lightnotes Explorations.dc.html` — archive of the five original design directions
   (1a–1e). The app is 1a's home + 1e's letter results. Keep for reference; don't edit.
- `support.js` — runtime; auto-generated, never edit.
## Design tokens
- Paper `#f7f6f4` · card `#ffffff` / letter `#fffefc` · ink `#1f1e1c` · body-on-card `#3a3833`
- Secondary `#6e6a64` · faint `#8a867f` · faintest `#a09c94` · chip bg `#f1efeb`
- Hairlines `rgba(31,30,28,.07–.12)` · shape strokes `rgba(31,30,28, .06–.15)`
- Radii: cards/boxes 26px, chips 6–7px, pills 999px. Shadows: soft, large-blur, low-alpha.
- Type: **Instrument Serif** (display; italics for warmth) + **Instrument Sans**
   (UI + letter body 15.5px/1.75) + `ui-monospace` (setting values, meta, footer).
- Styling is **inline on every element** (framework requirement). Only `@font-face`
   links, `@keyframes`, and body reset live in the helmet `<style>`.
## Screens / state machine
`stage`: `idle` → (pick a style from the "Try a sample photo ▾" dropdown) → `analyzing`
→ (~5 s, 6 status messages at 750 ms) → `done`. "Analyze another RAW" resets to `idle`.
UI state (logic class): `stage` (screen) · `sampleKey` (dropdown pick; null → `sample`
tweak → landscape) · `focalKey`/`lightKey` (`'auto'` = inherit from sample) · `vibe`
(results tab) · `openMenu` (which home dropdown is open — `null | 'sample' | 'focal' |
'light'`, one at a time) · `step`/`copied`/`signIdx` (feedback bits).
- **Home (idle):** sticky nav · eyebrow · serif headline · sub · ONE dashed drop box
   (record-button mark 54px, shot-detail dropdowns — Focal length + Light, both
   defaulting to "Auto · from photo" — then the "Try a sample photo ▾" dropdown —
   Portrait / Scenic portrait / Landscape — formats line) · 3-step "how it works" row.
   Picking a style runs the mock analysis; opening one dropdown closes the others;
   document click-away closes all.
- **Analyzing:** the same box swaps its content to a spinner (pulsing dot + rotating
   arc, same 54px footprint) + cycling `STATUS` line + step counter `n / 6`.
- **Results (done):** centered header ("A note about your photo.", per-sample sub-line)
   + vibe tabs (segmented control: Natural / High contrast / Cinematic / Film · vintage)
   + letter card: chip header row, style opener, italic vibe intro, three sections
      (01 Exposure / 02 Color / 03 Detail) as uppercase pills with prose paragraphs and
      monospace value chips, shuffled sign-off, P.S. row, then Copy / Analyze-another.
      ALL letter content is data-driven from `SAMPLES[style].vibes[vibe]`; `recipeText()`
      (clipboard) is generated from the same data, so letter and copy cannot drift. The
      header chip row shows file · date · resolved focal/light; a shot-notes line (built
      from FOCALS/LIGHTS notes) follows the vibe intro.
## Animated background (the signature element)
Fixed full-viewport layer behind content, `pointer-events:none`. Regenerated **once per
page load** in `bgCfg()`. Hard requirements (user-specified, do not regress):
1. **3–5 aperture lenses** per load, always ≥1 small [100–180px], ≥1 medium [220–340px],
   ≥1 large [400–560px, capped at 42% viewport width].
2. Every lens **≥60% visible** in the initial viewport.
3. **No two lenses may ever visually overlap** — including scroll parallax differential
   and drift phase. Enforced by: gap floors 80–90px (> worst relative drift ~71px) +
   parallax budget `|Δrate| × 700`, tiered rejection sampling → in-bucket shrinking →
   exhaustive grid search → drift-sync post-pass (tight pairs share keyframe/duration/
   delay/rate → zero relative motion).
4. Lens centers stay out of the central content column.
Motion on each lens: scroll **parallax** (rate 0.06–0.22, direct DOM transform),
**ambient drift** (kfDrift/kfDrift2, 18–30 s loops), and **random re-aperture** every
~11–19 s per lens (blades ease 1.1 s to a random f-stop, dF ∈ [0.12, 0.26]).
Blade geometry lives in `bladeT()` — its three transform terms are coupled; read the
comment before touching (prevents the hexagram-star regression).
Extras: soft white wash top-center, optional 300px blurred bokeh dot, film-grain
shimmer (SVG turbulence tile, opacity .045, steps(2) jitter). A former shutter-click
animation was removed on request — don't reintroduce.
## Tweaks (data-props on the dc script tag)
- `screen`: `interactive` (default) | `home` | `analyzing` | `results` — design-review
   override of the state machine (`effStage()`); `analyzing` loops its status feed.
- `sample`: `portrait` | `scenic` | `landscape` (default `landscape`) — which sample the
   forced screens preview before the user has picked one in the UI.
- `motion`: 0–2 (default 1.5) — multiplies ambient animation speed; ≈0 pauses loops
   (parallax and the analyzing spinner stay active).
- `grain`: boolean (default true) — film-grain overlay.
## Content data
- `SAMPLES` (logic class) — one entry per photo style (`portrait` / `scenic` /
   `landscape`): dropdown label + desc, file name/date, header note, letter opener, and
   `vibes.{natural|contrast|cinematic|film}`, each holding an italic intro + three
   sections. Section paragraphs are segment arrays mixing plain strings and
   `{c:'chip'}` Lightroom values — spacing lives INSIDE the strings. Add a style or a
   vibe by adding data; dropdown, tabs, letter and clipboard all pick it up.
- `VIBES` — tab order/labels; keys must match every `SAMPLES.*.vibes`.
- `FOCALS` / `LIGHTS` — shot-detail dropdowns; the 'auto' rows inherit the sample's
   `focal`/`light` fields. Concrete rows carry a `note` sentence for the letter's
   shot-notes line (FOCALS notes start capitalized, LIGHTS notes lowercase — the two
   are joined into one sentence), and LIGHTS a `short` form for the header chip.
- `STATUS` (6 entries) — analyzing feedback; `{file}` is swapped for the sample's file
   name; total analyze time = 750 ms × length + 500 ms.
- `SIGNOFFS` (15 entries, photography puns) — letter sign-off; random per load, re-rolled
   to a *different* entry after each analysis; entries end with `, — L.` (or `? — L.`).
## Extension recipes (exact steps)
Everything user-facing derives from data objects at the top of the logic class; most
additions are data-only.
**Add a focal-length option** — one row in `FOCALS`:
`{ k: '105', label: '105 mm', note: 'At 105 mm …' }`. `note` is a capitalized sentence
fragment with no trailing period (it opens the shot-notes sentence). Dropdown row,
pill label, header chip and letter line all appear automatically.
**Add a light condition** — one row in `LIGHTS`:
`{ k: 'mixed', label: 'Mixed light', short: 'mixed light', note: 'mixed light …' }`.
`note` starts lowercase (it is joined mid-sentence after the focal note); `short` is
the header-chip form. Everything else is automatic.
**Add an editing-vibe tab** — two coordinated edits:
1. `VIBES`: add `{ k: 'mono', label: 'Black & white' }` (array order = tab order).
2. Add a matching `mono: { intro, sections }` recipe to EVERY `SAMPLES[*].vibes`
   (3 styles today → 3 new recipes). Tab bar, letter and clipboard derive from it.
   Missing keys fall back to `natural` (`curVibeKey()`), so a partial rollout won't
   crash — but ship all styles so the tab is honest.
**Add a photo style (sample)** — one `SAMPLES` entry with ALL fields: `label`, `desc`
(dropdown row), `file`, `date` (header chips + status line), `focal`, `light` (what
'Auto' resolves to — keys MUST exist in FOCALS/LIGHTS), `headerNote`, `opener`, and a
full `vibes` object (one recipe per `VIBES` key). Then add the key to the `sample`
tweak's `options` in the data-props JSON so forced-screen previews can select it.
**Add a new home dropdown** — clone the canonical pattern (see the SHOT DETAILS
comment in the template; the focal dropdown is the reference): a new `openMenu` key, a
state field for the pick, an options bank, rows + label in `renderVals()`, and the
button / sc-if / sc-for markup. Rows carry `sel`/`unsel` booleans because templates
cannot compute conditionals — each row is written twice, one sc-if branch per state.
**Section paragraphs** (`sections[].segs`) are arrays mixing plain strings and
`{c:'chip'}` Lightroom values; ALL spacing lives inside the strings, so keep
leading/trailing spaces when editing. Labels follow `'01 · Exposure'` form —
`recipeText()` derives the clipboard heading from them.
**Other safe extension points**
- Real file handling: wire `drop`/`dragover` + `<input type="file">` on the drop box →
   route to a real analyzer and populate a `SAMPLES`-shaped record per file.
- New screens: add a stage value, a boolean in `renderVals()`, and an `<sc-if>` block.
- More background shapes: add a builder next to `iris()`/`dot()` and register it through
   `layer()` so parallax applies; respect the bgCfg contract if it's a large shape.
## Porting notes — template runtime semantics (rebuild 1:1 in any stack)
The `.dc.html` format is one HTML file holding (a) a **template** between
`<x-dc>…</x-dc>` and (b) a **logic class** in the trailing `<script type="text/x-dc">`.
`support.js` binds them like a React class component whose `render()` is the template.
To port faithfully:
- `{{ name }}` — value lookup from the object returned by `renderVals()` (re-called on
   every render). Dotted paths allowed (`op.label`); **no expressions** — all computation
   lives in `renderVals()`. In JSX: inline the same value.
- `<sc-if value="{{ b }}">…</sc-if>` — conditional render → `b && (…)`.
- `<sc-for list="{{ arr }}" as="x">…</sc-for>` — list render → `arr.map(x => …)`;
   `$index` available in scope.
- `hint-*` attributes — streaming-preview placeholders only, **zero runtime behavior**;
   drop them when porting.
- `style="…"` — inline styles (compiled to React style objects). `style-hover="…"` —
   extra declarations applied on `:hover`; port as CSS `:hover` rules or hover state.
- `onClick="{{ fn }}"` — event handler from `renderVals()`. `class` ≙ `className`.
- `<helmet>` — document `<head>` content: the font `<link>`s and the only stylesheet
   allowed (`@keyframes`, body/anchor/button resets). Everything else is inline by rule.
- Logic class — standard React class-component semantics: `this.state` / `setState` /
   `this.props` / `componentDidMount` / `componentWillUnmount`; `renderVals()` replaces
   `render()` and returns the template's inputs (values, arrays, handlers, and the two
   prebuilt animated elements `bg` / `spinner`).
- `data-props` JSON (HTML-escaped, on the script tag) — design-time tweak props read as
   `this.props.*` with fallbacks in code (`effStage()`, `renderVals()`). In a port these
   become ordinary props/flags; `screen` is a dev-only preview override, safe to omit.
So a React port is mechanical: template → one component's JSX, `sc-if` → `&&`,
`sc-for` → `.map()`, holes → `renderVals()` values; the logic class (state machine,
data banks, background geometry) copies verbatim.
## Known quirk
If the page ever renders as raw text with visible `{{ … }}` braces and no background,
the runtime script (`support.js`) stalled while loading — refresh the page. It is a
network hiccup, not an app bug.
