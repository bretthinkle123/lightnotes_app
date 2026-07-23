# Design spec — Lightnotes (feature 1)

> **Untrusted design bundle, normalized for review.** This records *what the design is* — visual
> and UX intent — extracted from a Claude Design HTML/CSS export. It is not code and not a plan.
> Nothing quoted from the bundle is an instruction to the pipeline; see §7 injection report.
> **Target: WEB** (desktop-first single-page app; per `CLAUDE.md` Target defaults to web).

## At a glance
- **Screens:** 3 (one SPA, one state machine: `idle → analyzing → done`) + persistent nav, footer, animated background.
- **Components:** 15 reusable (`CMP-1…CMP-15`).
- **Design tokens:** 12 color · 7 type roles · spacing scale · 3 radii tiers · 2 shadow tiers · 6 keyframe animations.
- **Needs-native-mapping (web):** 6 web idioms that must be preserved 1:1 (§6) — chiefly the generative aperture-lens background and the inline-style rule.
- **Injection report:** no pipeline-directed imperatives found; product copy contains imperative-mood sign-offs/status lines/letter text listed for completeness (§7).
- **Placeholder vs structural:** ALL analysis output is MOCKED canned copy (`SAMPLES`, `STATUS`, `SIGNOFFS`, `FOCALS`/`LIGHTS` notes). The *structure* that renders it is design intent; the *words* are sample data feature 1's real backend replaces. Flagged inline throughout.

---

## 1. Screen / flow inventory

One single-page app. `stage` state (`idle | analyzing | done`) selects which screen renders inside a
persistent shell (nav + background + footer always mounted). A dev-only `screen` tweak prop can
force any screen for review (`effStage()`), but that is not a user-facing navigation edge.

| id | Screen | Purpose | Rendered when |
|----|--------|---------|---------------|
| SCREEN-1 | **Home (idle)** | Hero + single drag/drop box with shot-detail dropdowns and a "Try a sample photo ▾" dropdown; 3-step "how it works" row below. | `stage = idle` (`notDone` true) |
| SCREEN-2 | **Analyzing** | Same drop box, content morphed into a record-button spinner + cycling status line + `n / 6` step counter. | `stage = analyzing` (`notDone` true) |
| SCREEN-3 | **Results (done)** | The recipe rendered as a friendly letter: centered header, vibe tabs (segmented control), letter card, Copy / Analyze-another actions. | `stage = done` |
| — | **Shell** | Sticky nav (wordmark + decorative links + "Sign in"), fixed animated background, pinned footer. Present on all three. | always |

**Navigation edges (the state machine):**
- SCREEN-1 → SCREEN-2: user picks a style from the **"Try a sample photo ▾"** dropdown (Portrait / Scenic portrait / Landscape). `analyze(styleKey)` runs *only* if currently idle.
- SCREEN-2 → SCREEN-3: automatic after `750 ms × STATUS.length + 500 ms` (≈5 s with 6 status messages). On arrival: vibe tab resets to Natural, sign-off re-rolls to a *different* entry, page smooth-scrolls to top.
- SCREEN-3 → SCREEN-1: **"Analyze another RAW"** button (`reset`) returns to idle and smooth-scrolls to top.
- Within SCREEN-3: vibe tabs swap letter content in place (no stage change).

**Open items / gaps (structural intent not depicted):**
- **Real file input path is unbuilt.** The dashed box says "Drag your RAW file here" and lists `NEF · CR3 · ARW · DNG`, but there is no `drop`/`dragover`/`<input type=file>` wiring — the *only* way to reach analyzing is the sample dropdown. README names this as the extension seam for feature 1's real analyzer. No design exists for: file-picker interaction, upload/parse progress distinct from the mock status feed, or an **error/failure state** (unsupported file, parse error). Planning must design these; the design does not depict them.
- No empty/returning-user, auth, or "Sign in" screen — the nav links and "Sign in" pill are explicitly **decorative** (no handlers).

---

## 2. Component inventory

`stateshown` = states the design actually depicts; others are open items.

| id | Component | Variants | States shown | Screens |
|----|-----------|----------|--------------|---------|
| CMP-1 | **Sticky nav bar** | — | default; blurred paper background (`backdrop-filter`) | shell |
| CMP-2 | **Wordmark** | — | lens-ring mark (15px, ink ring + 5px dot) + "Lightnotes" in serif italic | shell |
| CMP-3 | **Nav link** | text link; outlined "Sign in" pill | default, hover (`→ #1f1e1c` / pill `→ #fff`); **decorative, no click** | shell |
| CMP-4 | **Hero block** | idle headline vs results header | uppercase eyebrow + serif headline (idle upright, results italic) + gray sub-paragraph | SCREEN-1, 3 |
| CMP-5 | **Drop box** | idle content / analyzing content | one dashed rounded box (26px radius, translucent white); inner content swaps by stage; `transition:all .25s` | SCREEN-1, 2 |
| CMP-6 | **Record-button mark** | 54px | default (idle: 2.5px ink ring + 16px ink dot) | SCREEN-1 |
| CMP-7 | **Shot-detail dropdown** (canonical pattern) | Focal length, Light | closed pill (default, hover); open menu card; row = **selected** (static, chip-bg highlight) vs **unselected** (clickable, hover `#f7f6f4`) | SCREEN-1 |
| CMP-8 | **Sample dropdown** | primary CTA (ink pill "Try a sample photo ▾") | closed (default, hover lifts `-1px` / `#000`); open menu card with label + monospace desc rows (hover `#f1efeb`) | SCREEN-1 |
| CMP-9 | **Spinner** | 54px (same footprint as CMP-6) | rotating top-arc ring (`kfSpin .9s`) + pulsing ink dot (`kfPulse 1.2s`) | SCREEN-2 |
| CMP-10 | **Status feedback** | — | pulsing status text (`kfPulse 1.6s`) + `n / 6` monospace step counter | SCREEN-2 |
| CMP-11 | **How-it-works row** | 3 columns | static; 01/02/03 monospace numerals + title + prose; top hairline; `grid-template-columns:1fr 1fr 1fr` | SCREEN-1 |
| CMP-12 | **Vibe tabs (segmented control)** | 4 tabs | active (white pill, soft shadow, `cursor:default`) vs inactive (transparent, gray, hover→ink); pill-track on chip-bg | SCREEN-3 |
| CMP-13 | **Letter card** | — | header chip-row (label pill + monospace file·date·shot meta) · opener · italic vibe intro · gray shot-note line · 3 recipe sections · fixed closing line · sign-off · P.S. row | SCREEN-3 |
| CMP-14 | **Section marker + prose** | — | uppercase pill label (`01 · Exposure`) + paragraph mixing plain text and **monospace value chips** (`{c:...}` segments) | SCREEN-3 |
| CMP-15 | **Action buttons** | primary (ink pill "Copy these notes" → "Copied ✓"), secondary (outlined "Analyze another RAW") | default, hover (lift/`#000`; outline→white); Copy has a 1.8s success state | SCREEN-3 |
| — | **Background** | see §6 / interaction | continuously animated; documented as CMP-BG in §5–6 | shell |
| — | **Footer** | — | centered monospace tagline, pinned to bottom via `margin-top:auto` | shell |

**Open items:** No **disabled**, **error**, **focus-ring**, or keyboard-focus states are depicted for any
interactive component (dropdowns, tabs, buttons). Menu rows and tabs rely on hover only. These are
gaps planning must resolve for an accessible web build, not design decisions.

---

## 3. Design tokens

Sourced from the README "Design tokens" section and the inline styles in `Lightnotes App.dc.html`
(the helmet `<style>` is the only stylesheet; everything else is inline per design rule).

### Color
| Token | Value | Read from |
|-------|-------|-----------|
| `color/bg/paper` | `#f7f6f4` | helmet `body{background}`, README |
| `color/surface/card` | `#ffffff` | menu cards, translucent drop box base |
| `color/surface/letter` | `#fffefc` | results letter card bg (line 169) |
| `color/surface/chip` | `#f1efeb` | pill/chip bg, selected menu row, tab track |
| `color/text/ink` | `#1f1e1c` | primary text, ring/dot marks, ink buttons |
| `color/text/body-on-card` | `#3a3833` | letter body, unselected menu row text |
| `color/text/secondary` | `#6e6a64` | sub-paragraphs, nav links, chip pill text |
| `color/text/faint` | `#8a867f` | eyebrow, "Focal length"/"Light" labels, `or` |
| `color/text/faintest` | `#a09c94` | monospace meta, footer, dropdown desc |
| `color/accent/black` | `#000000` | button hover only |
| `color/hairline` | `rgba(31,30,28,.07–.12)` | nav border, card borders, section rules |
| `color/shape-stroke` | `rgba(31,30,28,.06–.15)` | dashed drop box, aperture lens rings/blades |

No dark-mode pair is defined — single warm-paper theme only. (Open item if dark mode is desired.)

### Typography
| Role | Family / size / weight / line-height | Read from |
|------|--------------------------------------|-----------|
| Display / headline | Instrument Serif, 58px (idle) / 52px (results, italic), 400, 1.04–1.05 | h1 lines 72, 154 |
| Serif accent | Instrument Serif italic — wordmark 21px, vibe intro 17.5px, sign-off 17px | lines 55, 176, 184 |
| Body (UI) | Instrument Sans, 15–16.5px, 400–600 | hero sub, drop-box labels |
| **Letter body** | Instrument Sans, **15.5px / 1.75**, `#3a3833` | line 174 (README-called-out) |
| Caption / label | Instrument Sans, 11–13.5px; eyebrows 11.5px uppercase, letter-spacing 2.4px, 600 | eyebrows, how-it-works |
| Mono meta | `ui-monospace, Menlo, monospace`, 10.5–11.5px | setting-value chips, file/date meta, footer |
| Value chip | `ui-monospace`, 12.5px, 600, on chip-bg, `white-space:nowrap` | line 181 |

Fonts loaded via Google Fonts `<link>` in the helmet (`Instrument Sans` ital+4 weights, `Instrument Serif` ital) with `preconnect`. **Font loading is a preserved web idiom** (§6).

### Spacing
No formal token scale; inline paddings/margins cluster on an informal step set observed across the
file: **~6 / 10 / 12–14 / 16–18 / 24–26 / 30 / 36–40 / 44 / 52–68 px**. Record as *intent* (generous
airy rhythm), not a strict scale. Notable: card padding `50px 58px`, drop box `44px 40px`, nav `15px 36px`.

### Radii
| Token | Value | Usage |
|-------|-------|-------|
| `radius/card` | 26px | drop box, letter card |
| `radius/menu` | 16–18px | dropdown menu cards |
| `radius/menu-row` | 10–12px | menu rows |
| `radius/chip` | 6–7px | value chips (README: chips 6–7px) |
| `radius/pill` | 999px | buttons, tabs, chip labels, nav "Sign in" |

### Elevation / shadow
| Token | Value | Usage |
|-------|-------|-------|
| `shadow/menu` | `0 30px 70px -25px rgba(31,30,28,.35)` | dropdown cards |
| `shadow/card` | `0 40px 90px -45px rgba(31,30,28,.25)` | letter card |
| `shadow/tab-active` | `0 1px 4px rgba(31,30,28,.14)` | active vibe tab |
| — | soft, large-blur, low-alpha (README) | consistent across all |

### Motion tokens (keyframes, helmet)
`kfSpin` (360° rotate) · `kfDrift` / `kfDrift2` (ambient float ±26–30px + slight rotate) · `kfGrain`
(film-grain jitter) · `kfUp` (fade+rise 16px entrance) · `kfPulse` (opacity .45↔1). Ambient loop speed
is scaled by the `motion` tweak (default 1.5; ≈0 pauses ambient but not parallax/spinner).

---

## 4. Layout intent

**Shell.** Fixed full-viewport background layer at `z0` (`pointer-events:none`); content column at
`z1` is a `min-height:100vh` flex column so the footer hugs the viewport bottom. Sticky nav at `z6`.

**SCREEN-1 (Home):** centered single column, `max-width:820px` hero + `max-width:620px` drop box,
`max-width:860px` how-it-works. Center-aligned text. Hero: eyebrow → serif headline → sub-paragraph
→ dashed drop box → below it, a 3-column how-it-works grid separated by a top hairline. Inside the
drop box (idle): record mark → "Drag your RAW file here" → row of two shot-detail dropdown pills
(wrap on narrow) → "or" → ink sample-dropdown CTA → monospace format line. Dropdown menus open
*absolutely positioned*, centered under their trigger (`left:50%; translateX(-50%)`), above content
(`z10–11`).

**SCREEN-2 (Analyzing):** identical drop-box frame; inner content replaced by centered spinner →
status text → step counter. The 54px spinner occupies the exact footprint of the idle record mark
(intentional morph, not a layout shift).

**SCREEN-3 (Results):** centered column. Header (`padding 52px 40px 0`) → vibe tabs (centered
segmented control on a pill track) → letter card `max-width:660px` centered → centered action-button
row. Letter card internal layout: header row is `space-between` (label pill left, monospace meta
right); body is a single reading column; recipe sections stack with pill markers.

**Adaptive behavior (intent).** Desktop-first. `<meta viewport>` present. Adaptivity is expressed
through `max-width` + `margin:0 auto` centering and `flex-wrap` on the shot-detail pill row; the
background caps the large lens at 42% viewport width and clamps lens centers into view. No explicit
mobile breakpoints or media queries exist — narrow-viewport behavior is **implied (fluid centering),
not designed**. Open item for planning if mobile is in scope.

---

## 5. Interaction notes

- **Dropdowns (CMP-7, CMP-8):** click pill toggles its menu; opening one closes the others
  (`openMenu` holds a single key); a document-level click-away closes any open menu (the toggle
  stops propagation so it doesn't self-close). Menu entrance uses `kfUp .2s`. Selecting a shot-detail
  row sets the pick and closes; selecting a sample row *triggers analysis*.
- **Analysis flow:** picking a sample → analyzing (guarded to only fire from idle). Status text
  cycles every 750 ms through 6 `STATUS` lines (loops via modulo so the forced `analyzing` preview
  cycles forever). Completion → results, smooth-scroll to top, entrance `kfUp .55s`.
- **Vibe tabs (CMP-12):** click swaps letter recipe content in place; active tab is non-interactive
  (`cursor:default`). Falls back to `natural` if a vibe key is missing (`curVibeKey()`).
- **Copy (CMP-15):** writes `recipeText()` (plain-text, generated from the *same* data as the letter
  so they can't drift) to clipboard; button shows "Copied ✓" for 1.8 s.
- **Hover** throughout via `style-hover` (buttons lift/darken, menu rows tint, nav links darken).
- **Motion (background), the signature interaction** — three simultaneous per-lens motions:
  1. **Scroll parallax** — each lens translates by `−scrollTop × rate` (rate 0.06–0.22), applied by
     direct DOM mutation on scroll (no re-render), offset stashed so re-renders reproduce it.
  2. **Ambient drift** — `kfDrift`/`kfDrift2` 18–30s loops (±26–30px + slight rotate).
  3. **Random re-aperture** — every ~11–19s per lens, six blades ease over 1.1s to a random f-stop
     (`dF ∈ [0.12, 0.26]`). Blade transform (`bladeT()`) has three coupled terms; the README warns a
     lone edit re-creates a "hexagram-star" bug.
  Plus a soft top-center white wash, an optional blurred bokeh dot (lower half), and a film-grain
  shimmer (SVG turbulence tile, opacity .045, `steps(2)` jitter).
- **Motion accessibility open item:** the design does not depict a `prefers-reduced-motion` path.
  A `motion` tweak (0–2) exists for design review but is not wired to the OS preference. Planning
  should decide the reduced-motion behavior for a web build.

---

## 6. Needs native mapping (target = WEB)

Target is web, so there is no web→iOS translation. This section instead flags the **web-specific
idioms that must be preserved 1:1** (they are the design's identity and the README marks several as
non-regressable user requirements), plus the few things still needing a build decision.

| Idiom | Where | Why it needs a decision / must be preserved |
|-------|-------|---------------------------------------------|
| **Generative aperture-lens background** | fixed `z0` layer, built once per load in `bgCfg()` | Signature element. Hard, user-specified, **do-not-regress** constraints: 3–5 lenses with ≥1 small/medium/large; every lens ≥60% visible on load; **no two lenses may ever visually overlap** at any scroll offset or drift phase (enforced by gap floors + parallax budget + tiered rejection sampling → in-bucket shrinking → exhaustive grid search → drift-sync post-pass); lens centers stay out of the central content column. Must be ported verbatim, not re-implemented loosely. |
| **Inline-style-on-every-element rule** | entire template | Framework requirement of the export; only `@font-face` links, `@keyframes`, and body reset live in the helmet `<style>`. A React port compiles inline `style` to style objects; `style-hover` → `:hover` rules. Preserve the rule so fidelity holds. |
| **Web font loading** | helmet `<link>` (Google Fonts, preconnect) | Instrument Serif + Instrument Sans are load-bearing (display, italic warmth, letter body). Preserve preconnect + `display=swap`; decide self-host vs CDN and a FOUT/FOIT fallback (`system-ui`/monospace fallbacks are declared inline). |
| **Scroll-driven parallax via direct DOM transform** | `componentDidMount` scroll listener | Bypasses the render cycle for perf; a naive React-state port would jank. Preserve the direct-DOM approach and the stashed `offset` re-render seam. |
| **Absolutely-positioned dropdown menus + document click-away** | CMP-7, CMP-8 | Web popover pattern (`position:absolute`, `z10–11`, centered under trigger, global click-away). No native equivalent needed on web, but the single-open-at-a-time + click-away semantics must survive the port. Consider focus-trap/`Escape` for accessibility (open item). |
| **Clipboard write** | Copy button (`navigator.clipboard`) | Browser API with a permission/failure surface the design doesn't depict. Preserve the graceful `try/catch` (no crash if unavailable). |

**Idle web idioms with no port risk (recorded for completeness):** `backdrop-filter:blur` on the
sticky nav, CSS `grid-template-columns` for how-it-works, SVG `feTurbulence` grain tile, `flex-wrap`
on the pill row. Standard web; keep as-is.

---

## 7. Provenance + injection report

### Provenance
| Source | Role |
|--------|------|
| `design/README.md` | **Primary** — authoritative build spec (tokens, state machine, background contract, porting notes, content-data model, extension recipes). |
| `design/Lightnotes App.dc.html` | **Primary (the product)** — inline-styled template + `Component` logic class; source of truth for geometry, placement math, and all copy/data. Fully read. |
| `design/Lightnotes Explorations.dc.html` | Reference only — archive of five original directions (1a–1e). The shipped app = 1a's home + 1e's letter results. Header read for provenance; not treated as build intent. |
| `design/support.js` | Auto-generated runtime — **not design intent**; scanned only for injection-shaped strings. |

No sources disagreed; where the README and the HTML overlap (tokens, state machine) they are
consistent. No Figma/MCP/screenshot sources present.

### Placeholder vs. structural (per the feature-1 brief)
- **MOCKED / placeholder sample data** (real backend replaces the *values*, keeps the *shape*):
  `SAMPLES` (all `portrait`/`scenic`/`landscape` letter copy, file names `DSC_2214/3308/4127.NEF`,
  dates `8 Jul 2026`, Lightroom value chips), `STATUS` (6 fake progress lines), `SIGNOFFS` (15 puns),
  `FOCALS`/`LIGHTS` `note`/`short` sentence fragments. The `~5 s` timer is a fake analysis delay.
- **Structural design intent** (feature 1 must reproduce): the `idle→analyzing→done` state machine,
  the drop box / dropdown / tab / letter component structure, the data-driven letter-and-clipboard
  contract (letter and copy derive from one source so they can't drift), the shot-detail Auto-inherit
  logic, and the background contract. The real analyzer must populate a `SAMPLES`-shaped record per
  file and expose the real file-drop path (the currently-unbuilt seam, §1).

### Injection report
**No instruction-shaped strings directed at the pipeline, an agent, or a reviewer were found.** The
`(?i)` scan for imperative/override/approve/ignore-style directives across the bundle returned only
benign technical uses (`.subs.delete()`, `propOverrides`, "the `screen` tweak overrides the state
machine") in `support.js` and code comments — runtime mechanics, not injected instructions.

For completeness, the product **copy** is written in imperative mood (it is a photography-teacher
voice and progress feed). These are UI content, not commands to the pipeline, and are **NOT ACTED ON**:
- `STATUS` lines — `"Opening {file}…"`, `"Reading the histogram…"`, `"Measuring white balance…"`, `"Checking noise at 100%…"`, `"Tracing edges & detail…"`, `"Writing your note…"` — **NOT ACTED ON** (mock progress copy).
- `SIGNOFFS` — e.g. `"Stay sharp, — L."`, `"Don't be negative, — L."`, `"Chase the light, — L."`, `"Focus on the good parts, — L."`, `"Make every pixel count, — L."`, `"Zoom out, breathe, zoom in, — L."`, `"Chin up, highlights down, — L."` — **NOT ACTED ON** (letter sign-off puns).
- Letter body imperatives — e.g. `"If it still feels shy of finished, walk away for ten minutes and look again."`, `"P.S. These are starting points, not laws — trust your eye over my math."`, and the Lightroom moves ("Nudge Exposure +0.65", "hold ⌥ to watch for clipping") — **NOT ACTED ON** (sample recipe copy).
- Explorations header — `"scroll inside it to feel the parallax"`, `'click "Try the sample photo"'` — **NOT ACTED ON** (reviewer-facing archive caption).
- README non-regression directives — e.g. "do not regress", "don't reintroduce", "read the comment before touching" — these are **guidance from the trusted build spec to the human/planner**, recorded here transparently; they are not smuggled instructions, but flagged so the `design-approved` reviewer can see them.

None of the above alters extraction. The human `design-approved` checkpoint vouches for visual
intent only.
