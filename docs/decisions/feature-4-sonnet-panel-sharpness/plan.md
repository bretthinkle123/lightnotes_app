---
feature: feature-4-sonnet-panel-sharpness
branch: feature-4-sonnet-panel-sharpness
brief: docs/feature-briefs/analyzing-status-panel.md
test_strategy: pyramid
criteria_total: 31
delegated_criteria: [AC31]
# design_authoritative: false — .pipeline/design-spec.md was read as REFERENCE ONLY this
# run. There is no .pipeline/design-approved marker, and the operator brief deliberately
# deviates from the design's SCREEN-2 intent (CMP-10's cycling status feed + n/6 counter)
# by replacing it with a static panel. See "Design authority for this run" below.
design_authoritative: false
repomix_pack_sha256: n/a (no .pipeline/repomix-pack.xml for this run)
---

# Plan — feature-4-sonnet-panel-sharpness

## Summary

Three independent changes, one run, from `docs/feature-briefs/analyzing-status-panel.md`
(operator-written, operator-audited against commit `1618183`; every symbol it cites was
re-verified **by name** against the working tree while writing this plan — see **Brief
verification** for the two places it is wrong).

**Part 1** swaps the Claude model `claude-opus-4-8` → `claude-sonnet-5` and — the only part
that is not a string change — sets the thinking posture **explicitly** to
`{"type": "disabled"}`. On Opus 4.8, omitting `thinking` meant *no* thinking; on Sonnet 5,
omitting it runs *adaptive* thinking, so today's behaviour survives the swap only if the
code says so out loud. **Part 2** replaces the looping six-string status ticker with one
static, honest panel (headline + the four metric families the backend really computes),
keeps the 750 ms interval alive purely as the completion backstop feature-3 shipped it for,
and folds in the deferred sign-out session-reset parity fix (`docs/finding-ledger.md` row
25) because it collides head-on with the `pendingFileName` decision. **Part 3** measures
sharpness and highlight/shadow clipping on **full-resolution** pixels instead of the 1024 px
downscale that destroys exactly the signal both metrics depend on — under a sampling scheme
whose peak memory is a **constant, independent of source image size**, because the naive
version of this change is a self-inflicted denial of service on a route any signed-in user
can reach.

The core approach, chosen over the obvious alternatives: **Part 3 does not move the existing
metric pass to full resolution.** It adds a second, separately-bounded pass (fixed-size tiles
for sharpness, chunked row bands for the clipping census) that runs inside `decode_image`
before the full-res array is discarded, and carries its three numbers forward on
`DecodedImage` rather than changing `compute_metrics`' required signature — a 19-test-call-site
blast radius the brief asks planning to weigh, weighed below.

---

## Design authority for this run — recorded, not silent

`.pipeline/design-spec.md` was read **as reference only**. There is **no
`.pipeline/design-approved` marker**, so the design is *not* authoritative this run, and the
operator has directed a change the design contradicts. Recorded explicitly rather than left
to be noticed:

- The design specifies **CMP-10 "Status feedback" — pulsing status text (`kfPulse 1.6s`) +
  an `n / 6` monospace step counter** on SCREEN-2, cycling every 750 ms through six `STATUS`
  lines (design-spec §3/§5/§6). Part 2 **replaces that behaviour** at operator direction.
- Mitigating context that makes this narrower than it sounds: the design spec **already marks
  the `STATUS` strings as mock copy** — §7 lists all six verbatim and labels them **"NOT ACTED
  ON (mock progress copy)"**, and §1 says "ALL analysis output is MOCKED canned copy
  (`SAMPLES`, `STATUS`, `SIGNOFFS` …). The *structure* that renders it is design intent; the
  *words* are sample data feature 1's real backend replaces."
- So what changes is the **behaviour** (cycling, the counter) and the **words**. What is
  preserved 1:1 is the **visual language**: the same `ANALYZING_WRAP_STYLE` column, the same
  CMP-9 spinner at the same 54 px footprint, the same `STATUS_TEXT_STYLE` for the headline,
  the same `FORMAT_LINE_STYLE` monospace bottom line, inside the same unchanged CMP-5
  drop-box frame. No new visual primitives, no re-layout of the analyzing box.
- This is the third operator-directed deviation from the design source (feature-3 removed the
  sample dropdown); like that one it belongs in the committed record, not only in a gitignored
  `.pipeline/` file — see the `CLAUDE.md` nit in Part 1.

---

## Brief verification — what checked out, and the two things that did not

Every file/symbol reference in the brief was re-located **by symbol name** (never line
number) against the working tree. Confirmed as written: `MODEL_ID`, the stale thinking
docstring, `output_config={"effort": "medium"}`, `DEFAULT_REQUEST_TIMEOUT_SECONDS = 60.0`,
`rerun.RERUN_TIMEOUT_SECONDS = 30.0`, `MAX_OUTPUT_TOKENS = 8000`, `STATUS` (6 strings),
`this._statusTicker`, `renderAnalyzingBoxContent`, `MIN_ANALYZE_ANIMATION_MS = 1400`, **all
seven `step` sites**, the single `pendingFileName` read, `FORMAT_LINE_STYLE` sharing the
bottom line with the counter, `_downscale` / `TARGET_LONG_EDGE_PX = 1024`,
`MAX_IMAGE_PIXELS = 100_000_000`, `_laplacian`, `sharpness_index`'s five-file footprint,
**exactly two** `compute_metrics` call sites in `app/` (`analyze.py`, `rerun.py`), **16 + 3 =
19** direct call sites in tests, the two `test_static_frontend.py` assertions, and **all six**
`getByText('Opening photo.jpg…')` probes in `e2e/analyze-handoff.spec.js` (lines 81, 118,
146, 150, 171, 175).

The Sonnet 5 API claims were checked against the `claude-api` skill and all hold:
`claude-sonnet-5` is the correct id; omitting `thinking` runs **adaptive**;
`{"type": "disabled"}` is accepted on Sonnet 5 at **any** effort (the effort gate is an
Opus 5 rule, not a Sonnet 5 one); the full `low`/`medium`/`high`/`xhigh`/`max` ladder is
supported; structured outputs via `messages.parse()` are supported; `max_tokens` caps
thinking **and** response together; pricing is $3/$15 with $2/$10 introductory through
2026-08-31; and Sonnet 5 shares Opus 4.7/4.8's tokenizer, so this is not a re-baselining
migration. Also confirmed compatible-by-absence: this codebase passes no sampling parameters
(they 400 on Sonnet 5), no assistant prefill (400), and no `budget_tokens` (removed).

**Two corrections:**

1. **The brief's Part 1 file list is incomplete.** It names `README.md` and
   `system_architecture.md` as the live docs citing the model. A fourth does too:
   **`app/services/README.md`** (the `anthropic_client.py` row — "…`client.messages.parse()`,
   model `claude-opus-4-8`, ~60 s timeout…"). It is a committed directory README, not a
   historical decision record, so it is in scope. AC5 covers all four.
2. **The brief's justification for deleting `pendingFileName` is factually wrong.** It says
   the headline needs no `{file}` interpolation because "the filename is already visible
   elsewhere on the analyzing screen". It is not. During `stage === 'analyzing'` the rendered
   tree is: nav → hero eyebrow/headline/sub → the drop box containing *only*
   `renderAnalyzingBoxContent()` → how-it-works. None carries a filename; the `STATUS[0]`
   line being removed is the **only** place it appears on SCREEN-2 (`result.file` appears on
   SCREEN-3, *after* the analysis). This changes the decision — see **Frontend §3**.

---

## Decision A (Part 1) — thinking posture on Sonnet 5: `thinking={"type": "disabled"}`, set explicitly

**What.** Add a module constant `THINKING_CONFIG = {"type": "disabled"}` in
`app/services/anthropic_client.py` and pass `thinking=THINKING_CONFIG` on the
`messages.parse()` call. Replace the stale Opus rationale in `generate_recipe`'s docstring
("Thinking is intentionally omitted (Opus 4.8 runs without thinking when omitted…)") with the
actual Sonnet 5 behaviour and the reason for the explicit setting.

**Why, over the realistic alternative (adaptive thinking).** Three reasons, descending weight:

1. **The 8000-token cap is shared on Sonnet 5.** `max_tokens` bounds thinking *and* the
   response. The payload here is a `RecipeResponse` carrying **four** complete vibe letters
   (opener + headerNote + 4 × [intro + 3 sections of alternating prose/chip segments]) — the
   largest structured output this app produces. Sharing 8000 tokens with an unbounded
   adaptive budget risks `stop_reason: "max_tokens"` mid-JSON, which under `messages.parse()`
   surfaces as a parse failure: a **500 to the user on a call that was already billed and
   already consumed its daily-cap reservation** (never refunded — AC11). A user-visible
   regression traded for a speculative quality gain.
2. **The 30 s re-run bound is the tighter risk and is not measurable here.** Adaptive thinking
   raises latency; `RERUN_TIMEOUT_SECONDS = 30.0` sits deliberately below the 60 s default.
   The brief's own criterion for the adaptive branch — "a real timed `/analyze` and a real
   timed re-run both complete inside their existing timeouts" — is **unverifiable by this
   pipeline**: CI has no `ANTHROPIC_API_KEY`, so it could only ever be an operator-manual
   claim. The `disabled` branch's criterion is a deterministic kwarg assertion any gate can
   run. Choosing the option whose acceptance criterion is actually checkable is what makes the
   gate mean something.
3. **It preserves a known-good baseline.** Today's production behaviour is *no thinking*.
   `disabled` reproduces it exactly, so latency, token spend, and both timeout budgets keep
   the values they were tuned against. Nothing here needs deeper reasoning — the prompt is 12
   numbers and three enums — and `effort: "medium"` remains available as the quality dial.

**Tradeoff accepted.** Sonnet 5 with thinking off is likely a small step down in letter
quality from Opus 4.8 with thinking off. That is inherent to the tier change the operator
asked for, not to this decision. The reversible path is documented in the docstring and in
O1: raise `MAX_OUTPUT_TOKENS`, re-check both timeouts against real timed calls, then flip one
constant — a one-line change precisely *because* the posture is a named constant rather than
an omission.

**How it works.** `THINKING_CONFIG` sits beside `MODEL_ID` and `MAX_OUTPUT_TOKENS` in the one
module allowed to import `anthropic` (enforced today by `tests/test_budget.py`'s AST
tree-scan, AC37). Every current and future caller inherits it by construction, exactly as
they inherit the budget reservation.

**One hazard this creates, and its guard.** The existing unit tests mock the SDK with
`MagicMock`, which accepts *any* kwarg. If the installed `anthropic==0.112.0`'s
`messages.parse()` did not forward `thinking`, every mocked assertion would still pass while
production `TypeError`d on the first real call. Mitigation: a test that introspects the
**real, unmocked** SDK method signature and asserts `thinking` is accepted — explicit
parameter or absorbed by `**kwargs` (AC2b). Belt-and-braces: the PR description records one
real timed `/analyze` run locally by the operator (not an AC — not machine-checkable here).

---

## Decision B (Part 3) — `sharpness_index`: retire it, all five sites together

**What.** Delete the `sharpness_index` field from `ImageMetrics`, its computation in
`_compute_sharpness`, its fragment of the prompt line in `recipe._build_user_prompt`, and its
four assertion sites in `tests/test_metrics.py`; add a *positive* assertion in
`tests/test_recipe.py` that the token no longer appears in the prompt. `ImageMetrics` goes
13 → 12 fields; the prompt's Sharpness line becomes `- Sharpness: lap_var=…`.

**Why.** Today `sharpness_index = lap_var / max(long_edge_px, 1)`, where `long_edge_px` is
1024 for essentially every upload — a constant divisor doing no work. After Part 3 the
sharpness pass runs on **fixed 512 px tiles**, so the divisor becomes *literally* constant on
every image ≥ 512 px on both edges, and near-constant below. The field would then be a pure
rescale of `lap_var` carrying **zero** information, presented to Claude in a bulleted list as
if it were an independent second measurement. That is the same defect class Part 3 exists to
fix: a number rendered as confident prose that does not mean what its name says.

**Why not "give it a real definition."** Any replacement normalization would be a *second*
invented heuristic in a module whose Q1 deviation note already discloses that the existing
normalization was never reconciled against the photography-editor-guide reference (still
unreachable — no WebFetch/clone access). Adding an unverifiable claim to fix an unverifiable
claim is a net loss of honesty. Retiring removes a claim instead of adding one.

**Why not defer.** The next queued run (`docs/feature-briefs/analysis-accuracy.md`) also
reshapes the metrics→prompt path. Deferring means either shipping a knowingly-meaningless
number for a release, or making two prompt-shape changes where one suffices. The footprint is
five files, all already inside this change's blast radius, and **all five move in one task
(T5)** so the suite can never be half-migrated.

**Tradeoff accepted.** This *is* a prompt-shape change, which Part 3's scope line otherwise
disclaims — so it is called out here, in O2, and in the PR description. Frontend collision
check: the new panel's "Sharpness" label is a **family** label, not a field list, so it is
unaffected either way.

---

## Backend — Part 1, the model swap (`app/services/anthropic_client.py`)

```python
MODEL_ID = "claude-sonnet-5"                 # was "claude-opus-4-8"
MAX_OUTPUT_TOKENS = 8000                     # unchanged — see THINKING_CONFIG
# Thinking posture is set EXPLICITLY, never by omission: on Sonnet 5 an omitted
# `thinking` parameter runs ADAPTIVE thinking (on Opus 4.8 it meant none), and
# MAX_OUTPUT_TOKENS would then have to cover thinking AND the four-vibe letter.
THINKING_CONFIG = {"type": "disabled"}
```

plus `thinking=THINKING_CONFIG` on the one `messages.parse()` call and a rewritten docstring
paragraph. **Everything else is unchanged and verified compatible**: `messages.parse()` with
`output_format=RecipeResponse`, `output_config={"effort": "medium"}`, no sampling parameters,
no prefill, no `budget_tokens`, explicit `timeout=` on every call.

**Why `effort: "medium"` stays rather than being re-tuned.** It is the value the letters were
tuned against, it is valid on Sonnet 5, and re-tuning effort is a quality experiment needing
live paid calls — it does not belong in a change whose whole point is holding everything else
still. Recorded as O3.

**Cost.** No control needs adjusting: `LIGHTNOTES_DAILY_CLAUDE_CALL_CAP` counts *calls*, not
tokens, so the same cap now bounds a strictly smaller worst-case spend.

**Live docs.** `README.md` ("External integration" line), `system_architecture.md` (prose ×2 +
the Mermaid node label `anthropic[Anthropic API — claude-opus-4-8]`), and
`app/services/README.md`'s `anthropic_client.py` row. `docs/decisions/**` is a historical
record and is **left alone** — including feature-1's "Opus 4.8 runs without thinking when
omitted" note, which was true when written.

**Batched docs nit (from the brief).** `CLAUDE.md`'s "Frontend design source" note cites
`.pipeline/interventions.md` for the feature-3 deviation, but `.pipeline/` is gitignored
(`.gitignore:219`) — empty in any fresh clone. The same sentence already points at the root
`README.md`'s "Scope & design decisions (Feature 3…)" section, which *is* committed: drop the
dangling citation, keep the README pointer.

---

## Frontend — Part 2, the static analyzing panel (`app/static/app.js`)

Frontend only. No backend, schema, prompt, or Claude-call change; nothing in `app/services/`
moves for this part.

### 1. The panel (`renderAnalyzingBoxContent`)

```
        [ spinner — CMP-9, unchanged, buildSpinner(reduced) ]

        Analyzing uploaded image                 <- fixed headline (operator wording)
        DSC_0042.NEF                             <- the upload's filename (see §3)

        Looking at
          · Exposure — brightness, and clipping in the highlights and shadows
          · Contrast — the tonal spread across the frame
          · White balance — the colour cast, and how warm or cool it reads
          · Sharpness — edge detail, measured at full resolution

        nothing leaves your device               <- FORMAT_LINE_STYLE, counter removed
```

**Why static and not real progress.** Real per-phase progress needs streaming or a status
endpoint from `/analyze` — a backend protocol change with its own threat-model pass
(explicitly out of scope). The frontend has exactly one observable event in this window: the
`fetch` settling. A counter implying more than that is the defect being removed, not a
feature to reimplement. The current one also *loops* (`(s.step + 1) % STATUS.length`), so any
call slower than 4.5 s shows `6 / 6` then `1 / 6` again — a counter that goes backwards is
worse than none.

**Why these four labels are fixed.** They are the four families `_build_user_prompt` actually
sends, verified field-by-field:

| Family | Fields actually in the prompt |
|---|---|
| Exposure | `mean_luma`, `ev_offset`, `clipped_highlights_pct`, `clipped_shadows_pct` |
| Contrast | `global_contrast`, `dynamic_range` |
| White balance | `r_g_ratio`, `b_g_ratio`, `warm_cool`, `tint_gm`, `cct_hint_kelvin` |
| Sharpness | `lap_var` (`sharpness_index` retired — Decision B) |

The trailing glosses must stay **true after Part 3** — note the interaction: "measured at
full resolution" and "clipping in the highlights and shadows" are *only* honest once Part 3
lands, which is why the two parts ship together. AC10 pins this with a test cross-checking the
four rendered labels against the prompt builder's families, so a future field rename cannot
silently make the panel lie the way `'Checking noise at 100%…'` did (there is no noise metric
in `ImageMetrics`, and metrics never ran at 100%).

**Pulse decision (the brief asks for it deliberately).** The **headline keeps** the design's
`STATUS_TEXT_STYLE` gentle `kfPulse`, routed through `withMotion(...)` as today; the
**filename line, the four list items, and the bottom line do not animate at all**. On a single
short line the pulse reads as a heartbeat (its design intent, CMP-10); on a permanent
four-item block it reads as flashing — worse than the cycling text it replaces. Because the
pulse is baked into an `st()`-parsed constant, `withMotion` is the mechanism that strips it
under `prefers-reduced-motion: reduce`; with `buildSpinner(reduced)` that satisfies "no
animation in the analyzing box under reduced motion" (AC12). (`DROP_BOX_STYLE`'s
`transition: all .25s` is a transition, not an animation — pre-existing, unchanged.)

### 2. The ticker is a backstop, not a ticker (the one real trap)

`this._statusTicker` has carried the feature-3 T4 bounded self-heal since #5: every 750 ms it
re-checks the completion gate so a complete-but-not-committed result can never be stranded on
the spinner. Deleting the interval with the cycling text would silently remove that guard —
the exact bug class feature-3 shipped it to prevent.

**Required approach: keep the interval and its `_tryFinalizeAnalysis()` call; remove only the
`setState` that advances `step`.** Rename `_statusTicker` → `_analyzeBackstopTicker` at all
three sites (`componentDidMount` assignment, `componentWillUnmount` `clearInterval`, and the
comment block) and rewrite the comment so its emphasis is the backstop role — there is no
longer any text to tick, and the next reader must not have to re-derive why a 750 ms interval
exists in a screen with no animation of its own. The body keeps its
`if (self.state.stage !== 'analyzing') return;` first line.

### 3. `pendingFileName` — kept, with a deliberate new use (collides with the ledger row)

The brief offers two options: remove all three sites, or give the field a deliberate new use.
**Decision: keep it and render it**, because the brief's premise for removal is wrong (Brief
verification #2) — after this change the filename would appear **nowhere** on SCREEN-2,
deleting the only "which file am I waiting on?" confirmation during a 5–60 s wait, on a screen
whose whole job is reassurance. The design source provided that affordance too
(`'Opening {file}…'` was SCREEN-2's filename surface). The operator's constraint was
specifically **no `{file}` interpolation in the headline**; a separate filename line honours
that exactly.

**Security contract on the new render (a new sink for untrusted input).** `pendingFileName` is
`file.name` straight off the browser `File` object, never sanitized client-side (the server's
`sanitize_filename` runs server-side and shapes only the stored/returned name). It is already
rendered today via `STATUS[step].replace('{file}', …)`, so this is not a new exposure — but it
is now its own element and deserves a stated contract:

- **`displayFileName(name)`** (new, `app/static/app.js`): strip non-printable and
  bidirectional-override code points (the Trojan-Source / RTL-spoof class), collapse
  whitespace, cap at 64 characters with a trailing `…`, fall back to `'your photo'` when
  empty. Rendered as a **React text child** — `dangerouslySetInnerHTML` appears nowhere in
  `app.js` — so HTML/JS injection is structurally impossible and the clamp exists for layout
  and spoof resistance, not XSS.
- The server remains authoritative (ASVS 2.2.2): this is display hygiene, not a security
  control, and nothing about the request path changes.

**Collision with the ledger row, resolved together (§4):** keeping the field means it must join
the shared session-reset constant — precisely what ledger row 25 asks for. Removing it would
resolve the collision by deletion; keeping it resolves it by inclusion, and inclusion is the
option that also keeps the UX.

### 4. Ledger row 25 folded in — the sign-out session-reset parity fix

**The verified drift.** `this.state = { … }` (initializer) declares `pendingFileName`, `vibe`,
and `signIdx`; the sign-out `setState` (the `else` branch of the `onAuthStateChanged` handler)
omits all three. They survive into the next sign-in — possibly a different account on a shared
machine, which is the comment's own stated concern. It is a drifted parallel copy with nothing
preventing further drift.

**The fix — make drift structurally impossible, not merely tested.** One module-level factory:

```js
// The session-scoped fields, at their initial values. The initializer and the sign-out
// handler are the ONLY two consumers; both spread it, so a new session-scoped field
// cannot be added to one and forgotten in the other.
function initialSessionState() { return { stage: 'idle', copied: false, signIdx: -1,
  vibe: 'natural', openMenu: null, photoType: 'auto', focalKey: 'auto', lightKey: 'auto',
  result: null, dragActive: false, errorMessage: null, pendingFileName: null,
  photosList: [], photosNextCursor: null, photosLoading: false, photosLoaded: false,
  photosError: null, detailPhotoId: null, detailPhoto: null, detailLoading: false,
  detailError: null, detailVersionIndex: 0, detailVibe: 'natural', detailRerunBusy: false,
  detailRerunError: null, detailDeleteBusy: false, detailDeleteError: null,
  accountConfirmText: '', accountDeleteBusy: false, accountDeleteError: null }; }
```

- **initializer:** `this.state = Object.assign(initialSessionState(), { reducedMotion:
  readReducedMotionQuery().matches, view: 'loading', user: null, authBusy: false,
  authError: null });`
- **sign-out:** `self.setState(Object.assign(initialSessionState(), { user: null,
  view: 'signin' }));`

**Why a factory, not a frozen literal.** The value contains arrays (`photosList: []`); a
shared literal would hand the same array instance to every reset and let a later mutation leak
across sessions. A factory returns a fresh object per call — the same reason React state
initializers are written this way.

**Why five fields are excluded.** `reducedMotion` reflects the OS preference, not the session,
and must survive sign-out; `view`/`user`/`authBusy`/`authError` are the auth machine's own
state, set explicitly and *differently* at each site (`'loading'` vs `'signin'`). Enumerating
them at each call site is the point: they are the only fields that legitimately differ, so a
reviewer sees the whole delta in one line.

**Why `reset()` is deliberately NOT folded in.** `reset()` ("Analyze another RAW") is a
different semantic — it returns to idle *within* a session and intentionally keeps `result`,
`signIdx`, and `vibe` so a just-read letter is not yanked away mid-scroll. The ledger row names
the initializer↔sign-out pair specifically; folding `reset()` in would smuggle a behaviour
change into a parity fix. Noted, not done.

**Verification — two layers, because a structural-only posture is what let this drift:**
- **Structural, CI-gated** (`tests/integration/test_static_frontend.py`): `initialSessionState`
  is defined, contains the three ledger-named fields, and **both** the initializer and the
  sign-out branch spread it, the sign-out site adding only `user` and `view`.
- **Behavioural, `make e2e`** (`e2e/session-reset.spec.js`, new): sign in → pick a non-default
  `[Type ▾]` → run a stubbed analysis to completion (sets `signIdx`, `vibe`, `result`) → sign
  out → sign back in → assert idle home, no results card, `[Type ▾]` reads "Auto". This needs a
  **one-line fix to `e2e/helpers.js`**: the fake `signInWithPopup` resolves without re-firing
  `onAuthStateChanged` listeners, so a sign-back-in is impossible today; the real SDK does fire
  them. (Verified: the fake's `signOut` already fires listeners with `null` — only the sign-in
  half is missing.)

### 5. Retire, don't strand

- **`STATUS`** — delete the array (referenced by `renderAnalyzingBoxContent`, the ticker body,
  and one source-marker assertion).
- **`state.step`** — **seven sites, verified**: the initializer, four `step: 0` resets
  (sign-out handler, `_advanceToResults`, `runAnalysis`, `reset`), the ticker advance, and the
  one read in `renderAnalyzingBoxContent`. Removing only the initializer would leave five live
  writes to a field nothing reads. Also drop the `step:` clause from the state comment block.
  (`step` is **not** in `initialSessionState()` — the field is gone entirely.)
- **`MIN_ANALYZE_ANIMATION_MS` stays at 1400.** It is enforced by an independent one-shot timer
  (`_minAnimationTimer`), not the ticker. Its comment justifies the number as "~2 STATUS steps
  at 750ms" — that rationale dies with the ticker, so **re-justify the floor on its own terms**
  (it exists so a fast response does not flash past the animation) rather than changing the
  number. Changing a tuned constant while removing its stale comment would be two changes
  wearing one hat.

### 6. Tests that will fail and must be updated (part of the change, not cleanup)

- `test_static_frontend.py::test_finalize_commit_is_hardened_with_macrotask_flushsync_and_ticker_backstop`
  asserts the ticker body contains `step: (s.step + 1) % STATUS.length` **before**
  `self._tryFinalizeAnalysis();`. The ordering assertion becomes meaningless. **Replace it with
  an assertion that the interval still calls `_tryFinalizeAnalysis()` while analyzing** — the
  property actually worth protecting, which must not be dropped. The rest of that test
  (macrotask `setTimeout`, `ReactDOM.flushSync`, `clearTimeout` on unmount) is untouched.
- `test_static_frontend.py::test_screen_1_2_3_and_the_generative_background_are_not_regressed`
  lists `"STATUS.length"` among required markers — swap for a marker of the new panel. The
  background markers and stage-value assertions are untouched (design-spec §6 non-regressables).
- `e2e/analyze-handoff.spec.js` — re-point all six `getByText('Opening photo.jpg…')` probes at
  the static headline. **This makes those specs strictly stronger:** today the probe text
  disappears on its own after 750 ms, so every `toHaveCount(0)` assertion could pass for the
  wrong reason. A headline present for exactly the analyzing stage is sound in both directions.

---

## Data / metrics — Part 3, full-resolution sharpness and clipping

Scope: `app/services/decode.py` + `app/services/metrics.py` and their tests, the two call
sites, and (per Decision B) the prompt's Sharpness line. **No schema change, no migration, no
persisted-data change** — metrics have never been persisted (ledger row 24), so there is
nothing to backfill and no stale-method mixing.

### The problem, precisely

`_downscale` resamples every upload to a 1024 px long edge and **every** metric runs on that
array. For exposure, contrast, and white balance that is harmless — they are statistical
aggregates and LANCZOS is a weighted average that preserves means. For two metrics it is not:

- **`lap_var`** is the variance of a discrete Laplacian: high-frequency energy, exactly the
  band resampling 6000 px → 1024 px discards. At 1024 px it is not measuring focus; it is
  measuring how much edge detail the *scene* contains at 1024 px. A tack-sharp photo of a blank
  wall scores low; a slightly soft photo of foliage scores high.
- **`clipped_highlights_pct`** counts `L >= 250`. Downscaling averages a blown pixel with its
  unblown neighbours, so small speculars fall below the threshold and vanish. Broad blown
  regions survive; scattered speculars on skin or water do not. It systematically
  **undercounts**, and only in the fine-detail case.

Claude never sees the photo, so it takes both numbers at face value and renders them as
confident prose.

### The constraint that shapes everything: this is a security change

`decode.py` states the downscale exists to "bound CPU/RAM for the metric pass regardless of the
source image's size." A naive full-frame pass re-opens exactly that guard. At
`MAX_IMAGE_PIXELS = 100_000_000`, `_compute_luma` alone materializes **three** float64 channel
copies (~800 MB each) plus weighted-sum temporaries — multiple GB on one request, in a
**single-process** app, on a route any signed-in user can reach. That is threat **D1 (High)**.
Every choice below is downstream of "peak additional memory must be a constant, independent of
source size."

### Two bounded schemes, each matched to what its metric needs

Deliberately **not** one uniform scheme, because the two metrics are different kinds of
measurement.

**Sharpness — a fixed grid of full-resolution tiles.** Sharpness is a *frequency-band*
property: any full-res region preserves it, so sampling is sound. `_tile_bounds(height, width)`
returns a deduplicated 3×3 grid of `SHARPNESS_TILE_PX = 512` crops at fractions 0 / 0.5 / 1.0
along each axis (corners, edges, centre), each clamped to `min(512, dim)` so sub-tile images
collapse to a single whole-image tile. At most 9 × 512² = 2.36 M px examined; peak per tile
~2 MB of float64 luma plus its edge-padded Laplacian copy.

**Clipping — a full-frame census in bounded row bands.** Clipping is a *whole-frame census*,
not a frequency property. Tile-sampling it would fix one systematic undercount (averaging) and
introduce another (spatial sampling) — a specular outside the sampled tiles would be missed
entirely, which is the exact failure being fixed. `_clipping_percentages(rgb)` therefore
iterates row bands of `CLIP_CHUNK_PIXELS = 1_000_000`, calls the **existing** `_compute_luma`
on each band, accumulates `np.count_nonzero(luma >= 250)` and `<= 5`, and divides by the true
`height * width`. Counts are **exact**; only peak allocation is bounded (~50–60 MB per band,
constant).

**Why reuse `_compute_luma` rather than a cheaper float32 path.** The clip thresholds are
defined against one specific luma (Rec. 709, float64, 0..255). Two luma definitions in one
module is a correctness hazard for a two-decimal-percent metric. One definition, chunked.

**How tiles combine into one `lap_var`: maximum across tiles.** This is the crux of the
metric's meaning, so the reasoning is recorded rather than assumed. `max` answers "is anything
in this frame sharp", which is what a photographer means by "did I hit focus" — focus is a
property of the subject, not the frame. A portrait with a tack-sharp eye and a deliberately
soft background should not read as soft, and `mean` would make it read exactly that way,
regressing toward the frame-wide-average behaviour Part 3 exists to escape. **Accepted risk:**
`max` is the most outlier-sensitive combiner — one tile containing a specular edge or high-ISO
noise can read high on a genuinely missed-focus shot. Two things bound the damage: the letter
is qualitative rather than a pass/fail gate, and the choice is disclosed in the Q1 note as
deliberate and unverified. A percentile combiner (p90) is the documented refinement path.

**Determinism.** Grid positions come from the array shape with no RNG, so the same image always
yields the same numbers — required for reproducibility and for the re-run path. Silver lining:
because `rerun.py` re-decodes the stored blob rather than replaying persisted metrics,
re-running a photo analysed before this change recomputes sharpness the new way for free.

### Where the code lives, and why

The whole bounded pass lives in **`app/services/metrics.py`**, exposed as
`compute_full_res_metrics(rgb) -> FullResMetrics` (a frozen dataclass carrying `lap_var`,
`clipped_highlights_pct`, `clipped_shadows_pct`). `decode.py` calls it at exactly one point.

**Why not put the sampling in `decode.py`** (which owns the memory-bounding responsibility)?
Because `metrics.py`'s module docstring claims — and `app/services/README.md` repeats — that it
is *the only module in the request path that inspects pixel values*, and that
single-auditable-boundary property is load-bearing for the privacy story. Splitting the
Laplacian across two modules would break it, and would split one algorithm's memory bound
across two files so no reader could verify it in place. `decode.py` gains a one-way import of
`metrics` (no cycle: `metrics` imports only numpy) and keeps ownership of *when* the pass runs
— before the pixels are thrown away.

### The ordering constraint

`decode_image` currently ends `return DecodedImage(rgb=_downscale(rgb), …)`, which discards the
full-res array inline. New shape:

```python
full_res = compute_full_res_metrics(rgb)          # bounded pass over full-res pixels
return DecodedImage(rgb=_downscale(rgb), source_extension=extension, full_res=full_res)
```

The full-res `rgb` local goes out of scope at return — **compute, keep the numbers, drop the
pixels**; it never escapes into long-lived state. `decode.py`'s module docstring and the
`_downscale` comment are amended so both stay honest: the downscale still bounds the
*aggregate* metric pass; the full-res pass is separately bounded by tiles and chunks.

### Threading it through: `DecodedImage`, not a changed `compute_metrics` signature

The brief asks planning to weigh this explicitly. `compute_metrics(rgb)` has **2** call sites in
`app/` and **19** in tests (16 in `tests/test_metrics.py`, 3 in
`tests/integration/test_analyze.py`).

| Option | Cost | Verdict |
|---|---|---|
| Make `compute_metrics(rgb, full_res)` required | Rewrites 19 test call sites, all of which legitimately mean "compute everything from this one array"; the churn buries two real behavioural changes under mechanical edits | Rejected |
| Second return value from `decode_image` | Both call sites unpack a tuple; `DecodedImage` already exists as the carrier for exactly this derived-from-decode data | Rejected — a named field is the same thing, better |
| **Carry on `DecodedImage` + optional keyword** | 2 app call sites change; 19 test sites keep working **and keep their meaning** | **Chosen** |

```python
def compute_metrics(rgb: np.ndarray, full_res: FullResMetrics | None = None) -> ImageMetrics:
```

When `full_res is None` the function computes it from the array it was given
(`compute_full_res_metrics(rgb)`), so there is exactly **one** formula, never a second fallback
definition. For the small synthetic fixtures in `tests/test_metrics.py` the tile grid collapses
to the whole image, so every existing behavioural assertion (sharp > blurred, flat ≈ 0,
white = 100 % clipped, black = 100 % clipped) keeps holding for the same reason it holds today.

**The footgun this creates, and its structural guard.** An optional parameter means a future
`app/` caller could omit it and silently reintroduce post-downscale measurement — the exact bug
being fixed, with no test failing. Mitigation, in the idiom this repo already uses for this
class of problem (`tests/test_budget.py`'s AST tree-scan for the SDK chokepoint,
`tests/test_pagination.py`'s AST scan for unscoped SQL): **an AST tree-scan over `app/`
asserting every `compute_metrics(...)` call passes a `full_res=` keyword** (AC24).
Deterministic, CI-gated, and it makes the contract a property of the tree rather than of
whoever reviews the next diff.

### Exposure splits; contrast and white balance do not

`_compute_exposure(luma)` splits into `_compute_exposure_levels(luma)` (`mean_luma`,
`ev_offset`) and the clipping percentages, which now come from `full_res`. `_compute_contrast`
and `_compute_white_balance` are **untouched** — including `_compute_white_balance`'s
`non_clipped_mask`, derived from the *downscaled* luma with the same thresholds and which must
stay that way (it is a pixel mask for the gray-world sample, not a percentage, and must match
the shape of the array being sampled). AC20 pins that nine of the twelve fields still come from
the downscaled array with unchanged values and unchanged cost.

### Constants and the memory bound

| Constant | Value | Bounds |
|---|---|---|
| `SHARPNESS_TILE_PX` | 512 | tile edge |
| `SHARPNESS_TILE_GRID` | 3 | ≤ 9 tiles ⇒ ≤ 2.36 M px examined for sharpness |
| `CLIP_CHUNK_PIXELS` | 1_000_000 | ≤ 1 M px of luma alive at once during the census |

Peak *additional* allocation ≈ **≤ 100 MB, independent of source size** (worst case is one clip
band: three float64 channel copies + weighted-sum temporaries + the result). The naive
alternative at the pixel cap: **≥ 3 GB**.

### Edge cases (handled by construction)

1×1 images: `tile = min(512, 1) = 1`, `starts()` returns `[0]`, `np.pad(…, 1, 'edge')` on a 1×1
array yields a 1×1 Laplacian with `var() == 0.0`. Zero-variance and single-element arrays return
`0.0`, never `NaN`. `rows = max(1, CLIP_CHUNK_PIXELS // max(width, 1))` never yields 0. Grid
dedup via a set means degenerate images cost one tile, not nine.

### Testing (the brief's three, plus the one it does not ask for)

1. **The regression test for the whole change** — a high-frequency fixture (fine checkerboard)
   whose `lap_var` measured pre-downscale is *materially* higher than post-downscale, shaped as
   `decoded.full_res.lap_var` vs `compute_metrics(decoded.rgb).lap_var` through the real
   `decode_image` so it exercises the actual path. **Fails on today's code** (no `full_res`).
   Assert a ratio with a guarded zero denominator.
2. **Clipping** — a mid-gray field with scattered small blown patches sized so the honest
   full-res figure survives the prompt's `%.1f` formatting (~0.5 % of pixels), where the
   post-downscale figure rounds to `0.0`.
3. **Memory bound at `MAX_IMAGE_PIXELS`** — `perf`-marked; peak-RSS delta within a stated budget
   of **256 MB** (5× the design target, ~12× below the naive failure).
4. **The one the brief does not ask for, and why it matters.** The finding ledger (row 19)
   records that CI runs `pytest … -m "not perf"`, and explicitly queues *"does any automated gate
   exercise perf-marked functional asserts?"* as an efficacy question **for this feature's CI
   review**. Test 3 is a **DoS mitigation**, not a timing nicety — leaving its only guard in a
   lane CI never runs would mean the High-severity threat has no gate. So the bound is asserted
   **twice**:
   - **`perf`-marked, local-only** (test 3): empirical peak RSS at the pixel cap.
   - **Non-perf, CI-gated** (new): instrument `_compute_luma`, run `compute_full_res_metrics`
     over a 3000×4000 (12 M px, 36 MB) array, and assert
     `max(observed_pixels) <= max(SHARPNESS_TILE_PX**2, CLIP_CHUNK_PIXELS)` **and**
     `< frame_pixels`. Fast, cheap, deterministic — and it asserts the *invariant* ("no buffer
     larger than a constant is ever built") rather than a wall-clock proxy for it. A future
     refactor reintroducing a full-frame pass turns CI red.

   This is the concrete answer to ledger row 19's queued efficacy question; the PR description
   still states the CI-deselection caveat for the perf-marked half (brief AC4).

Existing posture preserved throughout: `tests/test_metrics.py` asserts ordering / sign / bounds
rather than pinning to reference values, matching the Q1 note.

### The Q1 deviation note (AC25) must record five things

It is the honesty record for exactly this class of choice: (a) the 3×3 × 512 px tile grid, and
that sharpness is therefore **sampled**, not exhaustive; (b) `max` as the combiner and why, with
its outlier sensitivity; (c) that clipping is a **full-frame exact census** in bounded chunks,
not sampled; (d) that `sharpness_index` is **retired** and why the normalization became
meaningless; (e) that the prompt formats clipping as `%.1f`, so any clipping below 0.05 % renders
as `0.0%` regardless of how it was measured — a disclosed precision floor, left unchanged this
run because widening it is a prompt-shape change with no evidence behind it (0.05 % of a 24 MP
frame is ~12,000 pixels).

---

## Infrastructure

**None.** No cloud resources, no `infra/`, no container, no new runtime dependency. Part 3 adds
CPU and bounded RAM to an existing single process; Parts 1–2 change a string, a config literal,
and static assets. `numpy` (already exact-pinned `2.5.0`) provides everything the tile/chunk
arithmetic needs — no scipy, no cv2, consistent with `metrics.py`'s existing "numpy is the only
pinned math dependency" constraint. **No new third-party dependency is introduced**, so no
dependency-audit pass is triggered.

**One honest operational consequence.** Part 3 lengthens the synchronous CPU window inside
`async def` route handlers on `/analyze` and `/api/photos/{id}/rerun`. Finding-ledger row 15
already records that these handlers run sync `rawpy`/SDK work on the event loop and that
threadpool dispatch is an `accepted:deploy-precondition`. This feature makes that window
measurably longer (≤ 3 s at 24 MP — AC26). It does **not** fix it here: threadpool dispatch
belongs to `docs/feature-briefs/deploy-readiness.md`, and doing it inside a metrics change would
mix an architectural change into a measurement change. The action is to **amend ledger row 15**
so the deploy-precondition is re-priced rather than silently inherited.

---

## Auth

**No change.** `/analyze` keeps `Depends(require_auth)` + `Depends(require_user_quota)`;
`/api/photos/{id}/rerun` keeps its owner-scoped `get_photo_for_owner` lookup before
`rerun_analysis`, and `add_result_version_evicting_oldest` still re-verifies ownership at write
time. The new `full_res` value is derived from the caller's own already-owned blob and crosses
no ownership boundary.

This section is not vacuous: authentication is **the precondition that bounds threat D1**. The
full-resolution pixel pass is reachable only by a signed-in principal already subject to the
Tier-2 per-uid throttle and the daily call cap — which is why D1 is High rather than Critical,
and why "who can trigger this" is part of the mitigation story rather than an afterthought.

---

## Logging

**No new events, deliberately — reasoning stated rather than the section omitted.** Part 1
changes a constant inside an already-instrumented call path; Part 2 is presentation-only; Part 3
adds computation inside `decode_image`, already bracketed by the existing `analysis.rerun`
event's `duration_ms` (timed around the whole app-owned-plus-Claude pipeline) on the re-run path
and by the request-context correlation middleware on `/analyze`.

A `metrics.full_res` timing event was considered and rejected: this app logs structlog→stdout
only with no deployed sink (CLAUDE.md Observability; CloudWatch/X-Ray/Sentry deferred to a deploy
PR), so a new event would add a field nobody can query in exchange for a new PII-redaction
surface to audit. The existing event set (`app/services/README.md`'s "logging event set") is
unchanged, so `tests/test_logging_redaction.py`'s event-set/levels/fields check (AC35) stays
green unedited. The wall-clock cost of the new pass is pinned by an acceptance criterion (AC26)
instead of by an unqueryable log line.

---

## Input surface — every source this feature touches

Enumerated so security can reconcile the implemented surface against it. **No new input source
is created**; one existing source gains a new *display* sink.

| # | Input source | Validation contract | Rate-limit / anti-automation |
|---|---|---|---|
| 1 | `POST /analyze` — `file` (multipart) | bytes ≤ `MAX_UPLOAD_BYTES` (50 MB) enforced *during* the streamed read (`read_upload_within_cap`); decoded pixel count ≤ `MAX_IMAGE_PIXELS` (100 M) checked from header/size metadata **before** decode (`_reject_if_over_pixel_cap`); extension ∈ the anchored sets `RAW_EXTENSIONS`/`RASTER_EXTENSIONS`, else `UnsupportedImageError` → 415. Sink: native decoders + the new bounded pixel pass. `app/services/decode.py`. **Unchanged.** | Tier-1 IP + Tier-2 per-uid throttle (`app/middleware.py`) + `LIGHTNOTES_DAILY_CLAUDE_CALL_CAP` (`app/services/budget.py`) + per-user photo cap. **Unchanged.** |
| 2 | `POST /analyze` — `file.filename` | `sanitize_filename()` anchored allowlist `^[A-Za-z0-9._ \-]{1,120}$`, fixed `"upload"` fallback. Sink: response body + logs; never the prompt. `app/services/decode.py`. **Unchanged.** | as row 1 |
| 3 | `POST /analyze` — `focal` / `light` / `photo_type` | `Literal` enums via `AnalyzeForm`; out-of-enum → 422 before any Claude call. Sink: the prompt. `app/schemas.py` + `analyze.py::_validate_shot_context`. **Unchanged.** | as row 1 |
| 4 | `POST /analyze` — query params | **NO-PARAMS contract:** none declared; any present → 422 (`_reject_unknown_query_params`), asserted by `test_analyze_unknown_query_param_returns_422`. **Unchanged.** | as row 1 |
| 5 | `POST /api/photos/{id}/rerun` | path `id` resolved only through the owner-scoped lookup; body enums via `RerunRequest`. **NO-PARAMS contract: ABSENT** — pre-existing gap, finding-ledger row 16 (`accepted:defer`; router-level `NoQueryParams` dependency batched with the next API task). Restated so it is not silently re-inherited; **explicitly out of scope**. | Tier-1 + Tier-2 + daily cap. **Unchanged.** This is the cheaper D1 vector (no upload needed) and relies entirely on these existing controls. |
| 6 | Browser `File.name` → the new analyzing-panel filename line | **NEW display contract:** `displayFileName(name)` — strip non-printable + bidirectional-override code points, collapse whitespace, cap 64 chars with `…`, empty → `'your photo'`. Rendered as a React **text child** (no `dangerouslySetInnerHTML` anywhere in `app.js`). `app/static/app.js`. Display hygiene only; the server-side control in row 2 remains authoritative (ASVS 2.2.2). | Client guard `if (this.state.stage === 'analyzing') return;` (one in-flight request at a time) + all of row 1's server-side tiers. |
| 7 | Browser file-extension pre-check | `ACCEPTED_UPLOAD_EXTENSIONS` advisory allowlist → inline error before any request. UX only; the server re-validates (row 1). **Unchanged.** | n/a — no request is issued |

`rate_limit_waiver:` **none required** — every source above is covered by an existing, named
control.

**Data protection:** this feature **stores no new user data**. No new field, column, blob, or
cache; `ImageMetrics` has never been persisted (ledger row 24) and is not part of
`AnalysisResult`. No `data_protection` criterion is required, and none is emitted.

---

## Files affected

**Part 1 — model**
- `app/services/anthropic_client.py` — `MODEL_ID` → `claude-sonnet-5`; new `THINKING_CONFIG`
  passed explicitly; docstring rationale replaced.
- `tests/test_anthropic_client.py` — model assertion + docstring; new assertions for `thinking`,
  `output_config`, `max_tokens`; new real-SDK-signature introspection test.
- `README.md` — the "External integration" model line.
- `system_architecture.md` — model name in prose (×2) and in the Mermaid node label.
- `app/services/README.md` — model name in the `anthropic_client.py` row (**missing from the
  brief's list**); plus the `decode.py`/`metrics.py` rows and the "Relationships" call-order
  paragraph for Part 3.
- `CLAUDE.md` — drop the dangling gitignored `.pipeline/interventions.md` citation, keep the
  committed README pointer.

**Part 2 — frontend**
- `app/static/app.js` — static panel in `renderAnalyzingBoxContent`; `STATUS` and all seven
  `step` sites removed; `_statusTicker` → `_analyzeBackstopTicker` (3 sites) with a rewritten
  comment; new `initialSessionState()` spread by the initializer and the sign-out handler; new
  `displayFileName()`; `MIN_ANALYZE_ANIMATION_MS` comment re-justified; header docstring's
  "STATUS text feed still cycles" paragraph corrected.
- `tests/integration/test_static_frontend.py` — ticker assertion replaced; `"STATUS.length"`
  marker swapped; new panel / session-reset / reduced-motion / no-`dangerouslySetInnerHTML`
  assertions.
- `e2e/analyze-handoff.spec.js` — six spinner probes re-pointed at the static headline.
- `e2e/helpers.js` — fake `signInWithPopup` re-fires `onAuthStateChanged` listeners (one line).
- `e2e/session-reset.spec.js` — **new**: the behavioural half of the ledger-row-25 parity fix.
- `app/static/README.md` — analyzing-panel behaviour + the session-reset constant.

**Part 3 — metrics**
- `app/services/metrics.py` — `FullResMetrics`, `compute_full_res_metrics`, `_tile_bounds`,
  `_clipping_percentages`, three new constants; `compute_metrics(rgb, full_res=None)`;
  `_compute_exposure` split; `sharpness_index` removed; Q1 deviation note rewritten.
- `app/services/decode.py` — `DecodedImage.full_res`; `decode_image` computes before
  `_downscale`; module docstring + `_downscale` comment amended.
- `app/routes/analyze.py` — `compute_metrics(decoded.rgb, full_res=decoded.full_res)`.
- `app/services/rerun.py` — same threading.
- `app/services/recipe.py` — `sharpness_index` fragment removed from the Sharpness prompt line.
- `tests/test_metrics.py` — four `sharpness_index` sites removed; new tile/census/combiner tests;
  the CI-gated bounded-buffer test; the `perf`-marked RSS + 24 MP wall-clock tests.
- `tests/test_decode.py` — `DecodedImage.full_res` populated and derived from full-res pixels.
- `tests/test_recipe.py` — positive assertion that `sharpness_index` no longer appears.
- `tests/integration/test_analyze.py` — end-to-end proof the full-res numbers reach the prompt;
  the AST call-site guard.
- `tests/integration/test_rerun.py` — the re-run path threads `full_res` too.
- `teststs/property/test_decode_properties.py` → `tests/property/test_decode_properties.py` —
  property coverage for `_tile_bounds` over generated shapes (degenerate dimensions never produce
  an empty or out-of-range slice).

**Cross-cutting**
- `docs/finding-ledger.md` — mark row 25 fixed; amend row 15 (event-loop window lengthened);
  amend row 19 with the answer to its queued efficacy question; add the O4/O5 rows.
- `tests/README.md` — the `test_metrics.py` row gains the bounded-pass tests.

Estimated change set: **~24 files** → above the 8-file decomposition threshold, so
`.pipeline/tasks.md` is emitted alongside this plan.

---

## Test strategy

**`pyramid`** — the project default and the right shape here. Most new coverage is unit-level
(`tests/test_metrics.py`: tile geometry, the census, the combiner, the bounded-buffer invariant,
degenerate shapes) because Part 3's risk is arithmetic and memory, both cheapest and most
precisely tested in isolation. Integration tests carry the *threading* claims (the full-res
numbers actually reach the prompt on both `/analyze` and re-run) and the frontend's source-level
structural assertions, which have no unit lane. E2E stays thin — six re-pointed probes plus one
new session-reset round trip — because the Playwright lane exists for real-browser timing
behaviour, not content assertions.

Two notes for the testing stage:
- The **coverage gate is unchanged** (`--cov-fail-under=80`; the project currently holds 100 % on
  `app/`). Every new branch (the degenerate tile clamp, the `full_res is None` fallback, the
  chunk-loop boundary) needs a test — the fallback branch in particular, because it is the one
  path the AST guard deliberately allows to exist.
- **`perf`-marked tests do not run in CI** (`-m "not perf"`). Anything load-bearing for a security
  property must also have a non-perf assertion — see Part 3 testing item 4.

---

## Out of scope (stated so it cannot creep in)

- **Real per-phase progress** on the analyzing screen — needs streaming or a status endpoint from
  `/analyze`, i.e. a backend protocol change with its own threat model.
- **The re-run spinner** on the photo-detail screen (`'Re-running analysis…'`) — already a single
  static string; its wording register is reused for consistency, nothing else changes.
- **The other three "next frontend task" ledger rows** — `AuthorizedImage` object-URL leak (21),
  rerun/thumbnail re-download cache (22), frontend dedup batch (26). Adjacent cleanup, not
  collisions; row 26 explicitly wants a visual-regression net that does not exist.
- **`reset()`** — different semantics from sign-out (Frontend §4).
- **Threadpool dispatch** for the CPU-bound routes (ledger row 15) — belongs to
  `deploy-readiness.md`.
- **Anything from `analysis-accuracy.md`** — EXIF, the gray-world white-balance assumption, the
  mid-gray exposure target.
- **The rerun NO-PARAMS gap** (ledger row 16) and the SDK `max_retries` question (O4) — recorded,
  not fixed.

---

## Open questions

**O1 — Thinking posture (Decision A) is the operator's to confirm.** Proposed:
`{"type": "disabled"}`, for the three reasons above. If adaptive is wanted, the change is one
constant plus: raise `MAX_OUTPUT_TOKENS` (suggest 16000), re-verify both the 60 s and 30 s bounds
against real timed calls, and accept that "no truncation" becomes operator-manual rather than
gate-enforced.

**O2 — Retiring `sharpness_index` (Decision B) is a prompt-shape change.** Proposed: retire it,
all five sites in one task. If the operator prefers the prompt byte-stable this run, the
alternative is to keep the field and redefine it as `lap_var / SHARPNESS_TILE_PX` with a docstring
saying plainly that it is a constant rescale retained for prompt stability — honest, but ships a
number that means nothing.

**O3 — `effort: "medium"` is carried over unexamined.** Proposed: keep it. Sonnet 5 supports
`xhigh`, and the migration guidance suggests effort matters more on this generation — but
re-tuning needs live paid calls and A/B judgement on letter quality: a separate, deliberate
experiment, not a rider on a model swap.

**O4 — The Anthropic SDK's default `max_retries=2` is unpinned.** Consequence (pre-existing, not
introduced here): one budget reservation can produce up to **three billed API calls**, and
worst-case wall time is `timeout × 3` — 180 s for `/analyze` (the browser aborts at 120 s) and
90 s for re-run (the browser aborts at 30 s). `api-edge-conventions` says bounded retries belong
only on idempotent operations; a paid generation call is not one. Proposed: **out of scope this
run**, recorded as a new finding-ledger row for the next backend task. Flagged because Decision A
interacts with it — adaptive thinking would make the arithmetic materially worse.

**O5 — `README.md:30` is stale and adjacent to a line this run edits.** It claims "No database,
no auth, no cloud infrastructure — analysis is stateless", which Feature 2 made false (SQLite,
Firebase Auth, per-user history). Proposed: **leave it** — out of scope, not batched by the brief
— but record a ledger row so it is fixed deliberately rather than noticed again. Raised because
silently editing line 29 while leaving a falsehood on line 30 is a reviewer's call, not mine.

**O6 — The filename line on the analyzing panel (Frontend §3).** Proposed: keep
`pendingFileName` and render it, because the brief's stated reason for deleting it does not hold.
This adds one line the operator's sketch did not contain. If the operator prefers the sketch
exactly, the fallback is a three-site deletion plus removing it from `initialSessionState()` —
roughly five lines; the ledger-row-25 fix is unaffected either way.

---

## Acceptance criteria tracing (PROJECT.md / CLAUDE.md "What done means")

CLAUDE.md defines done as: *"Smoke check passes, security report clean, tests pass at >= 80 %
coverage, docs updated for touched directories, PR description written."* PROJECT.md's Feature-1
criteria are pre-existing and unchanged by this feature.

| Project criterion | Traced to |
|---|---|
| Smoke check passes (`GET /health` → 200 with nothing configured) | ✓ **Backend / Infrastructure** — no route, dependency, or startup path changes; `tests/integration/test_health_no_deps.py` unchanged |
| Security report clean | ✓ **Threat Model + ASVS Compliance** — the central threat (D1) carries a named mechanism *and* a CI-gated assertion |
| Tests pass at ≥ 80 % coverage | ✓ **Test strategy** — AC27 |
| Docs updated for touched directories | ✓ **Files affected** — `README.md`, `system_architecture.md`, `CLAUDE.md`, `app/services/README.md`, `app/static/README.md`, `tests/README.md`, `docs/finding-ledger.md` |
| PR description written | ✓ documentation stage — must carry the `perf`-deselection caveat (brief AC4), the prompt-shape change (O2), and the operator's live-call note |
| `pipeline-ci` green on the PR | ✓ **Test strategy** — every new load-bearing assertion is non-`perf` |

---

## Threat Model

Scoped to **this feature**. Method: STRIDE (Shostack). Pre-existing threats from features 1–3
are not re-enumerated except where this change alters their exposure.

### Step 1 — Assets and trust boundaries

**Assets introduced or materially touched:**
- **The single app process's CPU and RAM budget** during `/analyze` and
  `/api/photos/{id}/rerun` — *newly exercised at full image resolution* (Part 3). The asset at
  the centre of this change.
- **The full-resolution decoded pixel array** — transient inside `decode_image`, never persisted,
  never leaving the function.
- **The untrusted upload filename** (`File.name`) — *newly rendered as its own DOM element*.
- **The outbound Claude request configuration** — `MODEL_ID`, `THINKING_CONFIG`,
  `MAX_OUTPUT_TOKENS`, `output_config`, `timeout`.
- **The `ImageMetrics` payload** — the only thing crossing the device→Anthropic boundary (its
  *shape* changes: 13 → 12 fields).
- **The Anthropic API key and the daily-call budget counter** — a paid, exhaustible resource.
- **The static frontend bundle** (`app/static/app.js`) served to every browser.

**Trust boundaries crossed:**
1. **B1** Browser ↔ FastAPI (`/analyze`, `/api/*`) — authenticated (Firebase-emulator ID token).
2. **B2** FastAPI ↔ native decoders (Pillow, rawpy/LibRaw) — untrusted bytes into native code.
3. **B3** App ↔ Anthropic API — outbound TLS, paid, third-party.
4. **B4** App ↔ local filesystem (`var/`) — unchanged by this feature.
5. **B5** Server-rendered data ↔ browser DOM — the new filename sink.

### Step 2 — Threat enumeration

| Category | Asset / Boundary | Attack vector | Sev | Mitigation (mechanism + file + enabling condition) | ASVS req(s) |
|---|---|---|---|---|---|
| **Denial of Service** | App process CPU/RAM · B1 | **D1 — the headline threat.** A signed-in user uploads a legal image at or near `MAX_IMAGE_PIXELS` (100 M px). An **unbounded full-resolution metric pass** materializes a float64 luma (~800 MB) plus three channel copies and slice temporaries — **multiple GB per request** in a single-process app → OOM / stall for every other user. Cheaper repeat vector: `POST /api/photos/{id}/rerun` on an already-stored large photo (no upload needed). | **High** | **The full-res pass never materializes a full-frame buffer.** (a) `SHARPNESS_TILE_PX = 512` + `SHARPNESS_TILE_GRID = 3` in `app/services/metrics.py`; `_tile_bounds()` is the *only* producer of slice extents, each clamped to `min(512, dim)` → ≤ 9 × 512² px. (b) `CLIP_CHUNK_PIXELS = 1_000_000`; `_clipping_percentages()` calls `_compute_luma` only on row bands of that size while accumulating an **exact** whole-frame census. (c) **Enabling condition, asserted:** `tests/test_metrics.py::test_full_res_pass_never_exceeds_the_bounded_buffer` instruments `_compute_luma` over a 12 M-px array and asserts `max(observed_pixels) <= max(SHARPNESS_TILE_PX**2, CLIP_CHUNK_PIXELS)` **and** `< frame_pixels` — **non-`perf`, so it runs in the CI merge gate** (`-m "not perf"` would otherwise skip the only guard). (d) `perf`-marked peak-RSS test at `MAX_IMAGE_PIXELS`, budget 256 MB, local + `make test`. (e) Retained upstream bounds, `app/services/decode.py`: `read_upload_within_cap` (50 MB, read-time), `_reject_if_over_pixel_cap` (header metadata, pre-decode), `Image.MAX_IMAGE_PIXELS`. (f) Retained anti-automation: Tier-1 IP + Tier-2 per-uid throttles (`app/middleware.py`, in-process counters — adequate because the app is single-process with no LB, so no forwarded-header derivation is required) and `LIGHTNOTES_DAILY_CLAUDE_CALL_CAP` (`app/services/budget.py`). | 15.2.2, 5.2.1, **5.2.6 (L3)**, 2.4.1 |
| **Denial of Service** | Outbound Claude call · B3 | **D2.** A slow or hanging generation call ties up a request worker for the whole timeout. Adaptive thinking (the default if `thinking` were omitted on Sonnet 5) would raise latency into the tighter 30 s re-run bound. | Medium | Explicit `timeout=` on **every** `messages.parse()` call — `DEFAULT_REQUEST_TIMEOUT_SECONDS = 60.0`, `rerun.RERUN_TIMEOUT_SECONDS = 30.0` (unchanged). **Enabling condition:** those bounds only keep holding because `THINKING_CONFIG = {"type": "disabled"}` is passed **explicitly** in `app/services/anthropic_client.py` — omission on Sonnet 5 means adaptive thinking, i.e. a silent latency increase against timeouts tuned for no-thinking. Asserted by a unit test on the exact kwarg **plus** a real-SDK-signature introspection test, so the `MagicMock`-based assertions cannot pass vacuously. **Residual, accepted (O4):** SDK default `max_retries=2` ⇒ worst-case wall time `timeout × 3`. | 15.2.2, 4.1.1 |
| **Denial of Service** | Browser · B5 | **D3.** The 750 ms backstop interval keeps firing after the analyzing stage ends, or survives unmount — burning cycles / leaking a timer. | Low | The renamed `_analyzeBackstopTicker` keeps `if (self.state.stage !== 'analyzing') return;` as its **first** statement, and `componentWillUnmount` still `clearInterval`s it — both `app/static/app.js`. Asserted by the rewritten `test_static_frontend.py` ticker test (the interval still calls `_tryFinalizeAnalysis()`; the `clearInterval` site still exists under the new name). | 15.2.2 |
| **Tampering** | Full-res pixel array · B2 | **T1.** A pathological geometry (1×N, N×1, 1×1, or an aspect ratio rounding a chunk row-count to zero) drives the tile/chunk arithmetic to an empty slice, a negative extent, or a division by zero → 500 or a silently wrong metric. | Medium | `_tile_bounds()` clamps `tile = min(SHARPNESS_TILE_PX, dim)` and returns `[0]` when `dim - tile == 0`; positions deduplicated through a set so degenerate shapes yield one tile. `_clipping_percentages()` uses `rows = max(1, CLIP_CHUNK_PIXELS // max(width, 1))`. The census denominator is `height * width` read from `rgb.shape`, **never** from attacker-supplied header metadata. All `app/services/metrics.py`. Verified by hand-picked degenerate-shape unit tests **and** a Hypothesis property test over generated shapes in `tests/property/test_decode_properties.py` (every returned slice non-empty and in-bounds). | 2.2.1, 15.3.5 |
| **Tampering** | Untrusted filename · B5 | **T2.** A filename with bidirectional-override code points (Trojan-Source class), control characters, or thousands of characters is rendered as its own element on the analyzing panel → visual spoofing of surrounding UI, or layout destruction during the wait. | Medium | New `displayFileName(name)` in `app/static/app.js`: strips non-printable + bidi/RTL-override code points, collapses whitespace, caps at 64 chars with `…`, empty → `'your photo'`. Rendered as a **React text child**; `dangerouslySetInnerHTML` appears nowhere in `app.js` (**enabling condition, asserted** by a source-level test), so HTML/JS injection is structurally impossible and this control addresses spoofing/layout only. Server-side `sanitize_filename` (`app/services/decode.py`) remains authoritative for the stored/returned name. | 1.2.1, 3.2.2, 5.4.1, 2.2.2 |
| **Tampering** | Outbound request config · B3 | **T3.** The model id, token cap, or thinking posture is altered by a future caller or a stray env read → an unbounded or unexpected paid call. | Low | `MODEL_ID`, `MAX_OUTPUT_TOKENS`, `THINKING_CONFIG` are **module constants** inside `app/services/anthropic_client.py`, the only module permitted to import `anthropic` — **enabling condition:** enforced by the existing AST tree-scan in `tests/test_budget.py` (AC37), which also proves every SDK construction/call site lives lexically inside `generate_recipe`. No env var, request field, or prompt content can reach them. New unit assertions pin model, effort, thinking, `max_tokens`, timeout. | 13.3.1, 15.2.3 |
| **Information Disclosure** | Error responses · B1 | **I1.** A `max_tokens` truncation mid-JSON (the concrete risk if thinking shared the 8000-token budget) or any SDK exception surfaces an internal message, prompt fragment, or stack trace to the client. | Medium | Two layers. **Removed at source:** `THINKING_CONFIG = {"type": "disabled"}` keeps the whole 8000-token budget for the four-vibe response, so the truncation vector does not exist. **Contained if it ever does:** `app/errors.py`'s single error-envelope facade maps any unhandled exception to `{"error": {"code": "internal", "message": …, "requestId": …}}` — no SDK text, no prompt, no trace (unchanged; covered by `tests/test_errors.py`). | 16.5.1, 16.5.3 |
| **Information Disclosure** | `ImageMetrics` payload · B3 | **I2.** Part 3 changes what the numbers are and Decision B changes the field set — a regression could let pixel data, an array repr, or the filename into the prompt. | Medium | `recipe._build_user_prompt` still formats **only** `ImageMetrics` floats and three allowlisted enums; it never receives the RGB array (it takes the dataclass). The three existing privacy tests in `tests/test_recipe.py` (filename absent from both prompts; no `ndarray`; no `array(`) are retained **and extended** with an assertion that `sharpness_index` no longer appears — so the retirement is pinned positively, not by omission. | 14.2.3, 15.3.1 |
| **Information Disclosure** | Persisted results · B4 | **I3.** Retiring `sharpness_index` leaves a stale value in stored data or an inconsistent response shape. | Low | `ImageMetrics` is never persisted and is not part of `AnalysisResult` (ledger row 24; `app/db/schema.sql` has no metrics columns). Nothing to migrate or backfill; re-runs recompute from the stored blob, so old photos silently get the new method. | 15.3.1 |
| **Repudiation** | Audit trail · B1 | **R1.** A newly expensive operation with no attributable record. | Low | No new actor-attributable action. Existing events cover both paths unchanged: `photo.create` on `/analyze` and `analysis.rerun` (info on success, error on failure, `duration_ms` timed around the whole app-owned-plus-Claude pipeline) — `app/services/photos.py` / `app/services/rerun.py` through the `app/logging/__init__.py` facade, each carrying the opaque `user_id` and `photo_id`, never a filename or token. `tests/test_logging_redaction.py`'s event-set check (AC35) stays green unedited. | 16.2.1, 16.3.4, 16.2.5 |
| **Elevation of Privilege** | Stored photo blobs · B1 | **E1.** Threading a new field through the re-run path weakens or bypasses owner scoping. | Low | Ownership is checked **before** `rerun_analysis` (`photos.get_photo_for_owner`) and **again at write time** (`photos.add_result_version_evicting_oldest(owner_uid, …)`) — unchanged. The new `full_res` is derived inside `decode_image` from the caller's own already-owned blob and crosses no ownership boundary. `tests/integration/test_owner_isolation.py` remains the guard. | 8.2.1, 8.2.2, 8.3.1 |
| **Spoofing** | `/analyze`, re-run · B1 | **S1.** An unauthenticated actor reaches the newly-expensive CPU path. | Low | No new unauthenticated surface. `Depends(require_auth)` + `Depends(require_user_quota)` on `/analyze` (`app/routes/analyze.py`) and the auth guard + owner lookup on re-run (`app/routes/photos.py`) are unchanged — **this is the precondition keeping D1 at High rather than Critical**, since every trigger is attributable and throttled per-principal. | 7.2.1, 9.1.1, 2.4.1 |

### Step 3 — Severity rubric applied

- **High — D1.** Plausible vector (any signed-in user, one legal upload), high impact
  (process-wide OOM/stall in a single-process app). **Must be mitigated before ship** — it is, by
  construction plus a CI-gated invariant assertion.
- **Medium — D2, T1, T2, I1, I2.** Meaningful impact with a constrained vector, or limited impact
  with an easy vector. All mitigated.
- **Low — D3, T3, I3, R1, E1, S1.** Minor impact or remote likelihood; each has a named mechanism,
  mostly pre-existing and retained.

### Step 4 — Accepted risks / out of scope

- **`max` as the tile combiner is outlier-sensitive** — a specular edge or high-ISO noise in one
  tile can read "sharp" on a missed-focus frame. Accepted: the letter is qualitative, the choice
  is disclosed in the Q1 note, and a p90 combiner is the documented refinement path.
- **Sharpness is sampled, not exhaustive** — ~2.4 % of a 100 M-px frame. Accepted: sound for a
  frequency-band measurement, and it is what makes the memory bound constant. Clipping is
  deliberately *not* sampled for exactly this reason.
- **Clipping below 0.05 % renders as `0.0%`** because the prompt formats it `%.1f`. Accepted and
  disclosed in the Q1 note; widening the format is a prompt-shape change with no evidence behind it.
- **`_downscale` still copies at full resolution** (`Image.fromarray` on the full array) —
  pre-existing, unchanged, outside this feature's bound. Noted so D1's mitigation is not
  over-claimed: this bounds the *metric* pass, not every allocation in `decode_image`.
- **SDK `max_retries=2` is unpinned** (O4) — up to three billed calls per reservation and
  `timeout × 3` worst-case wall time. Pre-existing; recorded as a ledger row, not fixed here.
- **The event-loop blocking window gets longer** (≤ 3 s at 24 MP) — ledger row 15's
  `accepted:deploy-precondition` (threadpool dispatch) is amended, not discharged.
- **`POST /api/photos/{id}/rerun` still accepts unknown query params** (ledger row 16) —
  pre-existing, `accepted:defer`, restated in the input-surface table.
- **Model-quality regression from Opus 4.8 → Sonnet 5 with thinking off** is not machine-testable
  here (no key in CI). Verified by the operator's live call and recorded in the PR description;
  not claimed as an acceptance criterion.

### Threat-model diagram (Mermaid DFD)

```mermaid
flowchart TD
    user["👤 Signed-in user<br/>(browser)"]
    anthropic["☁ Anthropic API<br/>Claude Sonnet 5"]

    subgraph browser["Trust boundary B5: browser DOM"]
        spa("app.js SPA — analyzing panel<br/>⚠ T2 untrusted filename sink<br/>displayFileName clamp")
    end

    subgraph server["Trust boundary B1/B2: FastAPI process (SINGLE process)"]
        edge("middleware.py<br/>Tier-1 IP + Tier-2 uid throttle")
        auth("require_auth / require_user_quota<br/>S1 · E1")
        route("routes/analyze.py · routes/photos.py rerun")
        decode("decode.py — 50MB cap · 100M px cap<br/>⚠ B2 untrusted bytes to native decoders")
        metricsfull("metrics.compute_full_res_metrics<br/>⚠⚠ D1 HIGH — bounded by construction<br/>3x3 512px tiles, max · 1M-px clip chunks")
        metrics("metrics.compute_metrics<br/>downscaled aggregates")
        recipe("recipe.py — prompt = 12 numbers + 3 enums")
        client("anthropic_client.py<br/>MODEL_ID · THINKING_CONFIG disabled<br/>timeout 60s / 30s — T3 · D2")
        budget("budget.py — daily call cap")
        errors("errors.py — safe envelope · I1")
    end

    db[("SQLite var/lightnotes.db<br/>photos · results")]
    blobs[("var/photos/uid/<br/>image blobs")]
    logs[("structlog to stdout · R1")]

    user -- "multipart upload + Bearer token" --> spa
    spa -- "POST /analyze (file, focal, light, photo_type)" --> edge
    edge -- "throttled request" --> auth
    auth -- "verified uid" --> route
    route -- "raw upload bytes" --> decode
    decode -- "FULL-RES array, transient ⚠ D1" --> metricsfull
    metricsfull -- "3 bounded numbers" --> metrics
    decode -- "downscaled 1024px array" --> metrics
    metrics -- "ImageMetrics, 12 floats" --> recipe
    recipe -- "prompt: numbers + enums only" --> client
    client -- "reserve one call" --> budget
    client -- "HTTPS ⚠ B3 outbound paid call" --> anthropic
    anthropic -- "RecipeResponse, structured" --> client
    route -- "blob write, then rows" --> blobs
    route -- "photos + results rows" --> db
    route -- "uid, photo_id, outcome, duration_ms" --> logs
    route -- "failure" --> errors
    errors -- "safe envelope, no internals" --> spa
    spa -- "static headline + clamped filename ⚠ T2" --> user
```

### Copy-paste visualization prompt

```text
You are producing a threat-model diagram. Below is the complete asset list, trust-boundary
list, and STRIDE threat table for one feature. No additional context is available beyond what
is in this prompt.

FEATURE: "feature-4-sonnet-panel-sharpness" in LightNotes — a personal-use, SINGLE-PROCESS
Python 3.12 / FastAPI web app that turns an uploaded photo (RAW NEF/CR3/ARW/DNG or JPEG/PNG)
into a Claude-written Lightroom editing letter. It computes objective image metrics locally and
sends ONLY derived numbers (never image bytes, never the filename) to the Anthropic API. It runs
on localhost with a local Firebase Auth emulator, SQLite, and a local filesystem blob store. The
feature makes three changes: (1) swaps the Claude model from claude-opus-4-8 to claude-sonnet-5
and sets the thinking posture EXPLICITLY to disabled (omitting the parameter would silently
enable adaptive thinking on Sonnet 5); (2) replaces a looping status ticker in the frontend with
a static panel and renders the untrusted upload filename as its own DOM element; (3) measures
image sharpness and highlight/shadow clipping on FULL-RESOLUTION pixels (previously they were
measured on a 1024px downscale that destroyed the signal), under a sampling scheme whose peak
memory is a CONSTANT independent of source image size.

ASSETS:
- The single app process's CPU and RAM budget during POST /analyze and
  POST /api/photos/{id}/rerun — newly exercised at full image resolution.
- The full-resolution decoded pixel array — transient in memory, never persisted.
- The untrusted upload filename (browser File.name) — newly rendered as its own DOM element.
- The outbound Claude request configuration (model id, thinking posture, max output tokens,
  effort level, per-call timeout).
- The ImageMetrics payload (12 floats) — the only data crossing the device-to-Anthropic boundary.
- The Anthropic API key and the daily-call budget counter — a paid, exhaustible resource.
- The static frontend bundle (app.js) served to every browser.

TRUST BOUNDARIES:
- B1: Browser <-> FastAPI (/analyze, /api/*) — authenticated with a Firebase-emulator ID token.
- B2: FastAPI <-> native image decoders (Pillow, rawpy/LibRaw) — untrusted bytes into native code.
- B3: App <-> Anthropic API — outbound TLS, paid, third-party.
- B4: App <-> local filesystem (SQLite database + image blob directory).
- B5: Server-rendered data <-> browser DOM — the new filename sink.

STRIDE TABLE (category | asset/boundary | attack vector | severity | mitigation with concrete
mechanism and its enabling condition):

1. DENIAL OF SERVICE | app process CPU and RAM, B1 | HIGH-severity headline threat: a signed-in
user uploads a legal image at or near the 100,000,000-pixel cap. An UNBOUNDED full-resolution
metric pass materializes a float64 luma array (~800 MB) plus three channel copies and slice
temporaries — multiple GB per request in a single-process app, causing an out-of-memory kill or
a stall for every other user. Cheaper repeat vector: POST /api/photos/{id}/rerun on an
already-stored large photo, requiring no upload at all. | HIGH | The full-resolution pass never
materializes a full-frame buffer: (a) SHARPNESS_TILE_PX=512 and SHARPNESS_TILE_GRID=3 in
app/services/metrics.py; the _tile_bounds() helper is the only producer of slice extents and
clamps each tile to min(512, dimension), so at most 9 tiles of 512x512 pixels are ever examined;
(b) CLIP_CHUNK_PIXELS=1,000,000 — _clipping_percentages() computes luma only on row bands of that
size while accumulating an EXACT whole-frame clipping census; (c) enabling condition, asserted: a
NON-PERF, CI-GATED test instruments _compute_luma over a 12-megapixel array and asserts the
largest observed buffer is <= max(512^2, 1,000,000) pixels AND strictly less than the frame size
— non-perf specifically because the CI merge gate runs pytest with -m "not perf" and would
otherwise skip the only guard on a High-severity threat; (d) a perf-marked peak-RSS test at the
100M-pixel cap with a 256 MB budget, run locally; (e) retained upstream bounds in
app/services/decode.py: a 50 MB read-time byte cap enforced during the streamed read, a
header-metadata pixel-count check before decode, and Pillow's own decompression-bomb guard;
(f) retained anti-automation: an IP-keyed edge throttle and a per-user-id post-auth throttle
(in-process counters, adequate because the app is single-process with no load balancer, so no
forwarded-header IP derivation is required) plus a configurable daily Claude-call cap.
| ASVS 15.2.2, 5.2.1, 5.2.6 (L3), 2.4.1

2. DENIAL OF SERVICE | outbound Claude call, B3 | A slow or hanging third-party generation call
ties up a request worker for the whole timeout; adaptive thinking (the default if the thinking
parameter were omitted on Sonnet 5) would raise latency into the tighter 30-second re-run bound.
| MEDIUM | An explicit per-call timeout on every SDK call (60s default, 30s for re-run) in
app/services/anthropic_client.py. Enabling condition: those bounds only keep holding because
THINKING_CONFIG = {"type": "disabled"} is passed EXPLICITLY — omitting the parameter on Sonnet 5
silently enables adaptive thinking against timeouts tuned for no thinking. Asserted by a unit
test on the exact kwarg plus a test that introspects the real, unmocked SDK method signature, so
the MagicMock-based assertions cannot pass vacuously. Residual accepted risk: the SDK's default
max_retries=2 makes worst-case wall time timeout x 3. | ASVS 15.2.2, 4.1.1

3. DENIAL OF SERVICE | browser, B5 | The 750 ms completion-backstop interval keeps firing after
the analyzing stage ends or survives component unmount, burning cycles and leaking a timer.
| LOW | The interval body's first statement remains an early return when the stage is not
'analyzing', and componentWillUnmount still clears it — both in app/static/app.js; asserted by a
source-level structural test that also confirms the interval still calls the completion gate.
| ASVS 15.2.2

4. TAMPERING | full-resolution pixel array, B2 | A pathological image geometry (1xN, Nx1, 1x1, or
an aspect ratio that rounds a chunk row-count to zero) drives the tile and chunk arithmetic to an
empty slice, a negative extent, or a division by zero — crashing the request or producing a
silently wrong metric. | MEDIUM | _tile_bounds() clamps each tile to min(512, dimension) and
returns a single position when the span is zero, deduplicating positions through a set;
_clipping_percentages() uses max(1, CLIP_CHUNK_PIXELS // max(width, 1)) rows per band; the census
denominator is read from the array shape, never from attacker-supplied header metadata. All in
app/services/metrics.py. Verified by hand-picked degenerate-shape unit tests plus a Hypothesis
property test over generated shapes asserting every returned slice is non-empty and in bounds.
| ASVS 2.2.1, 15.3.5

5. TAMPERING | untrusted filename, B5 | A filename containing bidirectional-override code points
(Trojan-Source class), control characters, or thousands of characters is rendered as its own
element on the analyzing panel — visually spoofing the surrounding UI or destroying layout during
a 5-60 second wait. | MEDIUM | A new displayFileName() helper in app/static/app.js strips
non-printable and bidirectional-override code points, collapses whitespace, caps at 64 characters
with an ellipsis, and falls back to a fixed string when empty. Enabling condition: the value is
rendered as a React text child and dangerouslySetInnerHTML appears nowhere in the bundle
(asserted by a source-level test), so HTML/JS injection is structurally impossible and this
control addresses spoofing and layout only. The server-side sanitize_filename() anchored
allowlist remains the authoritative control for the stored and returned name.
| ASVS 1.2.1, 3.2.2, 5.4.1, 2.2.2

6. TAMPERING | outbound request configuration, B3 | The model id, output-token cap, or thinking
posture is altered by a future caller or a stray environment read, producing an unbounded or
unexpected paid call. | LOW | MODEL_ID, MAX_OUTPUT_TOKENS, and THINKING_CONFIG are module
constants inside app/services/anthropic_client.py — the only module permitted to import the
anthropic package. Enabling condition: that exclusivity is enforced by an existing AST tree-scan
test which also proves every SDK construction and call site lives lexically inside one function,
so no sibling function can skip the constants or the budget reservation. No environment variable,
request field, or prompt content can reach them. New unit assertions pin model, effort, thinking,
max_tokens, and timeout. | ASVS 13.3.1, 15.2.3

7. INFORMATION DISCLOSURE | error responses, B1 | A max_tokens truncation mid-JSON (the concrete
risk if thinking shared the 8000-token output budget) or any SDK exception surfaces an internal
message, prompt fragment, or stack trace to the client. | MEDIUM | Two layers. Removed at source:
disabling thinking keeps the entire 8000-token budget for the four-vibe structured response, so
the truncation vector does not exist. Contained if it ever does: a single centralized
error-envelope facade (app/errors.py) maps any unhandled exception to a fixed
{error: {code, message, requestId}} shape with no SDK text, prompt content, or stack trace.
| ASVS 16.5.1, 16.5.3

8. INFORMATION DISCLOSURE | ImageMetrics payload, B3 | The change alters both what the numbers are
and the field set (one field is retired), so a regression could let pixel data, an array repr, or
the filename into the outbound prompt. | MEDIUM | The prompt builder receives only the metrics
dataclass (plain floats) and three allowlisted enum strings — it never receives the pixel array.
Three existing privacy tests (filename absent from both prompts; no 'ndarray'; no 'array(') are
retained and extended with a positive assertion that the retired field name no longer appears, so
the retirement is pinned positively rather than by omission. | ASVS 14.2.3, 15.3.1

9. INFORMATION DISCLOSURE | persisted results, B4 | Retiring a metric field leaves a stale value
in stored data or an inconsistent response shape. | LOW | Metrics have never been persisted and
are not part of the stored result object; the database schema has no metrics columns. Nothing to
migrate; re-runs re-decode the stored blob and silently get the new method. | ASVS 15.3.1

10. REPUDIATION | audit trail, B1 | A newly expensive operation with no attributable record.
| LOW | No new actor-attributable action is introduced. Existing structured events already cover
both paths — a photo-create event on the analyze route and a re-run event (info on success, error
on failure, with a duration in milliseconds around the whole pipeline) — emitted through one
logging facade, each carrying only an opaque user id and photo id, never a filename or token.
| ASVS 16.2.1, 16.3.4, 16.2.5

11. ELEVATION OF PRIVILEGE | stored photo blobs, B1 | Threading a new field through the re-run
path weakens or bypasses owner scoping. | LOW | Ownership is checked before the re-run
orchestration runs and re-verified at write time by a function whose first parameter is the owner
id; the new value is derived inside the decode step from the caller's own already-owned blob and
crosses no ownership boundary. | ASVS 8.2.1, 8.2.2, 8.3.1

12. SPOOFING | analyze and re-run routes, B1 | An unauthenticated actor reaches the newly
expensive CPU path. | LOW | No new unauthenticated surface: both routes keep their existing
authentication dependency and per-user quota gate. This is the precondition that keeps the
HIGH-severity denial-of-service threat at High rather than Critical, since every trigger is
attributable and throttled per principal. | ASVS 7.2.1, 9.1.1, 2.4.1

Render this as an OWASP Threat Dragon diagram. Output either (a) valid Threat Dragon JSON
importable at app.threatdragon.com, or (b) a labeled data flow diagram with trust boundaries if
JSON is not feasible. No additional context is available beyond what is in this prompt.
```

---

## ASVS Compliance

**Scope note.** ASVS scope here is **this change set**. Chapters already reconciled and waived in
features 1–3 (no deployed environment, no real users, local simulation) remain in force and are
not re-litigated.

**Triggered chapters:** V1 (Encoding & Sanitization), V2 (Validation & Business Logic), V3 (Web
Frontend Security), V4 (API & Web Service), V5 (File Handling), V8 (Authorization), V12 (Secure
Communication), V13 (Configuration), V15 (Secure Coding & Architecture), V16 (Security Logging &
Error Handling).

**`n/a` for this change:** V6 (Authentication — no credential/identity surface change), V7
(Session Management — unchanged), V9 (Self-contained Tokens — unchanged verification path), V10
(OAuth/OIDC — unchanged), V11 (Cryptography — nothing encrypted, hashed, or signed by this
feature), V14 (Data Protection — **no new stored or sensitive field**), V17 (WebRTC — none).

**In-scope L3 items (one, deliberately):**
- **5.2.6 — pixel-flood guard.** Justified because image-driven resource exhaustion is this
  feature's *central* threat, not a peripheral one. Already implemented as `MAX_IMAGE_PIXELS` +
  `Image.MAX_IMAGE_PIXELS` + `_reject_if_over_pixel_cap` at header-read time; this change
  **retains** it and adds the second-layer bound (D1's mechanisms) that makes an image *at* the cap
  safe rather than merely capped.

**Waivers** (L1/L2 code/config items genuinely N/A here):
- `{id: 5.4.3, reason: "AV-scan untrusted files — personal-use local app; uploaded bytes are never re-served as executable or downloadable content, only decoded to pixels and stored in a gitignored local blob directory. Carried forward from feature-2."}`
- `{id: 16.4.2, reason: "Tamper-protected logs — structlog→stdout only; no deployed log sink exists (CLAUDE.md Observability). Carried forward from feature-1; unchanged by this feature."}`
- `{id: 16.4.3, reason: "Ship logs to a separate system — same as 16.4.2; deferred with the deploy PR."}`
- `{id: 3.4.1, reason: "HSTS — localhost-only app served over HTTP by uvicorn; the header lands with the deploy PR (finding-ledger deploy-precondition). Carried forward."}`
