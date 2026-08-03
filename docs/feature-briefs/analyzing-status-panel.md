# Feature brief — Sonnet model swap, static analyzing panel, full-res sharpness

> **Line numbers in this brief are as of commit `1618183` (2026-07-23).** Locate every
> reference by its **symbol name** (function, constant, test name) rather than its line
> number — earlier runs in this sequence modify several of these files, so the numbers
> drift even though the symbols do not. If a symbol is genuinely gone, that is a signal
> the brief needs re-auditing, not a licence to guess.


Status: **not started** — a brief for a future pipeline run, not an approved plan.
Feed this to `requirements-elicitation` (optional) then `planning`; the planning
agent owns turning it into `.pipeline/plan.md` with acceptance criteria.

Three independent changes, shippable in one run:

1. **Backend** — swap the Claude model from Opus to Sonnet, keeping `effort: "medium"`.
   Touches `app/services/anthropic_client.py` plus its test and the docs that name
   the model. The prompt, the metrics, and the `/analyze` contract do not change.
2. **Frontend** — replace the looping analyzing ticker with a static panel.
   Touches `app/static/app.js` plus the tests that assert over it. No backend change.
3. **Metrics** — measure sharpness and highlight clipping before the downscale, so
   they stop being measured on data that no longer contains the answer. Touches
   `app/services/decode.py` and `app/services/metrics.py`. Prompt shape unchanged.

Deliberately **not** in this run: the deeper analysis-accuracy work (EXIF, the
gray-world white-balance assumption, the mid-gray exposure target). That is
[analysis-accuracy.md](analysis-accuracy.md) — it changes what the prompt contains
and what the UI asks for, so it wants its own scoping.

---

# Part 1 — Model: Opus → Sonnet

## The change

[`app/services/anthropic_client.py:23`](../../app/services/anthropic_client.py#L23):

```python
MODEL_ID = "claude-sonnet-5"   # was "claude-opus-4-8"
```

`output_config={"effort": "medium"}` at
[line 79](../../app/services/anthropic_client.py#L79) **stays as-is** — it is already
`medium` and Sonnet 5 supports the full `low`/`medium`/`high`/`xhigh`/`max` ladder.

Everything else about the call is compatible and needs no edit: `messages.parse()`
with `output_format=RecipeResponse` (structured outputs are supported on Sonnet 5),
no sampling parameters, no assistant prefill, no `budget_tokens`. None of the usual
migration blockers apply to this codebase.

## The one real trap: thinking is on by default

This is the only part of the swap that is not a string change.

The current docstring at
[anthropic_client.py:49-51](../../app/services/anthropic_client.py#L49-L51) says:

> Thinking is intentionally omitted (Opus 4.8 runs without thinking when omitted,
> favoring latency for this single-call use case).

**That reasoning inverts on Sonnet 5.** Omitting the `thinking` parameter runs
*adaptive thinking* on Sonnet 5, where on Opus 4.8 it meant no thinking. Two
consequences:

1. **Latency rises** — the opposite of what the comment says the code optimizes for.
   `/analyze` has a 60 s outbound bound and re-run a 30 s bound
   ([anthropic_client.py:28](../../app/services/anthropic_client.py#L28),
   `rerun.RERUN_TIMEOUT_SECONDS`). The 30 s re-run bound is the tighter risk.
2. **`MAX_OUTPUT_TOKENS = 8000` now covers thinking *and* the response.** The
   four-vibe letter is a large structured payload; sharing that cap with thinking
   tokens can truncate it.

**Required decision, to be made explicitly rather than by omission — recommended:
preserve current behavior by passing `thinking={"type": "disabled"}`.** That keeps
latency and the 8000-token budget behaving as they do today, and `disabled` is
accepted on Sonnet 5 at any effort (the effort-gating restriction is an Opus 5
rule, not a Sonnet 5 one). Whichever way it goes, replace the stale Opus rationale
in the docstring — leaving it is worse than either option, because the next reader
will believe thinking is off when it isn't.

If instead adaptive thinking is kept on deliberately, raise `MAX_OUTPUT_TOKENS`
and re-check both timeouts against a real timed call before merging.

## Cost

Sonnet 5 is $3 / $15 per MTok versus Opus's $5 / $25, with introductory pricing of
$2 / $10 through **2026-08-31**. The `LIGHTNOTES_DAILY_CLAUDE_CALL_CAP` bill-protection
control counts *calls*, not tokens, so it needs no adjustment — the same cap now
bounds a smaller worst-case spend.

Token counts should be roughly unchanged: Sonnet 5 uses the same tokenizer family as
Opus 4.7/4.8, so this is not a re-baselining migration.

## Files to update

- [`app/services/anthropic_client.py:23`](../../app/services/anthropic_client.py#L23) — `MODEL_ID`
- [`app/services/anthropic_client.py:49-51`](../../app/services/anthropic_client.py#L49-L51) — the stale thinking rationale (see above)
- [`tests/test_anthropic_client.py:50-57`](../../tests/test_anthropic_client.py#L50-L57) — asserts `call_kwargs["model"] == "claude-opus-4-8"`; the docstring names the model too
- [`README.md:29`](../../README.md#L29) — "External integration: Anthropic Claude (`claude-opus-4-8`)"
- [`system_architecture.md`](../../system_architecture.md) — lines 70, 128 (Mermaid node label), 211

Leave `docs/decisions/feature-1-core-flow-ui/` alone — those are historical
decision records for a shipped feature, not live documentation.

**Unrelated docs nit, batched here because this run already updates two live docs:**
[`CLAUDE.md:41`](../../CLAUDE.md#L41) cites `.pipeline/interventions.md` as the
record for the feature-3 design deviation, but `.pipeline/` is gitignored
([.gitignore:219](../../.gitignore#L219)) — the path is empty in any fresh clone.
The same sentence already points at the root README's "Scope & design decisions
(Feature 3…)" section, which *is* committed, so nothing is lost; drop the dangling
`.pipeline/` citation and keep the README pointer. CLAUDE.md is otherwise untouched
by this run — it names neither the model nor the spinner.

## Acceptance criteria (Part 1)

1. Every Claude call uses `claude-sonnet-5` at `effort: "medium"`, and a test asserts it.
2. The thinking posture is set **explicitly** in code, not left to the parameter default,
   and the docstring states the actual behavior on Sonnet 5.
3. If adaptive thinking is enabled, a real timed `/analyze` and a real timed re-run both
   complete inside their existing timeouts without a `max_tokens` truncation.
4. No change to `SYSTEM_PROMPT`, `_build_user_prompt`, `RecipeResponse`, or the `/analyze` contract.
5. Every live doc naming the model is updated; `make test` passes at the coverage threshold.

---

# Part 2 — Static analyzing panel

Scope: **frontend only** (`app/static/app.js`) plus the tests that assert over it.
No backend, schema, prompt, or Claude-call change. Nothing in `app/services/` moves.

---

## Problem

While `/analyze` is in flight the spinner shows a text feed driven by
[`STATUS`](../../app/static/app.js#L343) — six strings advanced every 750 ms by
`this._statusTicker` ([app.js:1104](../../app/static/app.js#L1104)) modulo the
array length, with a `1 / 6 … 6 / 6` counter rendered underneath by
[`renderAnalyzingBoxContent`](../../app/static/app.js#L1840).

The counter reads as progress but is not progress. Three concrete defects:

1. **It loops.** `(s.step + 1) % STATUS.length` wraps, so a call slower than
   4.5 s shows `6 / 6` and then `1 / 6` again. A counter that goes backwards is
   worse than no counter.
2. **The steps are not connected to anything.** No step corresponds to a real
   phase boundary. The frontend has exactly one observable event during this
   window — the `fetch` settling. Decode, metrics, and the Claude call all happen
   server-side inside that single request, and nothing is streamed back.
3. **At least one step is factually false.** `'Checking noise at 100%…'`
   describes work the app does not do: there is no noise metric in
   [`ImageMetrics`](../../app/services/metrics.py#L68), and metrics never run at
   100% — they run on a downscaled array (`decode.py`'s `_downscale`, long edge
   capped by `TARGET_LONG_EDGE_PX`). `'Tracing edges & detail…'` is a loose
   gloss on the Laplacian-variance sharpness pass; the rest are approximately
   true but arbitrarily ordered.

## Desired behavior

One **static** headline — **"Analyzing uploaded image"** — followed by a **static
list** of what is actually being examined. Both shown at once, for the whole
duration of the stage: no cycling, no counter, no `{file}` interpolation in the
headline (the operator asked for this exact wording; the filename is already
visible elsewhere on the analyzing screen). The list is honest: it names the four
metric families the backend really computes and really sends.

The four families, verbatim from what
[`_build_user_prompt`](../../app/services/recipe.py#L120) sends:

| Family | Actually sent to Claude |
| --- | --- |
| Exposure | `mean_luma`, `ev_offset`, `clipped_highlights_pct`, `clipped_shadows_pct` |
| Contrast | `global_contrast`, `dynamic_range` |
| White balance | `r_g_ratio`, `b_g_ratio`, `warm_cool`, `tint_gm`, `cct_hint_kelvin` |
| Sharpness | `lap_var`, `sharpness_index` |

Sketch (wording is the implementing agent's to refine against the design tokens):

```
        [ spinner ]

    Analyzing uploaded image

    Looking at
      · Exposure — brightness, clipping in the highlights and shadows
      · Contrast — the tonal spread across the frame
      · White balance — the color cast and how warm or cool it reads
      · Sharpness — edge detail and where focus falls

    nothing leaves your device
```

The headline text is fixed. The four list labels are fixed (they must match the
metric families); their trailing plain-English glosses are the implementing agent's
to refine against the design's voice.

Design constraints that already exist and must survive:

- **The auto-advance to results is non-negotiable.** The behavior where a finished
  analysis pulls the results up on its own — `_tryFinalizeAnalysis` plus the
  `flushSync` commit — is explicitly wanted and must not regress. See "The one real
  trap" below: it is the thing this change is most likely to break.
- **Ledger row folded in (operator decision, this run): the sign-out session-reset
  parity fix.** [docs/finding-ledger.md](../finding-ledger.md) records that sign-out's
  state reset is a drifted parallel copy of initial state, with
  `pendingFileName`/`vibe`/`signIdx` surviving sign-out, and prescribes *"shared
  session-reset constant + parity test, next frontend task."* **This is that task**, and
  it collides head-on with the `pendingFileName` decision below — resolve them together.
  Verified drift: `this.state = {...}` (initializer, ~app.js:812-820) declares
  `pendingFileName`, `vibe`, and `signIdx`; the sign-out `setState` (~app.js:1135-1146,
  the `else` branch of the auth-state handler) omits all three, so they survive into the
  next sign-in — possibly a different account on a shared machine, which is the comment's
  own stated concern. Extract one shared session-reset constant used by both sites and add
  a field-parity test between them. The other three "next frontend task" ledger rows
  (`AuthorizedImage` object-URL leak, rerun/thumbnail re-download cache, frontend dedup
  batch) are **deliberately NOT in this run** — they are adjacent cleanup, not collisions,
  and the dedup row explicitly wants a visual-regression net that does not exist yet.
- `state.pendingFileName` becomes **dead state** once `{file}` interpolation goes.
  Verified: its only read is [app.js:1843](../../app/static/app.js#L1843) — the very
  line this change removes. It is written at [816](../../app/static/app.js#L816)
  (init) and [1268](../../app/static/app.js#L1268) (on file pick), and read nowhere
  else. Either remove all three sites or give it a deliberate new use (e.g. showing
  the filename elsewhere on the analyzing screen); do not leave a write-only field.
- `nothing leaves your device` stays on the bottom line — it currently shares
  that line with the `1 / 6` counter via `FORMAT_LINE_STYLE`, so removing the
  counter means re-forming that line, not deleting it.
- `prefers-reduced-motion` is honored through `withMotion(...)` /
  `buildSpinner(reduced)`. `STATUS_TEXT_STYLE` carries an infinite
  `kfPulse` animation — a now-permanent block of text pulsing forever is worse
  than the cycling text was. **Decide deliberately whether the static block
  pulses at all**; the recommendation is that the headline may keep a gentle
  pulse and the list does not.
- The visual language is the design's (`design/`, `.pipeline/design-spec.md`).
  This is a content/behavior change inside an existing component, not a
  redesign of the analyzing box.

## The one real trap

`this._statusTicker` is **not** only a text ticker. Since feature-3 T4 it also
carries the bounded self-heal backstop that re-checks the completion gate:

```js
this._statusTicker = setInterval(function () {
  if (self.state.stage !== 'analyzing') return;
  self.setState(function (s) { return { step: (s.step + 1) % STATUS.length }; });
  self._tryFinalizeAnalysis();          // <-- the backstop
}, 750);
```

Deleting the interval along with the cycling text would silently remove the
guard against a complete-but-not-committed result being stranded on the spinner
— the exact class of bug feature-3 shipped this to prevent.

**Required approach: keep the 750 ms interval and its `_tryFinalizeAnalysis()`
call; remove only the `setState` that advances `step`.** The interval survives as
a pure backstop. Rename it (`_analyzeBackstopTicker` or similar) so the next
reader doesn't re-derive this, and move the comment's emphasis onto the backstop
role now that there is no text to tick.

Also retire, don't strand:
- `STATUS` and `state.step`. **`step` has seven sites, not one** — verified:
  assigned at [814](../../app/static/app.js#L814) (init),
  [1137](../../app/static/app.js#L1137), [1238](../../app/static/app.js#L1238),
  [1267](../../app/static/app.js#L1267), [1430](../../app/static/app.js#L1430)
  (all `step: 0` resets), advanced at [1106](../../app/static/app.js#L1106), and read
  at [1842](../../app/static/app.js#L1842). Removing only the initializer leaves five
  live writes to a field nothing reads. Also drop the `step:` note in the state
  comment at [777](../../app/static/app.js#L777).
- [`MIN_ANALYZE_ANIMATION_MS`](../../app/static/app.js#L350) **stays** — it is
  enforced by an independent one-shot timer, not the ticker. Its comment
  currently justifies 1400 ms as "~2 STATUS steps at 750ms"; that rationale dies
  with the ticker, so re-justify the floor on its own terms (it exists so a fast
  response doesn't flash past the animation) rather than editing the number.

## Tests that will fail and must be updated

Both lanes assert on the current behavior at the source/DOM level — neither is
incidental, so treat updating them as part of the change, not cleanup.

- [`tests/integration/test_static_frontend.py:462`](../../tests/integration/test_static_frontend.py#L462) —
  asserts the ticker body contains `step: (s.step + 1) % STATUS.length` and that
  it appears *before* `self._tryFinalizeAnalysis();`. The ordering assertion
  becomes meaningless once the `step` advance is gone. **Replace it with an
  assertion that the interval still calls `_tryFinalizeAnalysis()`** — that is
  the property actually worth protecting, and it must not be dropped.
- [`tests/integration/test_static_frontend.py:386`](../../tests/integration/test_static_frontend.py#L386) —
  lists `"STATUS.length"` among required source markers. Swap for a marker of the
  new static panel.
- [`e2e/analyze-handoff.spec.js`](../../e2e/analyze-handoff.spec.js) — six
  assertions on `getByText('Opening photo.jpg…')` (lines 81, 118, 146, 150, 171,
  175) as the spinner-visible / spinner-gone probe. Re-point at the new static
  headline. **This makes those specs stronger:** today the probe text disappears
  on its own after 750 ms, so every `toHaveCount(0)` assertion can pass for the
  wrong reason. A static headline that is present for exactly the analyzing
  stage is a sound probe.

## Out of scope (state explicitly; do not let it creep in)

- **Real per-phase progress.** It would require streaming or a status endpoint
  from `/analyze`, i.e. a backend protocol change. If wanted, that is its own
  feature with its own threat-model pass — not this one.
- The re-run spinner on the photo-detail screen
  ([app.js:2171](../../app/static/app.js#L2171), `'Re-running analysis…'`) is
  already a single static string and needs no change. Reuse its wording register
  for consistency.
- Prompt, metrics, model, and the `/analyze` contract are untouched.

## Acceptance criteria (starting set — planning to finalize)

1. During `stage === 'analyzing'` the status region renders the static headline
   **"Analyzing uploaded image"** plus a static list of the four metric families,
   and never mutates its text for the duration of the stage.
2. No `n / m` counter is rendered anywhere in the analyzing box.
3. A completed analysis still advances to the results screen on its own, with no
   user action — the existing auto-finalize behavior is unchanged.
3. Every listed item corresponds to a field group actually present in
   `ImageMetrics` and actually sent by `_build_user_prompt` — no claim about work
   the app does not perform (the `'Checking noise at 100%…'` class of defect).
4. The 750 ms interval still calls `_tryFinalizeAnalysis()` while analyzing, and a
   test asserts it.
5. `nothing leaves your device` remains visible during analyzing.
6. Under `prefers-reduced-motion: reduce`, the analyzing box runs no animation —
   matching the current `withMotion`/`buildSpinner(reduced)` contract.
7. `make test` and `make e2e` pass; coverage holds at the project threshold.

---

# Part 3 — Measure sharpness and clipping before the downscale

Scope: **`app/services/decode.py` + `app/services/metrics.py`** and their tests. The
prompt template, the `ImageMetrics` field list, and the `/analyze` contract are
unchanged — the same 13 numbers go to Claude, computed from better data.

## Problem

[`_downscale`](../../app/services/decode.py#L181) resamples every upload to a
1024 px long edge, and **every** metric runs on that array. For exposure, contrast,
and white balance that is harmless — those are statistical aggregates over pixel
values, and LANCZOS resampling is a weighted average that preserves means. For two
metrics it is not:

**Sharpness.** `lap_var` is the variance of a discrete Laplacian — it measures
high-frequency energy, which is exactly the band resampling 6000 px → 1024 px
discards. At 1024 px it is not measuring focus; it is measuring how much edge
detail the *scene* contains at 1024 px. A tack-sharp photo of a blank wall scores
low; a slightly soft photo of foliage scores high. Gross motion blur and bad
defocus still register (they span many pixels at any scale), but the distinction
users actually care about — tack sharp vs. missed focus — lives entirely in the
discarded frequencies.

**Highlight clipping.** `clipped_highlights_pct` counts `L >= 250`. Downscaling
averages a blown pixel with its unblown neighbours, so small specular highlights
fall below the threshold and disappear. Broad blown regions survive (interior
pixels still average near 255), scattered speculars on skin or water do not. The
metric systematically **undercounts**, and only in the fine-detail case.

Claude never sees the photo, so it takes both numbers at face value and renders
them as confident prose. A high `sharpness_index` on a busy scene becomes "your
focus looks crisp" whether or not it does.

## Constraint: do not simply move the pass to full resolution

[decode.py:30-32](../../app/services/decode.py#L30-L32) states that the downscale
exists to "bound CPU/RAM for the metric pass regardless of the source image's
size." A naive full-frame Laplacian re-opens precisely that guard. At the
`MAX_IMAGE_PIXELS = 100_000_000` cap, float64 luma alone is ~800 MB, and
[`_laplacian`](../../app/services/metrics.py#L186) adds an edge-padded copy plus
several slice temporaries on top — multiple GB on a single request, on a route any
signed-in user can reach. **This would be a self-inflicted DoS vector, and the
STRIDE pass must treat it as one.**

## Required approach

**Sharpness — bounded full-resolution tiles.** Sharpness needs the frequency band,
not every pixel; any full-res region preserves it. Sample a fixed grid of
full-resolution crops (a 3×3 grid of 512×512 tiles is a reasonable starting point)
and compute `lap_var` across them. Memory is bounded by a constant regardless of
source size, and the frequency content is intact.

Two design points for planning to settle:

- **How tiles combine into one `lap_var`.** Taking the max across tiles tracks "is
  anything in this frame sharp", which is closer to what a photographer means than
  a frame-wide average — a portrait with a sharp subject and soft background should
  not read as soft. Whatever is chosen, document the reasoning; it is the crux of
  the metric's meaning.
- **`sharpness_index` normalization.** Today it divides `lap_var` by the long edge,
  which after downscale is 1024 for essentially every upload — a constant divisor
  doing no work except on sub-1024 px images. With tiles the tile size is fixed, so
  the normalization becomes fully redundant. Either give it a real definition or
  retire the field. **Retiring it is a prompt-shape change** with a verified
  five-file footprint: [`metrics.py:92`](../../app/services/metrics.py#L92)
  (`ImageMetrics` field), [`metrics.py:182-183`](../../app/services/metrics.py#L182-L183)
  (computation), [`recipe.py:141`](../../app/services/recipe.py#L141) (prompt line),
  and [`tests/test_metrics.py`](../../tests/test_metrics.py) lines 126, 137, 231, 247.
  All move together or the suite breaks.

**Clipping — full-res single pass, no intermediates.** `np.count_nonzero(luma >= 250)`
over the full-res luma is one pass with a bounded temporary. If even that is too
much at the pixel cap, compute it over the same tile grid and state the sampling
in the metric's docstring. Apply the identical treatment to `clipped_shadows_pct`
for symmetry.

## Ordering constraint and blast radius

Both metrics must be computed from the decoded array **before**
[`decode_image`](../../app/services/decode.py#L121) returns — line 137 is
`return DecodedImage(rgb=_downscale(rgb), source_extension=extension)`, which
discards the full-res array inline. The full-res data does not survive the function
today, so this is a change to `decode.py`'s shape, not only to `metrics.py`. Keep
the full-res array from escaping into long-lived state; compute, keep the numbers,
drop the pixels.

**Both call sites move together** — verified, there are exactly two:

- [`analyze.py:172-173`](../../app/routes/analyze.py#L172-L173) — the `/analyze` path
- [`rerun.py:98-99`](../../app/services/rerun.py#L98-L99) — the re-run path

Both do `decode_image(...)` then `compute_metrics(decoded.rgb)`. Whatever carries the
new full-res numbers (a field on `DecodedImage`, a second return value, a changed
`compute_metrics` signature) must be threaded through both.

**Test blast radius is larger than the app blast radius.** `compute_metrics(rgb)` is
called directly **16 times in [tests/test_metrics.py](../../tests/test_metrics.py)**
and 3 times in [tests/integration/test_analyze.py](../../tests/integration/test_analyze.py).
A signature change touches all 19. This is the strongest argument for carrying the
full-res data on `DecodedImage` rather than changing `compute_metrics`'s signature —
planning should weigh that explicitly rather than discovering it mid-implementation.

**Silver lining: re-runs get the fix for free.** Because `rerun.py` re-decodes the
stored blob rather than replaying persisted metric values, re-running a photo
analyzed before this change recomputes sharpness the new way. No backfill, no
stale-method mixing.

## Testing

The existing suite asserts **behavioral** properties rather than exact values (see
the Q1 deviation note in [metrics.py](../../app/services/metrics.py#L1-L36)) —
sharp beats blurred, warm reads positive, everything finite and in range. Keep that
posture and add:

1. A synthetic high-frequency image (fine checkerboard or noise) whose `lap_var`
   is materially higher measured pre-downscale than post-downscale — this is the
   regression test for the whole change; it fails on today's code.
2. A small bright specular region on a mid-gray field: `clipped_highlights_pct`
   must be non-zero pre-downscale where it rounds to zero post-downscale.
3. A memory/time bound on a synthetic image at or near `MAX_IMAGE_PIXELS`, so a
   future refactor cannot quietly reintroduce the full-frame pass. Mark it `perf`
   — and note the [finding ledger](../finding-ledger.md) already records that CI
   deselects `-m "not perf"`, so this test will **not** run in the merge gate
   unless that is addressed. Say so explicitly rather than assuming coverage.

## Acceptance criteria (Part 3)

1. `lap_var` is computed from full-resolution pixel data, via a sampling scheme
   whose peak memory is bounded by a constant independent of source image size.
2. `clipped_highlights_pct` and `clipped_shadows_pct` are computed before any
   downscale, under the same memory bound.
3. `mean_luma`, `ev_offset`, `global_contrast`, `dynamic_range`, and all five
   white-balance fields still come from the downscaled array — unchanged values,
   unchanged cost.
4. Peak RSS for an image at `MAX_IMAGE_PIXELS` stays within a stated budget, proven
   by a test, with the CI-deselection caveat above stated in the PR description.
5. If `sharpness_index` is retired, `ImageMetrics`, `_build_user_prompt`, the
   privacy tests, and the prompt assertions are updated together.
6. The Q1 deviation note is updated to describe the new sampling — it is the
   honesty record for exactly this kind of choice.
