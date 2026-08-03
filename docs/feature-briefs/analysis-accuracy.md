# Feature brief — analysis accuracy: shore up the metric holes

> **Line numbers in this brief are as of commit `1618183` (2026-07-23).** Locate every
> reference by its **symbol name** (function, constant, test name) rather than its line
> number — earlier runs in this sequence modify several of these files, so the numbers
> drift even though the symbols do not. If a symbol is genuinely gone, that is a signal
> the brief needs re-auditing, not a licence to guess.


Status: **not started** — a brief for a future pipeline run, not an approved plan.
Feed this to `requirements-elicitation` (recommended — item 3 is a genuine product
decision) then `planning`.

**Sequencing: run this *after* [analyzing-status-panel.md](analyzing-status-panel.md).**
That brief's Part 3 changes where sharpness and clipping are measured; this one
changes what the prompt says about the numbers. Doing them in the other order means
rewriting the same prompt template twice.

## Framing

Every metric the app sends is honest about *what it measured* and silent about
*how much to trust it*. Claude never sees the photo, so it takes each number at
face value and renders it as confident prose. Where a metric's underlying model is
wrong for a given image, the app doesn't merely say something vague — it gives
advice that would make the photo **worse**. That is the through-line for all three
items below, and it is why they belong in one run.

Ranked by severity, worst first.

---

## Item 1 — Gray-world white balance reports casts that aren't there

**Severity: highest.** This produces actively harmful advice on a large class of
ordinary photos.

[`_compute_white_balance`](../../app/services/metrics.py#L145) assumes the scene
averages to neutral gray, then reads any departure from that as a color cast:

```python
r_g_ratio = red_mean / green_mean
b_g_ratio = blue_mean / green_mean
warm_cool = r_g_ratio - b_g_ratio
```

The assumption fails for any strongly-colored *subject* — a sunset, a forest, a red
brick wall, a blue-hour cityscape. The metric reports a cast that is really the
subject, `cct_hint_kelvin` inherits the error (it is a linear function of the same
two ratios), and the letter tells the user to correct out the very thing that makes
the photograph work. Cooling a sunset to neutral is a strictly worse photo.

**This is not a resolution problem** — the Part 3 tile work does not touch it. The
model itself is wrong for these images. Resolution never helps, because more pixels
of a red wall still average to red.

Direction (planning to choose and justify):

- **Restrict the sample population.** Estimate from low-saturation pixels only,
  rather than the whole non-clipped frame. Neutral-ish regions are what gray-world
  actually assumes exist; sampling them directly is closer to the intent. The
  existing "fall back to the full frame if nothing qualifies" pattern at
  [metrics.py:150-152](../../app/services/metrics.py#L150-L152) is the precedent to
  follow for the degenerate case.
- **Emit a confidence signal and let Claude hedge.** Compute scene saturation
  (or the size of the qualifying neutral population) and pass it in the prompt, so
  a high-saturation scene produces "the color reads warm, though that may be the
  scene rather than the white balance" instead of a flat instruction to correct it.

These compose — restricting the sample makes the estimate better, the confidence
signal makes the *remaining* error visible instead of silent. Prefer both.

**Acceptance criteria**

1. A synthetic strongly-colored uniform image (saturated red field) no longer
   produces a large `warm_cool` magnitude — or produces one accompanied by an
   explicit low-confidence signal in the prompt.
2. A genuine cast on a neutral scene (gray chart under tungsten) is still detected
   with its current sign and rough magnitude — the fix must not trade a false
   positive for a false negative.
3. The degenerate case (no qualifying pixels) has defined behavior and a test,
   matching the existing full-frame-fallback pattern.

---

## Item 2 — `ev_offset` assumes every photo wants to be mid-gray

**Severity: high.** Wrong on precisely the images a photographer took deliberately.

[`_compute_exposure`](../../app/services/metrics.py#L116) computes:

```python
ev_offset = np.log2(MID_GRAY_TARGET_255 / max(mean_luma_255, _EPSILON))
```

This pushes **every** image toward 18% gray. A deliberately low-key portrait is
told to brighten by +1.5 EV; a snow scene or high-key product shot is told to
darken. The metric has no concept of intent, and the mid-gray target is one of the
values the [Q1 deviation note](../../app/services/metrics.py#L1-L36) already flags
as unverified against the reference implementation.

Partial mitigation exists but is weak: `photo_type` reaches Claude and can soften
the interpretation. It is a *user-supplied hint that is usually left at `auto`*,
and it cannot help when unset. The number itself stays naive regardless.

Direction:

- **Send the distribution, not just the mean.** `mean_luma` alone cannot
  distinguish "underexposed" from "intentionally low-key." The luma histogram shape
  can — a low-key image with clean, unclipped shadow detail is a different object
  from an underexposed one with crushed blacks, and the app **already computes both
  signals** (`clipped_shadows_pct`, `dynamic_range`). They are simply not connected
  to the exposure recommendation. Adding a small number of percentile fields (p5 /
  p50 / p95) would let Claude reason about intent rather than inferring it from a
  single scalar.
- **Reframe `ev_offset` in the prompt as one reading among several**, not as the
  recommendation. The field name currently reads as an instruction.

**Acceptance criteria**

1. A synthetic low-key image with clean shadow detail and a genuinely
   underexposed image are distinguishable from the numbers alone.
2. `ev_offset` keeps its current definition and clamp, or its change is stated
   explicitly in the Q1 deviation note.
3. Any new fields are plain finite numbers, keeping the privacy invariant that
   `_build_user_prompt` sends only derived numerics and allowlisted enums.

---

## Item 3 — EXIF is decoded and thrown away

**Severity: medium, but the best effort-to-value ratio here.** This is additive
rather than corrective — and it carries the one real product decision in this brief.

Verified: neither [decode.py](../../app/services/decode.py) nor
[metrics.py](../../app/services/metrics.py) reads EXIF anywhere. Every upload
carries ISO, aperture, shutter speed, actual focal length, and metering mode, and
all of it is discarded at decode.

Two payoffs:

**ISO disambiguates the sharpness metric.** High ISO means sensor noise, and noise
*inflates* Laplacian variance — a noisy photo reads as a sharp one. No amount of
resolution fixes this; Part 3's tile work does not address it either. ISO is the
signal that separates the two, and it is sitting unread in the file.

**Focal length is already in the file.** The app asks the user to pick a focal
length from a dropdown when the upload states it exactly. That is the product
decision: `[Focal ▾]` should become an override/fallback for images with no EXIF,
not the primary input — which changes UI copy and the meaning of `focal: "auto"`
(currently "no hint", would become "read it from the file"). **Settle this in
requirements elicitation before planning.** The `[Type ▾]` and `[Light ▾]` hints
have no EXIF equivalent and are unaffected.

Consequences to design deliberately:

- **RAW and JPEG need different extraction paths**, mirroring the existing
  decode split (rawpy vs. Pillow).
- **EXIF is attacker-controlled input from an untrusted file.** Everything
  extracted must be validated and range-checked before it reaches the prompt —
  today's near-zero prompt-injection surface is a stated property of this codebase
  ([recipe.py:120-126](../../app/services/recipe.py#L120-L126)), and free-form
  EXIF strings are exactly how it would be lost. **Numeric fields only; no
  passthrough of Make/Model/Software/UserComment or any other text field.** The
  STRIDE pass must cover this explicitly.
- **Missing EXIF is the normal case**, not an error — stripped by editors, absent
  from PNG, inconsistent across camera makes. Every field needs a defined absent
  behavior.
- **EXIF is a privacy surface.** GPS coordinates are the obvious one and must never
  be extracted or stored. Note that photos are already persisted to `var/photos/`,
  so the file on disk retains whatever it arrived with — this brief must not make
  that worse, and planning should note whether stripping on ingest is in scope.

**Acceptance criteria**

1. ISO, aperture, shutter, and focal length are extracted where present, from both
   RAW and JPEG, and passed as validated numerics.
2. No EXIF text field reaches the prompt. A test asserts this over a fixture with
   hostile strings in `UserComment` / `Software`.
3. GPS is never extracted, and a test asserts it for a GPS-bearing fixture.
4. Absent EXIF produces defined behavior on every field, with tests for stripped
   JPEG and PNG.
5. The `[Focal ▾]` product decision is resolved in writing before implementation,
   and UI copy matches whatever is chosen.

---

## Cross-cutting: this run changes the prompt

Items 1–3 all add or reshape fields in
[`_build_user_prompt`](../../app/services/recipe.py#L120), which the previous run
deliberately left alone. Two consequences:

- **The privacy tests assert over the user prompt's exact shape.** They move with
  it, and they remain the enforcement point for "derived numerics and allowlisted
  enums only."
- **The re-run path needs no migration — verified.**
  [`rerun.py:98-99`](../../app/services/rerun.py#L98-L99) re-reads the stored blob
  and calls `decode_image` + `compute_metrics` from scratch; it does **not** replay
  persisted metric values. Any field added here is therefore computed on the fly
  for photos analyzed before the change, with no backfill and no schema migration.
  Do not plan one.
- **`photo_type` is still silently lost on re-run** ([`rerun.py:100-101`](../../app/services/rerun.py#L100-L101)
  calls `generate_analysis` positionally, so the genre hint defaults to `"auto"`).
  Unrelated to the metric work, but this run touches the same call — decide whether
  to fix it here or leave it documented.

## Explicitly out of scope

- Sending image bytes to Claude. The privacy property — only derived numbers leave
  the device — is the product's stated promise in the root README and is not on
  the table.
- Replacing gray-world with a learned or reference-based white-balance model.
- New vibes, prompt voice changes, or UI beyond the `[Focal ▾]` decision.
