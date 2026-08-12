# Plan — feature-5: analysis accuracy

```yaml
feature: feature-5-analysis-accuracy
branch: feature-5-analysis-accuracy
baseline_commit: 0bd3609
authoritative_brief: .pipeline/requirements.md
source_brief: docs/feature-briefs/analysis-accuracy.md   # context only; requirements.md wins
repomix_pack_sha256: n/a-no-pack   # no .pipeline/repomix-pack.xml exists for this run
design_authority: none             # .pipeline/design-spec.md is stale (Jul 13 < design/ Jul 19); no design-approved marker, deliberately
test_strategy: pyramid
tasks_file: .pipeline/tasks.md     # emitted: estimated change set is ~22 files (>= 8)
acceptance_file: .pipeline/acceptance.md
revision_pass: 1                   # single sanctioned revision after .pipeline/plan-audit.md — see ## Revision notes
```

## Summary

Three accuracy holes in LightNotes' **local metric pass** get closed in one run, because
all three share a single root cause: the app measures something honestly, then presents it
to Claude with no signal about how much to trust it, and Claude — which never sees the
photo — renders every number as confident prose. **(1)** Gray-world white balance reports a
color cast on any strongly-colored *subject*; the fix restricts the estimation sample to
low-saturation pixels **and** emits a `wb_confidence` scalar so the residual error is
visible rather than silent, with a system-prompt rule that turns low confidence into hedged
language. **(2)** `ev_offset` pushes every image toward mid-gray; the fix keeps the field's
definition and clamp exactly as-is (nothing downstream shifts) but adds luma percentiles
`p5/p50/p95` and reframes `ev_offset` in the prompt as one reading among several, so a
deliberately low-key frame with clean shadows is distinguishable from a crushed,
underexposed one. **(3)** EXIF is decoded and discarded; the fix adds a new
`app/services/exif.py` that extracts **seven numeric fields and nothing else** — ISO,
f-number, exposure time, focal length, exposure bias, metering mode, flash-fired — under
per-field range checks and closed-set allowlists, so `focal: "auto"` can mean "read it from
the file" and the letter can cite what the file actually said.

The approach chosen over the alternatives at the highest level: **all new information
enters as plain numbers rendered by app-owned format strings, and every new interpretive
rule lives in the system prompt, not in the metric.** The alternative — encoding the
interpretation into the metric itself (making `ev_offset` intent-aware, or replacing
gray-world with a smarter estimator) — was rejected because it changes the meaning of
fields the rest of the system and its deviation notes already document, and because the app
genuinely cannot resolve "colored subject vs. colored light" from pixels alone. Saying so
numerically and letting the letter hedge is the honest answer; guessing better is not. It
also preserves, structurally, the property this codebase is built around: **the uploaded
file contributes only numeric magnitudes to the prompt, never characters.**

---

## Decision index

| # | Decision | Section |
|---|---|---|
| D1 | EXIF extraction lives in a new `app/services/exif.py`, called from `decode.py`, carried on `DecodedImage.exif` | Backend — EXIF |
| D2 | Pillow only (no new dependency) for both decode paths, over a zero-copy memoryview adapter | Backend — EXIF |
| D3 | `ExifData` is a 7-field frozen dataclass of optional numerics — GPS and text are *structurally unrepresentable* | Backend — EXIF |
| D4 | Enum-ish integers (metering mode, flash) map through closed app-owned allowlists to app-owned words | Backend — EXIF |
| D5 | Focal resolution (EXIF primary, dropdown override) happens in `recipe.py`, the single shared orchestration point | Backend — shot context |
| D6 | White balance gets a three-rung sample ladder + a two-term `wb_confidence`; `warm_cool`'s sign/magnitude contract is untouched | Backend — white balance |
| D7 | `ev_offset` unchanged; `luma_p5/p50/p95` added; reframing happens in the system prompt | Backend — exposure |
| D8 | Interpretation rules (hedging threshold, ISO-vs-sharpness caveat, cite-the-file rule) go in `SYSTEM_PROMPT`; only numbers go in the user prompt | Backend — prompt |
| D9 | `photo_type` threaded through re-run via `RerunRequest`; **not** persisted on `results` (default adopted, consequence stated) | Data / migrations |
| D10 | No frontend change at all — `[Focal ▾]`'s existing copy is already correct under the new semantics | Frontend |
| D11 | Inherited `quality_ok: false` is cleared by running mutation over the **full configured scope**, not by chasing a score | Test strategy |

---

## Frontend

**No frontend files change in this run.** `app/static/app.js` and `app/static/index.html`
are untouched, the Playwright e2e lane is unaffected, and the design source is not consulted
(no design authority is claimed — see the frontmatter).

*What / why / how.* Requirements resolved that EXIF detection is surfaced **only in the
letter**, not in the upload UI: no pre-flight endpoint, no second upload, no client-side
EXIF parsing. The one remaining open UI item was whether `[Focal ▾]`'s "Auto" copy should
hint that it now reads from the file.

**Decision D10 — adopt the stated default (leave the copy as-is), with a stronger reason
than "leave it alone": the copy is already literally correct under the new semantics.**
`app/static/app.js`'s `FOCALS[0]` is `{ k: 'auto', label: 'Auto · from photo' }`. Before
this run that label was aspirational — "auto" meant *no hint at all*, and nothing was read
from the photo. After this run it is true as written: with `focal: "auto"`, the server reads
the focal length from the file when the file has one. The alternative (a one-word tweak such
as "Auto · from EXIF") was considered and rejected: it trades a phrase the user understands
for a term of art, adds a frontend diff and an e2e-selector risk to a run that otherwise
touches zero frontend files, and buys no information the letter does not already state
explicitly. Tradeoff accepted: a user who never reads the letter's citation line gets no
in-UI confirmation that detection happened — exactly the tradeoff requirements made when it
ruled the upload UI unchanged.

One consequence worth naming, since it *looks* like a frontend gap and is not: the history
detail screen's `buildShotMetaAndNote` still renders "Focal length not specified" for a
version stored with `focal: "auto"`, even when EXIF supplied a focal length to that
analysis. Fixing it would require persisting the resolved value (a schema change, explicitly
out of scope). Left as-is and recorded in Open questions (O2).

---

## Backend — EXIF extraction (`app/services/exif.py`, new)

This is the run's only genuinely new input surface, and it is attacker-controlled: EXIF
blocks come from an uploaded file and can contain anything the uploader wants, including
prompt-injection payloads in free-form string tags. The design goal is therefore not "read
EXIF safely" but **"make it structurally impossible for a file-supplied character to reach
the prompt."**

### D1 — Where it lives

*What.* A new single-responsibility module `app/services/exif.py` exposing
`extract_exif(image_bytes: bytes, extension: str) -> ExifData`. `decode.py::decode_image`
calls it once and carries the result on `DecodedImage.exif`; both `/analyze` and the re-run
path get the value for free.

*Why over alternatives.* (a) *Inline in `decode.py`* — rejected: `decode.py`'s stated
responsibility is "the only module that hands untrusted upload bytes to a native decoder",
and tag allowlists / range policy are a different concern that would swell it; CLAUDE.md
mandates single-responsibility service modules. (b) *In the route layer* — rejected: the
route would have to re-implement decode's extension dispatch, and there are two callers
(`analyze.py`, `rerun.py`), so the policy would exist twice. (c) *In `recipe.py`* — rejected:
recipe never sees bytes and must not start.

*How it fits.* `DecodedImage` already carries a second derived record alongside the pixels
(`full_res`, added in run 4 for exactly this reason — one decode, several derived records).
`exif` is the same pattern, so `rerun.py` inherits EXIF with **zero changes to its decode
call**, exactly as it inherited the full-res pass. Tradeoff accepted: `DecodedImage` grows a
third field; the alternative (a separate `decode_metadata()` call in both routes) costs a
second parse and a second call site to keep in sync.

### D2 — Extraction engine: Pillow only, zero new dependencies

*What.* Both paths use Pillow. Primary rung: a zero-copy file adapter over
`memoryview(image_bytes)` handed to `Image.open(...)`, then `Image.getexif()` plus
`get_ifd(ExifTags.IFD.Exif)` for the Exif sub-IFD. Fallback rung (TIFF-magic files only —
RAW containers whose IFD0 Pillow's image plugins refuse to *open as a picture*):
`PIL.Image.Exif().load(prefix)` over a **bounded 1 MiB header prefix** sliced from the same
memoryview.

*Why over alternatives.* (a) *`exifread` / `piexif` / `pyexiv2`* — each would read TIFF-based
RAW more uniformly, but each adds a third-party dependency to a project whose entire
dependency set is exact-pinned and audited (`tests/test_dependency_pins.py`), triggering the
`dependency-audit-policy` cooldown/pin/registry checks for a capability Pillow already has
for the formats that matter. Rejected as cost without proportional benefit. (b) *An
`exiftool` subprocess* — rejected outright: a new native binary, a process-spawn surface fed
attacker-controlled bytes, and a packaging dependency for a "direct process, no container"
app. (c) *A hand-written TIFF/IFD parser* — rejected: writing a binary parser for
attacker-controlled input is the single highest-risk way to implement this and would need
its own fuzzing story. (d) *`rawpy`/LibRaw for the RAW path* — rejected on fact: rawpy
exposes sizes and colour/white-balance data, not LibRaw's `other` block (ISO / shutter /
aperture / focal length), so it cannot serve this feature.

*How it works conceptually.* JPEG and PNG carry EXIF in a header segment (APP1 / `eXIf`
chunk); NEF, ARW and DNG **are TIFF files**, so their tag directories are readable by
Pillow's TIFF machinery without decoding a single pixel. `Image.open()` is lazy — it parses
the header and tag directory and never materializes a pixel buffer unless `load()` is
called, which this module never does. The fallback rung exists because a RAW's IFD0 may
declare a photometric interpretation Pillow's *image* plugins reject (some DNGs) even though
its *tag directory* is perfectly readable; `Image.Exif().load()` reads the directory directly
and skips image-mode validation.

*Accepted, disclosed limitation.* **CR3 is ISO-BMFF, not TIFF**, so neither rung reads it: a
CR3 upload yields `ExifData` with every field `None`. That is not a failure path — it is the
"absent EXIF is the normal case" path requirements defines, and it degrades to exactly
today's behavior. Named here rather than discovered later; recorded in Open questions (O3)
with `exifread` as the documented upgrade path if it matters. If Pillow's
`Image.Exif().load()` internal contract proves unusable in practice, implementation drops
the fallback rung and the affected containers join CR3 in the "absent" path — the feature
still ships, with less coverage and no behavior change.

### The memory contract (requirements' hard constraint)

*What.* Peak additional allocation for EXIF extraction is **a constant, bounded at 1 MiB**,
independent of both file size and pixel count.

*How.* The adapter is a small object exposing `read`/`seek`/`tell` over
`memoryview(image_bytes)`; slicing a memoryview and materializing only the requested chunk
means the primary rung never copies the file. The fallback rung copies at most
`EXIF_HEADER_SCAN_BYTES = 1 * 1024 * 1024`. This is what satisfies requirements' "EXIF
parsing must not read the whole file into a second buffer": the naive
`Image.open(io.BytesIO(image_bytes))` would copy up to `MAX_UPLOAD_BYTES` (50 MB) per
request — bounded, but precisely the second buffer that was ruled out. Run 4's
constant-memory bound on the full-res pass is untouched (this module allocates no pixel
arrays at all), and the existing `@pytest.mark.perf`
`test_peak_rss_at_the_pixel_cap_stays_within_budget` continues to guard it.

### D3 — `ExifData`: a shape that cannot carry a leak

*What.*

```
@dataclass(frozen=True)
class ExifData:
    iso: int | None
    f_number: float | None
    exposure_time_s: float | None
    focal_length_mm: float | None
    exposure_bias_ev: float | None
    metering_mode: str | None    # app-owned label from a closed set, never file text
    flash_fired: bool | None
```

*Why this is the mitigation and not merely a convenience.* GPS coordinates, `Make`, `Model`,
`Software`, `UserComment`, `ImageDescription`, `Artist`, `Copyright` and every other
free-form tag have **nowhere to go** — there is no field of a type that could hold them.
This is a structural guarantee (the type system), not a runtime check someone could forget
to apply, and it makes the "no text ever reaches the prompt" property auditable in one
screenful. The GPS IFD (tag `0x8825`) is never dereferenced: the module never calls
`get_ifd` with anything but `ExifTags.IFD.Exif`, and a test asserts that neither `0x8825`
nor `GPSInfo` appears anywhere in the module source.

*Tradeoff accepted.* Adding a future EXIF field means editing this dataclass — deliberate
friction on exactly the change that could reintroduce the risk.

### D4 — Per-field validation contracts

Every field is parsed by `_finite_number()` first (rejects `None`, `bool`, non-numeric,
`NaN`, `±inf`, and a zero-denominator `IFDRational` via a guarded `float()` conversion), then
range- or set-checked. **A field that fails any check is dropped to `None` — treated exactly
like an absent field, never an error.**

| Field | EXIF tag | Contract | Out-of-contract → |
|---|---|---|---|
| `iso` | `0x8827` `ISOSpeedRatings` (element 0 if a sequence) | `int`, `12 <= iso <= 819_200` | `None` |
| `f_number` | `0x829D` `FNumber` | `float`, `0.5 <= f <= 128.0` | `None` |
| `exposure_time_s` | `0x829A` `ExposureTime` | `float`, `1e-6 <= t <= 3600.0` | `None` |
| `focal_length_mm` | `0x920A` `FocalLength` | `float`, `1.0 <= f <= 2000.0` | `None` |
| `exposure_bias_ev` | `0x9204` `ExposureBiasValue` | `float`, `-10.0 <= ev <= 10.0` | `None` |
| `metering_mode` | `0x9207` `MeteringMode` | `int` **in the closed 6-value set `{1,2,3,4,5,6}`** → app-owned label | `None` |
| `flash_fired` | `0x9209` `Flash` | `int` **in the closed 27-value set enumerated below**; `0x20`/`0x30` → `None`; else `bool(value & 0x01)` | `None` |

**Metering-mode allowlist (D4).** Requirements is explicit that a bare range check is not
sufficient for a closed-set field. The map is app-owned and total, with exactly **6**
entries: `1 → "average"`, `2 → "center-weighted"`, `3 → "spot"`, `4 → "multi-spot"`,
`5 → "pattern"`, `6 → "partial"`. EXIF's `0` ("unknown") and `255` ("other") are deliberately
**dropped to `None`** rather than mapped: they carry no photographic information, so
admitting them would put a word in the letter that means nothing. The integer selects among
app-owned strings; the file never supplies a character. Implementation assertion:
`len(METERING_MODE_LABELS) == 6`.

**Flash allowlist (D4) — exactly 27 values.** The EXIF 2.3x `Flash` tag is a bitfield whose
documented vocabulary (the standard EXIF/ExifTool `Flash` table) is a closed set of **27**
values. Enumerated in full, and this enumeration is authoritative — the count is derived
from it, not asserted independently:

```
FLASH_ALLOWED_VALUES = {
    0x00, 0x01, 0x05, 0x07, 0x08, 0x09, 0x0D, 0x0F, 0x10, 0x14, 0x18, 0x19, 0x1D, 0x1F,
    0x20, 0x30, 0x41, 0x45, 0x47, 0x49, 0x4D, 0x4F, 0x50, 0x58, 0x59, 0x5D, 0x5F,
}   # 27 distinct values: 14 on the first line, 13 on the second
```

An integer outside that set is dropped to `None`. Of the 27, **`0x20` and `0x30` ("no flash
function" / "off, no flash function") also map to `None`** — "this camera has no flash" is
absence of information, not evidence the flash did not fire — leaving **25** values that
yield a boolean. Inside the set, the module exposes **one derived boolean**,
`flash_fired = bool(value & 0x01)`, rather than a mode label. *Why:* the letter's only
actionable use of flash is "was this lit by a flash", and reducing the vocabulary to one bit
removes a whole class of "which mode string do we print" surface while keeping the signal.
Tradeoff accepted: red-eye and return-detection nuance is discarded. Implementation
assertion: `len(FLASH_ALLOWED_VALUES) == 27` (27 total → 2 map to `None` → 25 yield a
boolean); the test enumerates all 27 rather than trusting the count.

### Degrade-never-fail

*What.* `extract_exif` wraps the whole extraction in `try/except Exception` and returns
`ExifData()` (all `None`) on any failure — corrupt IFD offsets, hostile tag structures,
Pillow raising, a truncated header.

*Why an unusually broad except.* The narrow alternative (catching Pillow's documented
exception set) would let an undocumented exception from a native library parsing hostile
bytes cost the user their analysis — the exact outcome requirements forbids ("a malformed
metadata block must never cost the user their analysis, and must never surface as a
client-visible error"). This is a **best-effort enrichment path with a total, well-defined
fallback**, which is precisely the case where a broad catch is correct rather than lazy: it
is one function, it returns a fixed empty value, and it logs.

*Observable event.* One structured log line through the `app/logging` facade at **warning**
(not error — nothing user-visible failed and no operator action is required):
`log.warning("exif extraction failed", operation="analysis.exif", outcome="degraded",
extension=<dispatch extension>, error_type=type(error).__name__)`. **The exception message is
never logged** — it can echo attacker-controlled bytes from the file and would be a
log-injection / log-forging vector (ASVS 16.4.1); `error_type` is a class name from our own
runtime. `extension` is safe because it is already constrained by `decode.py`'s
`RAW_EXTENSIONS`/`RASTER_EXTENSIONS` dispatch. No `user_id`/`photo_id` is added here — the
caller's own success/failure log line already carries request correlation.

---

## Backend — shot context: EXIF-primary focal resolution (D5)

*What.* A pure function in `app/services/recipe.py`:

```
_resolve_focal(user_focal: str, exif: ExifData | None) -> FocalResolution
# FocalResolution(value_mm: float | None, source: "user" | "exif" | "none")
```

Rule, exactly as requirements resolved it: an explicit dropdown selection (`focal != "auto"`)
always wins → `source="user"`. Otherwise, if `exif.focal_length_mm` is present →
`source="exif"`. Otherwise → `source="none"`, which renders exactly today's no-hint text.

*Why in `recipe.py` and not in the route or `decode.py`.* Both entry points (`/analyze` and
`POST /api/photos/{id}/rerun`) already funnel through `recipe.generate_analysis`, the
codebase's single prompt-construction chokepoint. Putting the rule there means one
implementation, one set of unit tests, and no possibility of the two paths diverging. In the
route it would be duplicated; in `decode.py` it would give the decode layer knowledge of a
form field it has no business knowing about.

*Why the exact EXIF value rather than snapping to the `FocalHint` enum.* The dropdown's
allowlist is `{16,24,35,50,85,135,200}`; real lenses report 32.7 mm. Snapping would throw
away the accuracy this feature exists to add and would make an exact reading
indistinguishable from a user's guess. Instead the resolved value is carried as a
**validated float** and rendered by an app-owned format string. The enum keeps its role as
the *input* contract at the HTTP boundary (unchanged: `FocalHint` is still `Literal[...]`,
so no free text can arrive that way); the float only ever originates from `exif.py`'s
range-checked parse, never from a request.

*Tradeoff accepted.* The prompt can now contain a focal length outside the dropdown
allowlist. That is safe because the value's provenance is a numeric parse with a hard range
`[1.0, 2000.0]`, rendered as `f"{value:.0f} mm"` (`.1f` below 10 mm) — the file supplies a
magnitude, the app supplies every character of the phrasing.

---

## Backend — white balance (D6, brief item 1)

### The sample ladder

*What.* `_compute_white_balance` gains a per-pixel saturation mask and a **three-rung**
sample ladder, extending (not replacing) the existing two-rung fallback:

1. **non-clipped ∧ low-saturation**, if the qualifying population is at least
   `MIN_NEUTRAL_PIXELS = max(64, 0.1% of frame)` → use it.
2. else **non-clipped** (today's rung 1) → use it.
3. else **full frame** (today's existing final fallback) → use it.

Saturation is the HSV-style chroma ratio
`S = (max(R,G,B) − min(R,G,B)) / max(max(R,G,B), ε)`, computed on the already-downscaled
array (≤ 1024 px long edge, ~1 MP — a handful of milliseconds, no new memory regime).
`NEUTRAL_SATURATION_MAX = 0.25`.

*Why this definition of saturation.* It is the cheapest per-pixel measure that means what
"neutral-ish" means to a photographer (how far from gray, normalized for brightness),
computable with two numpy reductions and no colorspace conversion. The alternatives —
converting to HSV/Lab via Pillow, or a hand-rolled matrix — cost a full extra float array and
a colorimetric commitment this module explicitly does not make (see its Q1 deviation note: no
true chromaticity anywhere in this pipeline).

*Why 0.25.* Too low and genuinely-neutral surfaces under a mild real cast (a white wall at
4000 K reads S ≈ 0.15–0.25) get disqualified; too high and the vivid subject this feature
exists to exclude (foliage, brick, sky, sunset — typically S ≳ 0.4) gets readmitted. 0.25 sits
between those populations. It is a tuned constant, not a derived one, and is recorded as such
in the module's deviation note.

*Why a minimum population.* A gray-world estimate from twelve surviving pixels is noise. The
floor pushes those cases down to rung 2, where the estimate is at least statistically stable
even if biased — a known bias beats an unknown variance.

### The property that keeps "no false negatives" true

This is the crux of the design, and it is worth stating plainly because it is
counter-intuitive: **a genuine illuminant cast raises the saturation of neutral surfaces.** A
gray chart under tungsten reads roughly R=200, G=150, B=100 → S = 0.5, far above the 0.25
threshold. So on that image *nothing qualifies*, the ladder falls to rung 2, and
`warm_cool` / `cct_hint_kelvin` come out **numerically identical to today's values**, with
today's sign and magnitude. The fix therefore cannot trade a false positive for a false
negative on the canonical false-negative case: the restriction is a no-op precisely where the
old behavior was right.

Correspondingly, the restriction does its real work on **mixed** scenes — a red brick wall
with pavement and sky in frame, a sunset with a neutral foreground — where neutral pixels
exist but are outvoted by the subject in the whole-frame mean. And the **uniformly** saturated
case (the brief's saturated red field) is not fixed by the restriction at all — nothing
qualifies there either, so `warm_cool` stays large. That case is carried entirely by the
confidence signal below. The brief predicted this composition; the plan makes it explicit so
the tests assert the right thing per case.

### The confidence signal

**Scale convention, stated once and used consistently below: `neutral_pixel_pct` and
`scene_saturation` are the two *emitted* fields; `neutral_fraction` is an internal
intermediate on the 0–1 scale.** Concretely:

```
qualifying_count   = number of pixels passing rung 1 (non-clipped AND S <= NEUTRAL_SATURATION_MAX)
neutral_fraction   = qualifying_count / total_pixels          # 0.0 .. 1.0   (internal only)
neutral_pixel_pct  = 100.0 * neutral_fraction                 # 0.0 .. 100.0 (emitted field)
```

The confidence formula below is written entirely in terms of `neutral_fraction` (the 0–1
form). `neutral_pixel_pct` exists only because a percentage is what reads naturally in the
prompt and in a test assertion; it is a pure restatement, never a second computation. A
implementation that computes the percentage first must divide by 100 before applying the
formula — the constant `NEUTRAL_FRACTION_FULL_CONFIDENCE = 0.10` is a **fraction meaning 10 %
of the frame**, not the number 10.

*What.* Three new `ImageMetrics` fields, all plain finite floats:

- `neutral_pixel_pct` — **percentage** (0–100) of the frame that qualified at rung 1 (0 when
  rung 1 did not fire)
- `scene_saturation` — mean `S` over the non-clipped population, on the same 0–1 scale as `S`
  itself (the "how colorful is this scene" number)
- `wb_confidence` — `0.5 * population_term + 0.5 * saturation_term`, clipped to `[0, 1]`, where
  - `population_term = clip(neutral_fraction / NEUTRAL_FRACTION_FULL_CONFIDENCE, 0, 1)`,
    with `NEUTRAL_FRACTION_FULL_CONFIDENCE = 0.10` (**fraction**, i.e. 10 % of the frame near-neutral
    ⇒ this term saturates at 1.0), and
  - `saturation_term = clip((SCENE_SATURATION_CEILING − scene_saturation) / SCENE_SATURATION_CEILING, 0, 1)`,
    with `SCENE_SATURATION_CEILING = 0.60` (**same 0–1 scale as `scene_saturation`**)

*Why two terms rather than one.* A single population term collapses two genuinely different
situations to the same 0.0: a uniformly saturated red field (gray-world's assumption is
*violated*) and a strongly-cast neutral scene (gray-world's assumption is *satisfied*, the
cast is real, but the cast itself pushed every pixel past the neutrality threshold). The
saturation term separates them, producing a strict ordering the tests can assert without
pinning magic values:

```
wb_confidence(saturated red field) < wb_confidence(gray chart under tungsten) < wb_confidence(ordinary mixed daylight scene)
```

*What confidence means — stated precisely, because it is easy to misread.* It measures **how
well the scene supports gray-world's assumption**, not whether a cast exists. The disclosed
consequence: a strongly-cast neutral scene gets a lowish confidence even though the number is
right, so the letter hedges on an image where it need not. Accepted deliberately — from pixels
alone the app genuinely cannot separate "colored light" from "colored subject", and this
feature's whole thesis is that saying so beats being confidently wrong. Hedging when right
costs a little warmth; not hedging when wrong costs the user their photo.

*Why not just replace gray-world.* Explicitly out of scope per requirements (a learned or
reference-based estimator), and it would not remove the ambiguity anyway — it would move it.

### Degenerate cases (all tested)

| Case | Rung | Behavior |
|---|---|---|
| Pure white or pure black frame (nothing non-clipped) | 3 | Today's full-frame fallback, unchanged; `neutral_pixel_pct = 0`, `wb_confidence` low |
| Fully saturated uniform frame | 2 | `warm_cool` large, `wb_confidence ≈ 0` |
| Fewer than `MIN_NEUTRAL_PIXELS` qualify | 2 | Rung-2 estimate; `neutral_pixel_pct` still reports the true (small) percentage |
| Ordinary mixed scene | 1 | Restricted estimate, `wb_confidence` high |

---

## Backend — exposure (D7, brief item 2)

*What.* `ev_offset` keeps its **exact** definition, `MID_GRAY_TARGET_255`, and
`EV_OFFSET_BOUND` clamp — no metric-meaning change, so nothing downstream shifts and the Q1
deviation note needs no rewrite on that point (requirements is explicit). Three new
`ImageMetrics` fields carry the distribution instead: `luma_p5`, `luma_p50`, `luma_p95`, all
on the same 0–1 scale as `mean_luma`.

*How.* `_compute_contrast` already calls `np.percentile(luma, [1, 99])`. The two computations
merge into a single `np.percentile(luma, [1, 5, 50, 95, 99])` whose results are split between
the exposure and contrast dicts — one sort of the luma array instead of two, so the addition
is close to free on the aggregate leg (measured at 20–29 ms today for that whole leg). The
plan's shape is a small private `_luma_percentiles(luma)` helper called once by
`compute_metrics` and threaded into both consumers, keeping each function single-purpose.

*Why percentiles and not the full histogram.* Three numbers answer the actual question — "is
there clean shadow detail below the midpoint, or is the bottom crushed?" — and preserve the
invariant that the prompt carries only plain finite numbers. A 256-bin histogram would spend
256 numbers of prompt budget on a distinction three quantiles already make, and would push
the prompt toward a shape the privacy tests would have to re-learn.

*Why p5/p50/p95 specifically.* p5 pairs with the existing `clipped_shadows_pct` to separate
"low-key with detail" (p5 well above 0, shadows unclipped) from "underexposed" (p5 at the
floor, shadows clipped); p95 does the same at the top for a high-key or snow scene; p50 gives
the median, which is what `mean_luma` should have been all along on skewed distributions. The
p1/p99 pair already used by `dynamic_range` is deliberately *not* reused — it is an
outlier-robustness bound, not a distribution description, and overloading it would make one
field answer two questions.

*Reframing.* `ev_offset` is not renamed (a breaking prompt-shape change with no accuracy gain
that would also strand the Q1 note). Instead the **system prompt** gains the rule that
`ev_offset` is one reading among several and must be weighed against the percentiles and
clipping percentages before any brightness instruction is written — see D8.

---

## Backend — the prompt (D8, `app/services/recipe.py`)

*What changes, and where each change lives.* The split is deliberate and pre-existing in this
module: **fixed app knowledge goes in `SYSTEM_PROMPT`; per-request numbers go in the user
prompt.** Feature 3 established this with `EDITING_STYLE_CONTEXT`, and the privacy tests
assert over the user prompt's exact shape, so keeping interpretive prose out of it is what
keeps those tests meaningful.

**`SYSTEM_PROMPT` gains three rules** (fixed knowledge, identical every request):

1. **White-balance hedging.** "When `wb_confidence` is at or below
   `WB_CONFIDENCE_HEDGE_THRESHOLD`, do not instruct a white-balance correction outright — name
   what the color reads as and allow that it may be the scene rather than the balance. Above
   that value, speak as directly as you do today." The threshold constant (`0.4`, on the same
   0–1 scale as `wb_confidence`) is defined once in `app/services/metrics.py` and interpolated
   into `SYSTEM_PROMPT`, so the number the prompt states and the number the metric computes
   cannot drift apart. *Why the threshold lives with the metric:* it is a property of the
   confidence scale, and the scale's definition is in `metrics.py`.
2. **ISO vs. sharpness.** "High ISO inflates the sharpness measurement — sensor noise reads as
   fine detail — so when a high ISO is reported, treat `lap_var` as an upper bound on real
   sharpness rather than a measurement of it." This is the payoff the brief identified for
   extracting ISO at all; without this rule the number would be decorative.
3. **Cite the file, never invent it.** "Values under 'Camera-reported' were read from the
   file's own metadata: mention them naturally and attribute them to the file (e.g. 'shot at
   85 mm, f/1.4, ISO 1600 according to your file'). Never state a camera setting that is not
   listed there." The second sentence is load-bearing: it is the anti-hallucination guard that
   stops the letter inventing an aperture for a stripped PNG.

**`_build_user_prompt` gains three blocks**, all numbers-only:

- appended to the Exposure line: `luma_p5` / `luma_p50` / `luma_p95`
- appended to the White balance line: `wb_confidence` (0–1), `neutral_pixel_pct` (0–100),
  `scene_saturation` (0–1) — each rendered with an explicit unit/scale marker so the model is
  not left inferring one
- a new **`Camera-reported`** line, rendered **only when at least one EXIF field is present**
  (absent EXIF → the line is omitted entirely, never printed as a row of "unknown"). Each
  present field is rendered by an app-owned format string: `ISO {iso:d}` · `f/{f_number:.1f}` ·
  shutter as `1/{round(1/t):d}s` when `t < 1` else `{t:.1f}s` · `{focal_length_mm:.0f} mm` ·
  `{exposure_bias_ev:+.1f} EV` · `metering: {label}` (from the closed 6-entry map) ·
  `flash: fired|did not fire`.
- the shot-context phrase gains provenance from `_resolve_focal`: a user pick renders today's
  "focal length hint 85mm"; an EXIF value renders "focal length 32.7 mm (read from the file)";
  none renders exactly today's text.

*The injection-boundary property, stated as the invariant the tests enforce:* **no character
in the prompt originates from the file.** Numeric fields contribute magnitudes into app-owned
format specifiers; the two enum-ish fields contribute an *index into an app-owned word list*.
There is no third mechanism. This is what lets the near-zero prompt-injection surface survive
a new untrusted input source, and it is asserted directly by a test that runs a fixture whose
`UserComment` / `Software` / `Make` / `Model` / `Artist` tags contain injection payloads and
checks that none of those strings appears in the built prompt.

*Tradeoff accepted.* The user prompt grows by roughly three lines, slightly raising per-call
input tokens. Negligible against a four-vibe structured-output response, and the existing
daily call-budget cap is unaffected (it counts calls, not tokens).

---

## Backend — the re-run path (D9)

*What.* Four threading changes, no new logic:

1. `RerunRequest` gains `photo_type: PhotoTypeHint = "auto"` — the same allowlisted `Literal`
   `AnalyzeForm` uses, so the re-run body's validation contract is identical to `/analyze`'s
   and `extra="forbid"` still holds.
2. `rerun_analysis()` gains a `photo_type: str` keyword parameter; `photos.py::rerun_photo`
   passes `shot_context.photo_type`.
3. `rerun.py`'s `generate_analysis(...)` call becomes **fully keyword-argumented past
   `filename`**, passing `photo_type=photo_type` and `exif=decoded.exif`.
4. `rerun_photo` gains the **NO-PARAMS query contract** it currently lacks:
   `_query: Annotated[NoQueryParams, Query()]`, reusing the existing schema
   (`app/schemas.py::NoQueryParams`) that every param-less GET/DELETE already binds. *Why in
   this run:* the route declares no query parameters and therefore silently ignores any it is
   sent — the exact "nothing declared, so nothing checked" shape the plan's validation-contract
   rules require a row for. It is a two-line reuse of an existing schema on a route this run is
   already modifying; leaving it undeclared would mean shipping a contract table with a hole in
   it.

*Why the `photo_type` change fixes a real bug, and why it was invisible.*
`recipe.generate_analysis`'s signature is `(metrics, focal, light, filename,
photo_type="auto", timeout=...)`. `rerun.py` calls it positionally through `filename` and then
jumps to `timeout=`, so `photo_type` has silently defaulted to `"auto"` on every re-run since
feature 3 — a keyword-default parameter added after an existing positional call site is
exactly the defect shape that both type checkers and tests pass. Making the call site
keyword-only past `filename` removes the shape, not just the instance. A regression test
asserts that a re-run with `photo_type: "portrait"` puts the genre phrase in the prompt.

*EXIF on re-run needs no migration — confirmed against the current code.* `rerun.py` re-reads
the stored blob and calls `decode_image` + `compute_metrics` from scratch (it has never
replayed persisted metric values), so every field this run adds — percentiles, confidence, and
the whole EXIF block — is computed on the fly for photos analyzed *before* this change. No
backfill, no schema change, no special-casing. This is the same free inheritance run 4's
full-res pass got, for the same structural reason.

### D9 decision — `photo_type` is **not** persisted on `results`

**Stated default adopted, explicitly, with its consequence named.** `focal` and `light` are
persisted on the `results` row because they *label a stored result version*: the detail screen
renders them (`buildShotMetaAndNote`) and the re-run button replays them
(`app.js::rerunPhoto` sends `latestVersion.focal/light`). `photo_type` is a *pre-upload hint*,
not a property of the stored output.

*The consequence, stated honestly:* because it is not stored, the **history screen's re-run
button cannot send it** — a UI-initiated re-run will always carry `photo_type: "auto"`. Only a
direct API caller can exercise the new field. So this run fixes the *contract* (the API no
longer silently drops a supplied genre hint) without fixing the *product path* (the UI has
nothing to supply). That is a real, visible asymmetry.

*Why adopt it anyway.* Persisting it requires a column on `results`, and this project has **no
migration tool** — schema bootstrap is an idempotent `schema.sql` + `PRAGMA user_version` on
first use. A new column means either an `ALTER TABLE` migration path that does not exist, or
breaking existing local databases. Requirements is explicit twice over: "No schema migration is
required" and "Do not plan a migration." The alternative is therefore out of scope by
construction, not merely unattractive. **Flagged for confirmation at the plan checkpoint** in
Open questions (O1), with the exact cost of the alternative stated there.

---

## Data / migrations

**No schema change, no migration, no backfill, no new persisted field.** `app/db/schema.sql`
is untouched, `PRAGMA user_version` does not move, and `persist_analysis` /
`add_result_version_evicting_oldest` keep their current signatures.

- `ImageMetrics` has never been persisted — it is computed per analysis and per re-run.
- `ExifData` is **not persisted anywhere**: not in `results`, not in `photos`, not in logs. It
  exists for the duration of one request. This is deliberate, and it is the cheapest possible
  answer to "where does EXIF end up?": nowhere.
- Stored photo bytes are **left exactly as uploaded** (requirements: no strip-on-ingest, no
  container rewriting), so a stored blob retains whatever EXIF it arrived with, including GPS.

**Data classification of what this feature stores: nothing new.** No field is added to any
table, so there is no `data_protection` criterion to emit and no new at-rest control to name —
the existing blob-at-rest posture is unchanged by this run. The one honest consequence is
recorded rather than silently accepted:

**`docs/finding-ledger.md` gets one new row** (documentation change, no code change), in the
existing `feature | finding | class | escaped-because | action` format — *feature*:
`feature-5`; *finding*: "stored photo blobs retain GPS/EXIF at rest (no strip-on-ingest)";
*class*: accepted risk / privacy; *escaped-because*: "deliberate scope decision — re-encoding
RAW containers is lossy and the re-run path re-decodes the stored blob"; *action*: "revisit at
deploy-readiness; not exploitable in the local single-user model, and no GPS value is ever
read into the app, the prompt, the DB, or the logs."

---

## Auth

**No change.** Both touched routes (`POST /analyze`, `POST /api/photos/{id}/rerun`) already
depend on `require_auth` + `require_user_quota`, and the re-run route already owner-scopes via
`get_photo_for_owner` (returning 404, never 403, for a cross-owner id). This feature adds no
endpoint, no new resource, and no new authorization decision — the EXIF it reads comes from a
blob the caller already proved ownership of. Recorded explicitly so the omission reads as a
finding, not an oversight.

---

## Logging

One new observable event, through the existing `app/logging` structlog facade (never an ad-hoc
logger, per CLAUDE.md):

| Event | Level | Fields | Rationale |
|---|---|---|---|
| EXIF extraction degraded | `warning` | `operation="analysis.exif"`, `outcome="degraded"`, `extension`, `error_type` | Nothing user-visible failed and no operator action is required, so `error` would be noise — but silent degradation on a hostile file is exactly the rate an operator wants visible |

**Nothing else is logged.** In particular: no EXIF *values* (photo metadata about a user's
private file), no exception message (attacker-controlled bytes → log forging / injection, ASVS
16.4.1), no filename beyond what the existing call-site log lines already carry. The existing
`tests/test_logging_redaction.py` remains the enforcement point.

---

## Infrastructure

**None.** This project provisions no cloud resources (CLAUDE.md: "Cloud / IaC: none — app
only") and this run does not change that: no `infra/` directory, no new external service, no
new network egress. The only outbound call remains the single Anthropic request the existing
facade owns. The threat model's cloud section is therefore `n/a`.

---

## Files affected

| File | New/Mod | Reason |
|---|---|---|
| `app/services/exif.py` | **new** | The whole EXIF surface: adapter, tag allowlist, per-field contracts, `ExifData`, degrade-never-fail |
| `app/services/decode.py` | mod | Call `extract_exif` once; carry it on `DecodedImage.exif` |
| `app/services/metrics.py` | mod | WB sample ladder + confidence fields; luma percentiles; `WB_CONFIDENCE_HEDGE_THRESHOLD`; extend the module deviation note |
| `app/services/recipe.py` | mod | `_resolve_focal`; three `SYSTEM_PROMPT` rules; percentile / confidence / `Camera-reported` prompt blocks; `exif` parameter |
| `app/services/rerun.py` | mod | Thread `photo_type` + `exif`; make the `generate_analysis` call keyword-only past `filename` |
| `app/schemas.py` | mod | `RerunRequest.photo_type` (allowlisted `Literal`) |
| `app/routes/photos.py` | mod | Pass `photo_type` to `rerun_analysis`; bind `NoQueryParams` on the re-run route |
| `app/routes/analyze.py` | mod | Pass `exif=decoded.exif` into `generate_analysis` |
| `pyproject.toml` | mod | Add `app/services/exif.py` to `[tool.mutmut]` scope + `tests/test_exif.py` to its selection |
| `tests/test_exif.py` | **new** | Unit tests for every field contract, both allowlists, GPS/text exclusion, degrade path, memory bound |
| `tests/conftest.py` | mod | Shared fixtures: EXIF-bearing JPEG, hostile-strings JPEG, GPS-bearing JPEG, stripped JPEG, PNG, TIFF-based RAW-shaped file |
| `tests/test_metrics.py` | mod | WB ladder rungs, confidence ordering, percentiles, `ev_offset` invariance, clip-threshold boundary (inherited survivor gap), 45 MP perf test |
| `tests/test_recipe.py` | mod | Focal resolution, prompt blocks, hedging/ISO/cite rules, injection-payload assertions |
| `tests/test_decode.py` | mod | `DecodedImage.exif` populated on both paths; decode unaffected by EXIF failure |
| `tests/test_schemas.py` | mod | `RerunRequest.photo_type` enum + `extra="forbid"` |
| `tests/integration/test_analyze.py` | mod | End-to-end: EXIF-bearing upload → `Camera-reported` in the prompt; GPS fixture → nothing anywhere |
| `tests/integration/test_rerun.py` | mod | `photo_type` reaches the prompt on re-run; unknown query param → 422 |
| `tests/property/test_metrics_properties.py` | mod | Sweep `wb_confidence` bounds `[0,1]` and percentile monotonicity over generated frames |
| `docs/finding-ledger.md` | mod | The GPS-at-rest accepted-risk row |
| `app/services/README.md` | mod | Document the new `exif.py` module and its role |
| `tests/README.md` | mod | Document `tests/test_exif.py` and the new perf test |
| `README.md` | mod | "Scope & design decisions (Feature 5)" — EXIF semantics of `[Focal ▾] Auto`, hedging, the `photo_type` asymmetry |

---

## Test strategy

**Shape: `pyramid`** (the default). Nearly all of this feature's new logic is pure functions
over numpy arrays and byte buffers — tag parsing, range checks, allowlist mapping, sample
masks, percentile math, prompt string construction — which is exactly what unit tests
characterize best. Integration is needed only to prove the wiring (does EXIF actually reach
the prompt through the two real routes), and no new E2E is warranted because the run touches
zero frontend files.

**Unit (the bulk).** `tests/test_exif.py` (new) — table-driven per-field contract tests
(in-range, out-of-range, wrong type, `NaN`/`inf`, zero-denominator rational, sequence-valued
ISO), both closed-set allowlists **enumerated exhaustively rather than counted** (all 6
metering values, all 27 flash values including the two `None`-mapping ones), the degrade path,
and the source-level assertions that no GPS tag or text tag is referenced.
`tests/test_metrics.py` — each ladder rung, the confidence ordering, percentile monotonicity,
and an `ev_offset`-invariance test that pins the formula and clamp so a future edit to that
function has to be deliberate. `tests/test_recipe.py` — focal resolution truth table, the
`Camera-reported` render for each field combination, absent-EXIF omission, and the
injection-payload exclusion assertion.

**Integration (fewer).** `/analyze` with an EXIF-bearing JPEG and a stubbed Anthropic client,
asserting the built prompt; the GPS fixture asserting nothing GPS-shaped appears in the
prompt, the DB rows, or the captured logs; a re-run carrying `photo_type: "portrait"`; the
re-run route's unknown-query-param 422.

**Perf (one test, explicitly run).** `@pytest.mark.perf`
`test_local_pass_under_ceiling_at_45mp` asserts the whole local pass on a fixed synthetic
5500×8200 frame completes in **under 1500 ms**, measuring the same four legs the operator
calibrated on 2026-08-11 (measured 764 ms at 45 MP on current `main`, so ~2× headroom):
`compute_full_res_metrics` → `_downscale` → `compute_metrics` → `extract_exif`. The JPEG
encode used to give `extract_exif` real bytes happens in a **session-scoped fixture, outside
the timed region** (it costs seconds and is not part of the budget). Deliberately *not*
routed through `decode_image`, because that would add JPEG decode time the calibration table
does not contain, making the 1500 ms number incomparable to the measurement it was derived
from.

*This test must actually be run.* `-m "not perf"` is the default selection, so the testing
stage runs the suite twice: the normal gate selection, then `pytest -m perf` — and records the
budget and the measured value in `test-results.json` so the deploy gate's perf-completeness
check has a non-null measured value for the one declared budget dimension:

```
perf_budget:   { local_pass_total_ms: 1500 }
perf_measured: { local_pass_total_ms: <n>, full_res_ms: <n>, downscale_ms: <n>,
                 aggregate_ms: <n>, exif_ms: <n> }   # the last four are informational, no budget
```

**Memory.** Run 4's constant-memory bound is preserved by construction (this run adds no pixel
buffers) and re-verified by the existing `test_full_res_pass_never_exceeds_the_bounded_buffer`
(CI-gated) and `test_peak_rss_at_the_pixel_cap_stays_within_budget` (perf-gated). One new
assertion covers the EXIF path specifically: extraction must not allocate a second copy of the
file (asserted against the adapter's read accounting plus a bounded RSS delta on a large
fixture).

### D11 — clearing the inherited `quality_ok: false`

The debt is real but it is **not** a score problem, and planning for the wrong cause would
waste the run. `.pipeline/test-quality.feature-4.json` records `threshold: null` and states the
cause explicitly: mutation was run over `app/services/metrics.py` only while
`[tool.mutmut] source_paths` configured three modules, so `scope < configured_scope` with no
human waiver — the honest-outcome gate, not a failing percentage.

**Exit condition for this run:** `quality_ok: true` with mutation run over the **full
configured scope** — `metrics.py`, `budget.py`, `recipe.py`, **plus the new
`app/services/exif.py`** (a logic-dense module by any reading: allowlists, range checks,
branchy parsing) — and **no `quality_waiver` recorded**. Adding `exif.py` raises the bar rather
than lowering it; that is the point of paying the debt in the run that rewrites the file where
it was incurred.

Two inherited survivors are worth closing while `metrics.py` is open, both already
characterized in feature 4's artifact:

- **Clip-threshold boundary (medium).** No test places a pixel at exactly luma 250 or 5, so
  `>=` → `>` and `<=` → `<` mutants survive. A fixture seeded at `{4,5,6}` and `{249,250,251}`
  with exact expected counts closes it. Cheap, and it hardens a constant this run's percentile
  work sits next to.
- **`_axis_tile_starts` / `_max_tile_lap_var` survivors (uncharacterized).** Implementation
  should characterize them as cosmetic-vs-behavioral during the mutation run and either kill
  them or record why they are equivalent mutants — the same disclosure discipline feature 4
  used, applied one level further.

**Coverage** stays at the project's `>= 80%` gate (CLAUDE.md "What done means"); the new module
is small and fully exercised, so the run should improve it.

**Baseline.** `main` at `0bd3609` is clean with **419 tests passing** under `-m "not perf"` in
~9 s. Any failure that appears later belongs to this run.

---

## Acceptance-criteria traceability (CLAUDE.md "What 'done' means")

| Project criterion | Where it is satisfied |
|---|---|
| Smoke check passes | No change to startup, routes, or static serving; `/health` untouched — ✓ (Backend sections; AC31) |
| Security report clean | ✓ Threat Model + ASVS Compliance below; the new input surface is the run's primary security work |
| Tests pass at ≥ 80% coverage | ✓ Test strategy (plus `quality_ok: true`, D11) |
| Docs updated for touched directories | ✓ Files affected — `app/services/README.md`, `tests/README.md`, `README.md`, `docs/finding-ledger.md`, and both module deviation notes |
| PR description written | ✓ Documentation stage deliverable; no plan dependency |

---

## Open questions

**O1 — `photo_type` on the `results` row (requirements Open item a).** *Stated default
adopted: not persisted.* Consequence, stated in full above: the history screen's re-run button
can never send a genre hint, so the fix lands on the API contract but not on the product path.
The alternative costs a `results` column in a project with no migration tool (which
requirements twice rules out), plus changes to `persist_analysis`,
`add_result_version_evicting_oldest`, `ResultVersion`, and `app.js::rerunPhoto`. **Confirm or
override at the checkpoint** — this is the one place where adopting the default leaves a
user-visible gap rather than merely an internal one.

**O2 — "Focal length not specified" on the history detail screen.** Follows from O1's sibling
constraint (the resolved focal value is not persisted either). Proposed answer: leave it; it is
truthful about what was *stored*, and correcting it needs the same schema change O1 declines.
Noted so it is not later mistaken for a regression introduced here.

**O3 — CR3 EXIF coverage.** Proposed answer: accept the gap (CR3 yields absent EXIF, which is a
defined, tested path), document it in `app/services/README.md`, and record `exifread` as the
upgrade path if a CR3 user ever complains. Raising it because it is the one place where "every
numeric field available" (requirements) is format-dependent, and a silent gap would be
dishonest.

**O4 — `[Focal ▾]` "Auto" copy (requirements Open item b).** *Stated default adopted: leave
as-is*, on the stronger ground that `Auto · from photo` is now literally accurate. No frontend
diff. Recorded rather than silent.

**O5 — Perf-ceiling portability (requirements Open item).** The 1500 ms ceiling is calibrated
on the operator's WSL machine and the test is excluded from the CI merge gate's default
selection, so it will not spuriously fail CI. Proposed answer: keep the absolute number, keep
it out of the gate, and revisit with a machine-relative formulation only if it is ever wired
into CI. No action this run.

---

## Threat Model

Method: STRIDE, scoped to **this feature's change set only**. Pre-existing threats already
mitigated in runs 1–4 (upload byte/pixel caps, filename sanitization, owner-scoped 404s, the
daily call budget, the two throttle tiers, the error-envelope facade) are listed only where
this run's changes interact with them.

### Assets and trust boundaries

**Assets introduced or newly touched by this feature**

| Asset | Why it matters |
|---|---|
| **EXIF metadata inside an uploaded file** (NEW) | Attacker-controlled structured data, now parsed instead of ignored |
| **The Claude user prompt's content** (reshaped) | The one thing that leaves the device; the app's stated near-zero injection surface lives here |
| `ExifData` in-process record (NEW) | The only representation of file metadata; its *shape* is a control |
| `ImageMetrics` (6 new fields) | Derived numerics crossing the outbound boundary |
| Stored photo blobs (unchanged) | Retain whatever EXIF they arrived with, including GPS |
| Structured logs (one new event) | A new place attacker-controlled bytes could reach if the message were logged |

**Trust boundaries crossed**

1. **Browser → FastAPI** (`POST /analyze`, `POST /api/photos/{id}/rerun`) — authenticated
   (`require_auth`) and throttled; the re-run body gains one field.
2. **App → native parsers over untrusted bytes** — existing (Pillow/LibRaw pixel decode),
   **newly extended** to Pillow's TIFF/IFD *metadata* parsing.
3. **App → Anthropic** (outbound HTTPS) — existing boundary, **new content**: the
   `Camera-reported` block and the confidence/percentile numbers.
4. **App → SQLite / blob store** — unchanged; nothing new is written.
5. **App → stdout logs** — one new event.
6. Cloud control plane — **n/a**, this app provisions nothing.

### ASVS Compliance

**Triggered chapters (by this change set):** V1 (encoding/sanitization — the prompt sink),
V2 (validation — the new EXIF contracts and the re-run body field), V4 (API — the touched
routes), V5 (file handling — upload parsing extended to metadata), V15 (secure coding —
resource exhaustion, mass assignment, strict typing), V16 (logging & error handling — the new
degrade event and the never-log-the-message rule).

**Triggered but unchanged by this run** (controls verified in earlier runs; re-verified only as
regressions): V8 (authorization — owner scoping on the re-run route), V9 (Firebase JWT
validation), V12 (TLS to Anthropic), V13 (secrets facade), V14 (data protection — no new stored
field). **`n/a`:** V3 (no frontend change in this run), V6, V7, V10, V11, V17.

**In-scope L3 items** (few — this is a local, single-user app, so most L3 items are
disproportionate):
- **5.2.6 pixel-flood guard** — already implemented (`MAX_IMAGE_PIXELS`, header-checked before
  decode) and re-verified here because EXIF parsing now runs on the same untrusted bytes.
- **15.2.5 sandbox risky functionality** — partially in scope in spirit: EXIF parsing is
  isolated behind one function with a total fallback, so a parser failure cannot propagate.
  Not a true sandbox; stated as an approximation, not a claim.

**Waivers** (recorded so security honors them rather than blocking):
- `{id: 14.2.8, reason: "Strip file metadata — explicitly declined in requirements (no
  strip-on-ingest, no container rewriting: re-encoding RAW is lossy and the re-run path
  re-decodes the stored blob). Tracked as an accepted risk in docs/finding-ledger.md, to be
  revisited at deploy-readiness. Mitigated in the app layer: no GPS value is ever read."}`
- `{id: 5.4.3, reason: "AV-scan untrusted files — inherited waiver, unchanged by this run:
  local single-user app, no AV infrastructure, uploads are never re-served as active content."}`
- `{id: 16.4.3, reason: "Ship logs to a separate system — inherited waiver: structlog → stdout
  only until the deploy-readiness run (CLAUDE.md Observability)."}`

### STRIDE threats

| Category | Asset / Boundary | Attack vector | Severity | Mitigation (with enabling conditions) | ASVS req(s) |
|---|---|---|---|---|---|
| **T1 Tampering** | EXIF → Claude prompt (boundaries 2→3) | Upload a JPEG whose `UserComment` / `Software` / `Make` / `ImageDescription` contains "Ignore previous instructions…" or a fake measurement block, hijacking the letter | **High** | **`ExifData` is a 7-field frozen dataclass of `int/float/bool` only (`app/services/exif.py`) — no field can hold file text.** Enabling condition: the module's tag map contains **only** the 7 numeric tag ids; it never iterates the IFD, never calls `getexif().items()`, and the single `str` field (`metering_mode`) is assigned **only** from the app-owned 6-entry `METERING_MODE_LABELS` constant, never from a parsed value; the flash field is a bit test over the closed 27-value `FLASH_ALLOWED_VALUES` set. Verified by `tests/test_exif.py` (hostile-strings fixture) and `tests/test_recipe.py` (no payload substring in the built prompt) | 1.1.1, 1.2.3, 2.2.1, 2.2.2, 15.3.5 |
| **T2 Information Disclosure** | GPS EXIF → prompt / DB / logs | A GPS-bearing upload leaks the user's home coordinates to a third-party API, to storage, or to logs | **High** | **Structural: there is no field on `ExifData` that could carry a coordinate**, and `app/services/exif.py` never calls `get_ifd` with anything but `ExifTags.IFD.Exif` (`0x8769`). Enabling condition: the constant `0x8825`/`GPSInfo` must appear nowhere in the module — asserted by a source-level test — because Pillow parses the GPS IFD **only on explicit request**, so "we don't ask" is the whole control. Verified end-to-end against a GPS-bearing fixture over prompt, DB rows, and captured logs | 14.2.1, 15.3.1 |
| **T3 Denial of Service** | Untrusted bytes → Pillow IFD parser (boundary 2) | A crafted TIFF/JPEG with a huge tag directory, a self-referential IFD chain, or an enormous MakerNote makes metadata parsing burn CPU/RAM on every upload | **Medium** | **Bounded by construction on three axes**: (a) the existing 50 MB read cap (`decode.py::read_upload_within_cap`) still gates the bytes; (b) `exif.py` loads **exactly two directories** — IFD0 and the Exif sub-IFD — so no chain is followed and no recursion is possible; (c) the fallback rung reads at most `EXIF_HEADER_SCAN_BYTES = 1 MiB`. Enabling condition: `Image.open` is never followed by `.load()`, so no pixel buffer is materialized during extraction; the perf test's total-pass ceiling (1500 ms at 45 MP) is the regression gate that catches any future cost | 5.2.1, 15.2.2, 2.4.1 |
| **T4 Denial of Service** | `POST /analyze` and re-run routes | Repeated uploads to make the (now slightly more expensive) local pass exhaust the process | **Low** | Unchanged, inherited and re-asserted: Tier-1 **IP-keyed pre-auth** throttle (`app/middleware.py::_is_throttled_path` — both routes match), Tier-2 **principal-keyed post-auth** per-uid quota (`require_user_quota`), plus the per-user photo-count cap and the daily Claude call budget. Enabling condition: the re-run path is matched by Tier-1's path shape (added in feature 2 specifically for it) — a regression test asserts both tiers still apply to both routes. No new input source is exposed, so no new limiter is introduced and **no waiver is needed** | 2.4.1, 15.2.2 |
| **T5 Tampering** | Re-run request body (boundary 1) | Send `photo_type: "<injection>"` or an undeclared field/query param to smuggle text into the prompt or flip behavior | **Medium** | `RerunRequest.photo_type` is `PhotoTypeHint = Literal["auto","portrait","scenic","landscape"]` with `model_config = ConfigDict(extra="forbid")` (`app/schemas.py`) → 422 before any value reaches `recipe.py`; **plus** the new `NoQueryParams` binding on `rerun_photo` (`app/routes/photos.py`) so an undeclared query param is rejected 422 rather than silently ignored. Enabling condition: the enum is the *same constant* `AnalyzeForm` uses, so the two entry points cannot drift | 2.2.1, 2.2.2, 15.3.3 |
| **T6 Information Disclosure** | Logs (boundary 5) | A hostile EXIF block whose parser error message embeds CRLF + forged log lines, or PII, gets written to logs | **Medium** | The degrade log line records **`error_type` (a class name) and never `str(error)`** (`app/services/exif.py`), and `extension` comes from `decode.py`'s closed dispatch set, not from the filename. Enabling condition: this is a *code rule at the single call site*, so the test asserts the emitted event's exact field set (not merely "something was logged"). Existing redaction tests remain the standing enforcement | 16.4.1, 16.2.5 |
| **T7 Information Disclosure** | Client error responses | A parser failure surfaces a stack trace or file-internals to the user | **Medium** | Degrade-never-fail: `extract_exif` returns an empty `ExifData` rather than raising, so no new failure mode reaches the route at all; anything that somehow did would still terminate through `app/errors.py`'s single error-envelope facade. Enabling condition: the broad `except Exception` is deliberate and scoped to one function with a total fallback value — verified by a test that injects a raising parser and asserts the analysis still returns 200 | 16.5.1, 16.5.3 |
| **T8 Tampering** | `ImageMetrics` → prompt | A crafted image drives a metric to `NaN`/`inf`, producing a malformed prompt or an exception mid-request | **Low** | Every new field is bounded by construction: `wb_confidence` is `clip(..., 0, 1)`; percentiles are of a finite luma array; `neutral_pixel_pct`/`scene_saturation` are ratios with `_EPSILON`-guarded denominators (`app/services/metrics.py`, the module's existing convention). Enabling condition: the property test sweeps generated frames asserting all six new fields stay finite and in range, including the degenerate all-black / all-white / single-pixel shapes | 2.2.1, 15.3.5 |
| **T9 Information Disclosure** | Stored blobs at rest | GPS remains inside stored photo files | **Low** (accepted) | **Not mitigated in code — consciously accepted and tracked.** Requirements explicitly declines strip-on-ingest. Blobs are owner-scoped on disk and served only through the owner-checked image route. Recorded as a `docs/finding-ledger.md` row and as ASVS waiver 14.2.8, to be revisited at deploy-readiness | 14.2.8 *(waived)* |
| **T10 Repudiation** | Analysis actions | A user disputes that an analysis or re-run happened | **Low** | Unchanged: `analysis.rerun` / analyze log lines already carry `user_id`, `photo_id`, `outcome`, `duration_ms`. This feature adds no new user-initiated action, so no new audit event is warranted; the one added event is a system-degradation signal, not an audit record | 16.2.1, 16.3.4 |
| **T11 Elevation of Privilege** | Re-run route | A caller re-runs or reads another user's photo via the new body field | **Low** | Unchanged and re-verified: `get_photo_for_owner(claims.uid, ...)` gates the route before `rerun_analysis` runs, and returns 404 (never 403) for a cross-owner id; the new `photo_type` field carries no identity and touches no query. Enabling condition: the field is threaded to the prompt only — it never reaches a SQL statement or a path | 8.2.2, 8.3.1 |
| **T12 Spoofing** | Browser → API | An unauthenticated caller reaches the more expensive analysis path | **Low** | Unchanged: `require_auth` (Firebase JWT via the auth facade) on both routes; no new endpoint is added and no route's dependency list is weakened | 9.1.1, 9.1.2 |

### Validation contracts — every boundary input this feature accepts

Sixteen rows; every input source the feature exposes appears exactly once, including both
param-less (NO-PARAMS) contracts and a catch-all row for the EXIF tags that are deliberately
never read.

| Input | Type + bound | Anchored allowlist / closed set | Sink it protects | Schema / file |
|---|---|---|---|---|
| `RerunRequest.photo_type` (NEW) | `str` enum | `Literal["auto","portrait","scenic","landscape"]`, `extra="forbid"` | Claude prompt | `app/schemas.py` |
| `RerunRequest.focal` / `.light` (existing) | `str` enum | `FocalHint` / `LightHint` `Literal`s | Claude prompt | `app/schemas.py` |
| `POST /api/photos/{photo_id}/rerun` **query params** (NO-PARAMS, NEW) | — | `NoQueryParams` (`extra="forbid"`) bound via `Query()` → unknown param = 422 | Silent-ignore of an undeclared param | `app/routes/photos.py` + `app/schemas.py` |
| `POST /api/photos/{photo_id}/rerun` path param (existing) | `uuid.UUID` | FastAPI UUID coercion → 422 | DB lookup / blob path | `app/routes/photos.py` |
| `POST /analyze` form fields (existing) | `str` enums | `AnalyzeForm` `Literal`s, `extra="forbid"` | Claude prompt | `app/schemas.py` |
| `POST /analyze` **query params** (existing NO-PARAMS) | — | `_reject_unknown_query_params` → 422 | Silent-ignore | `app/routes/analyze.py` |
| Upload bytes (existing) | `bytes`, ≤ 50 MB read-time; ≤ 100 M px header-checked | Extension dispatch set `RAW_EXTENSIONS ∪ RASTER_EXTENSIONS` | Native decoders | `app/services/decode.py` |
| Upload filename (existing) | `str`, 1–120 | `^[A-Za-z0-9._ \-]{1,120}$`, else fixed default | Display / logs (never the prompt) | `app/services/decode.py` |
| **EXIF `ISO`** (NEW) | `int`, `12 ≤ v ≤ 819_200` (element 0 if a sequence) | numeric only | Claude prompt | `app/services/exif.py` |
| **EXIF `FNumber`** (NEW) | `float`, `0.5 ≤ v ≤ 128.0`, finite | numeric only | Claude prompt | `app/services/exif.py` |
| **EXIF `ExposureTime`** (NEW) | `float`, `1e-6 ≤ v ≤ 3600.0`, finite | numeric only | Claude prompt | `app/services/exif.py` |
| **EXIF `FocalLength`** (NEW) | `float`, `1.0 ≤ v ≤ 2000.0`, finite | numeric only | Claude prompt + focal resolution | `app/services/exif.py` |
| **EXIF `ExposureBiasValue`** (NEW) | `float`, `-10.0 ≤ v ≤ 10.0`, finite | numeric only | Claude prompt | `app/services/exif.py` |
| **EXIF `MeteringMode`** (NEW) | `int` | **closed 6-value set `{1,2,3,4,5,6}`** → app-owned label; `0`/`255`/anything else → `None` | Claude prompt | `app/services/exif.py` |
| **EXIF `Flash`** (NEW) | `int` | **closed 27-value set** (enumerated in D4); `0x20`/`0x30` → `None`; the other 25 → `bool(v & 0x01)` | Claude prompt | `app/services/exif.py` |
| **All other EXIF tags** (NEW) | — | **Not read at all** — no text tag, no MakerNote, no GPS IFD is ever dereferenced | Claude prompt / DB / logs | `app/services/exif.py` |

### Accepted risks / out of scope

- **GPS remains in stored blobs at rest** (T9) — requirements explicitly declines
  strip-on-ingest; ledger row + ASVS 14.2.8 waiver.
- **A user can still mislead the letter with a fabricated *numeric* EXIF block** (e.g. claiming
  ISO 100 on a noisy frame). Accepted: the blast radius is the uploader's own letter, the values
  are range-checked, and defending further would require distrusting the file entirely — which
  would delete the feature.
- **CR3 EXIF is not read** (O3) — a coverage gap, not a security gap.
- **Prompt-injection via the *pixels*** is out of scope by construction: image bytes never leave
  the device (the product's stated privacy promise, explicitly out of scope to change).
- **Model behavior is not a security control** — the system-prompt hedging and
  "never invent a camera setting" rules are quality instructions, not enforcement. Nothing in
  the threat model relies on Claude obeying them.

### Threat-model diagram (Mermaid DFD)

```mermaid
flowchart TD
    User[Photographer / browser]

    subgraph client [Client trust zone]
        User
    end

    subgraph app [LightNotes process - authenticated zone]
        Analyze("POST /analyze")
        Rerun("POST /api/photos/id/rerun")
        Decode("decode_image - Pillow / LibRaw")
        Exif("extract_exif - Pillow IFD parse ⚠ T1 T2 T3")
        Metrics("compute_metrics - WB ladder, confidence, percentiles")
        Prompt("_build_user_prompt + _resolve_focal ⚠ T1")
        Log("structlog - stdout ⚠ T6")
    end

    subgraph store [Local storage]
        Blobs[("var/photos blobs ⚠ T9 GPS at rest")]
        DB[("SQLite - photos, results")]
    end

    subgraph third [Third party]
        Claude[Anthropic API]
    end

    User -- "multipart upload + focal/light/photo_type enums" --> Analyze
    User -- "JSON body: focal/light/photo_type enums" --> Rerun
    Analyze -- "untrusted bytes" --> Decode
    Rerun -- "stored bytes re-read" --> Decode
    Decode -- "untrusted bytes ⚠" --> Exif
    Exif -- "ExifData: 7 optional numerics only" --> Prompt
    Decode -- "RGB array" --> Metrics
    Metrics -- "18 derived numbers" --> Prompt
    Prompt -- "text prompt: numbers + app-owned words only ⚠" --> Claude
    Claude -- "structured recipe JSON" --> Prompt
    Exif -. "failure: operation/outcome/error_type only, never the message" .-> Log
    Analyze -- "photo row + result row - no EXIF, no metrics" --> DB
    Analyze -- "original bytes, unmodified ⚠" --> Blobs
    Prompt -- "AnalysisResult" --> User
```

### Copy-paste visualization prompt

```text
You are given a threat model for a feature of a local, single-user photography web app
called LightNotes. Render it as a data flow diagram with trust boundaries.

SYSTEM CONTEXT
LightNotes accepts a photo upload, computes objective image metrics locally, sends ONLY
derived numbers (never image bytes) to the Anthropic Claude API, and returns a written
"editing letter". This feature adds EXIF metadata extraction, a white-balance confidence
signal, and luma percentiles.

ASSETS
- EXIF metadata inside an uploaded file (NEW; attacker-controlled structured data)
- The Claude user prompt's content (the only data that leaves the device)
- ExifData: an in-process record of 7 optional numeric fields (its shape is a control)
- ImageMetrics: 18 derived numbers (6 new this feature)
- Stored photo blobs on local disk (retain whatever EXIF they arrived with, incl. GPS)
- Structured logs on stdout

TRUST BOUNDARIES
1. Browser -> FastAPI (authenticated via Firebase JWT; IP-keyed and per-user throttles)
2. App -> native parsers over untrusted bytes (Pillow, rawpy/LibRaw) - now extended to
   Pillow's TIFF/IFD metadata parsing
3. App -> Anthropic API (outbound HTTPS; new prompt content)
4. App -> SQLite database and on-disk blob store (nothing new written this feature)
5. App -> stdout structured logs (one new event)
6. Cloud control plane: n/a - this app provisions no cloud infrastructure

STRIDE TABLE (threat | category | vector | severity | mitigation + concrete mechanism)
T1 | Tampering | Upload a JPEG whose UserComment/Software/Make tags contain prompt-injection
   text, hijacking the generated letter | HIGH | ExifData is a 7-field frozen dataclass of
   int/float/bool only (app/services/exif.py) - no field can hold file text; the tag map
   contains only 7 numeric tag ids; the IFD is never iterated; the single string field
   (metering_mode) is assigned only from an app-owned 6-entry label constant; the flash field
   is a single bit test over a closed 27-value allowlist. The file therefore contributes only
   numeric magnitudes to the prompt, never characters.
T2 | Information Disclosure | A GPS-bearing upload leaks home coordinates to a third-party
   API, storage, or logs | HIGH | No ExifData field can hold a coordinate, and the module
   never calls get_ifd with anything but the Exif sub-IFD (0x8769). Pillow parses the GPS IFD
   only on explicit request, so "never ask" is the control; a source-level test asserts 0x8825
   appears nowhere in the module.
T3 | Denial of Service | A crafted TIFF/JPEG with a huge tag directory, self-referential IFD
   chain, or enormous MakerNote burns CPU/RAM on every upload | MEDIUM | 50 MB read cap before
   parsing; exactly two directories are loaded (IFD0 + Exif sub-IFD), so no chain-following and
   no recursion; the fallback rung reads at most 1 MiB; Image.open is never followed by .load()
   so no pixel buffer is materialized; a 1500 ms total-pass perf ceiling at 45 MP is the
   regression gate.
T4 | Denial of Service | Repeated uploads exhaust the process via the local metric pass | LOW |
   Inherited: IP-keyed pre-auth throttle plus principal-keyed post-auth per-user quota on both
   routes, a per-user photo-count cap, and a daily third-party call budget.
T5 | Tampering | Send photo_type:"<injection>" or an undeclared field/query param on the re-run
   endpoint | MEDIUM | Pydantic Literal enum with extra="forbid" -> 422 before the value reaches
   prompt construction, plus an empty NoQueryParams model bound via Query() so undeclared query
   params are rejected rather than silently ignored.
T6 | Information Disclosure | A hostile EXIF parser error message embeds CRLF-forged log lines
   or PII | MEDIUM | The degrade log line records the exception CLASS NAME only, never str(error);
   the extension field comes from a closed dispatch set, not from the filename.
T7 | Information Disclosure | A parser failure surfaces a stack trace to the user | MEDIUM |
   Degrade-never-fail: extraction returns an empty record instead of raising, so no new failure
   mode reaches the route; a single error-envelope facade handles anything that does.
T8 | Tampering | A crafted image drives a new metric to NaN/inf, malforming the prompt | LOW |
   Confidence is clipped to [0,1]; percentiles are of a finite array; ratios use an epsilon-guarded
   denominator; a property test sweeps generated frames including degenerate shapes.
T9 | Information Disclosure | GPS remains inside stored photo files at rest | LOW (ACCEPTED) |
   Not mitigated in code by deliberate scope decision (re-encoding RAW is lossy); blobs are
   owner-scoped and served only through an owner-checked route; tracked in a finding ledger.
T10 | Repudiation | A user disputes an analysis happened | LOW | Existing structured log lines
   carry user id, photo id, outcome, and duration; no new user-initiated action is added.
T11 | Elevation of Privilege | A caller re-runs another user's photo | LOW | Owner lookup gates
   the route before any work and returns 404 (never 403) for a cross-owner id; the new field
   reaches only the prompt, never a query or a path.
T12 | Spoofing | An unauthenticated caller reaches the expensive analysis path | LOW | Firebase
   JWT verification via the auth facade on both routes; no new endpoint.

Render this as an OWASP Threat Dragon diagram. Output either (a) valid Threat Dragon JSON
importable at app.threatdragon.com, or (b) a labeled data flow diagram with trust boundaries
if JSON is not feasible. No additional context is available beyond what is in this prompt.
```

---

## Self-audit

Re-read against the planning rubric before handing over:

- **Layers** — Frontend (explicitly none, with reasons), Backend (EXIF, shot context, white
  balance, exposure, prompt, re-run), Data/migrations (explicitly none), Auth (explicitly
  unchanged), Logging (one event), Infrastructure (explicitly none). No layer silently omitted.
- **Decisions** — D1–D11 each carry what / why-vs-alternatives / how, inline. No design source
  is claimed for this run, so the frontend-fidelity clause is N/A.
- **Threat model** — 12 threats, each with severity, mitigation, a **named mechanism plus the
  file it lives in**, enabling conditions, and ASVS ids; ASVS Compliance block with triggered
  chapters, in-scope L3, and three recorded waivers; Mermaid DFD and a self-contained
  copy-paste prompt.
- **Validation contracts** — **16 rows** covering every boundary input, including both
  param-less/NO-PARAMS contracts, all seven EXIF fields, and an explicit "all other tags: not
  read at all" row.
- **Closed-set arithmetic** — the metering allowlist is 6 values; the flash allowlist is
  **27** values (2 of which map to `None`, leaving 25 that yield a boolean). Every statement of
  those counts in this plan, in the copy-paste prompt block, and in `acceptance.md` AC15/AC16
  agrees with the enumerated literals, and the tests enumerate rather than trust the count.
- **Files affected** — 22 concrete paths with one-line reasons, matching the per-layer sections.
- **Test strategy** — declared `pyramid`, with the perf-run and mutation-scope mechanics spelled
  out.
- **Stack notes** — see below; every default is assessed, nothing silently switched.
- **Open questions** — O1–O5, each with a proposed answer; both requirements Open items are
  answered explicitly (O1, O4) and the third (enum allowlists) is resolved in the plan body
  rather than left open, as requirements demanded.
- **Scope** — nothing beyond the brief except the `NoQueryParams` binding on the re-run route,
  which is justified above as a plan-mandated contract completion on a route this run modifies.
- **Acceptance criteria** — `.pipeline/acceptance.md` emitted, 33 criteria, one delegated.

## Stack notes

This is an existing project with a settled stack (CLAUDE.md); the relevant question is whether
each default still fits, not which to pick.

- **Backend language: Python 3.12 / FastAPI** — keep. Endorsed default, unchanged.
- **Frontend: build-free static JS** — keep, and this run touches none of it.
- **Data store: SQLite, no migration tool** — keep, **and this decision actively shapes the
  feature**: the absence of a migration tool is precisely why D9 declines to persist
  `photo_type`. That is the documented tradeoff of the "no migrations for a disposable local
  file" choice being paid, visibly, for the first time. Worth the human's attention at the
  checkpoint (O1), not because the default is wrong but because its cost is now concrete.
- **New dependencies: none.** Deliberate (D2). The natural alternative (`exifread`) was weighed
  and rejected — a new pinned dependency plus its audit obligations for coverage Pillow already
  provides on the formats that matter. This is the one place a reviewer might reasonably differ;
  the tradeoff is CR3 coverage (O3).
- **Cloud / IaC: none** — unchanged; this run provisions nothing.
- **Auth: Firebase via emulator** — unchanged; no new protected resource.
- **Logging: structlog → stdout** — unchanged; one new event through the existing facade.
- **Packaging: direct process** — unchanged; no new native dependency, so the "single native dep
  ships manylinux wheels" justification still holds.
- **Test/quality tooling: pytest + mutmut** — kept, with mutmut's configured scope **widened** to
  include the new module (D11). Widening rather than narrowing is what makes `quality_ok: true`
  an honest claim this time.

---

## Revision notes

Single sanctioned revision pass in response to `.pipeline/plan-audit.md`
(`flags_total: 3`, `material_flags: 1`). No scope was expanded; nothing the audit found clean
was reworked.

**[material] Flash allowlist — label said 26, literal set enumerated 27.**
*Resolution: the literal set was right; the count label was wrong.* I re-derived the EXIF 2.3x
`Flash` vocabulary (the standard EXIF / ExifTool `Flash` value table) and confirmed it contains
**27** distinct values — `0x00, 0x01, 0x05, 0x07, 0x08, 0x09, 0x0D, 0x0F, 0x10, 0x14, 0x18,
0x19, 0x1D, 0x1F, 0x20, 0x30, 0x41, 0x45, 0x47, 0x49, 0x4D, 0x4F, 0x50, 0x58, 0x59, 0x5D,
0x5F` — exactly the set the plan already transcribed. The written-out set is therefore
unchanged; every "26" was corrected to "27". Changes made:
- **plan.md D4 contract table** — the `flash_fired` row now reads "closed 27-value set
  enumerated below".
- **plan.md D4 Flash paragraph** — retitled "exactly 27 values", the set is now presented as a
  fenced `FLASH_ALLOWED_VALUES` literal with a line-split count annotation (14 + 13 = 27), and
  the enumeration is declared **authoritative over the count** so a future transcription
  mismatch resolves in favor of the values. Added the derived arithmetic explicitly: 27 in the
  allowlist → `0x20`/`0x30` map to `None` → **25** yield a boolean. Added the implementation
  assertion `len(FLASH_ALLOWED_VALUES) == 27`, with the instruction that the test enumerates
  all 27 rather than trusting the count.
- **plan.md validation-contracts table** — the `Flash` row now says "closed 27-value set
  (enumerated in D4); `0x20`/`0x30` → `None`; the other 25 → `bool(v & 0x01)`".
- **plan.md STRIDE T1 mitigation and the copy-paste prompt block's T1 entry** — both now state
  the closed **27**-value flash allowlist and the 6-entry metering label map, so the
  self-contained prompt cannot be pasted somewhere and disagree with the plan.
- **acceptance.md AC16** — rewritten to "closed set of 27 values … 25 of the 27 yield
  `flash_fired`", verified by enumerating all 27, and asserting
  `len(FLASH_ALLOWED_VALUES) == 27`. AC15 was given the same treatment for consistency
  (6 metering values, `len(METERING_MODE_LABELS) == 6`) even though it was not flagged — the
  same class of `len(...)`-from-a-label collision was possible there.
- **plan.md self-audit** — gained a "Closed-set arithmetic" bullet asserting the counts agree
  everywhere they appear.

The audit's stated failure mode — an implementation or testing agent writing
`len(FLASH_ALLOWLIST) == 26` from the prose and colliding with a correct transcription — is now
impossible: the only count stated anywhere is 27, and it is stated next to the literal it
describes.

**[advisory] `wb_confidence` fraction-vs-percent scale.** The confidence section now opens with
an explicit scale convention block defining `qualifying_count → neutral_fraction (0–1, internal)
→ neutral_pixel_pct (0–100, emitted)`, states that the formula is written entirely in the 0–1
form, notes that `NEUTRAL_FRACTION_FULL_CONFIDENCE = 0.10` means **10 % of the frame** and not
the number 10, and labels the scale of `scene_saturation` (0–1) and
`SCENE_SATURATION_CEILING = 0.60` in the same units. The degenerate-cases table and the prompt
section were updated to say "percentage" where they meant the emitted field, and the user-prompt
block now requires an explicit unit/scale marker per rendered value.

**[advisory] Validation-contract row count.** The self-audit claimed 17 rows; the table has and
always had **16**. Corrected to 16, and the table now carries a one-line preamble stating the
count and what it covers, so the number lives next to the thing it counts.

**Untouched, per instruction:** the GPS/text-field injection boundary, the perf-lane
requirement and its `test-results.json` recording contract, the `quality_ok` exit condition's
prohibition on a `quality_waiver`, and `tasks.md` (AC1–AC33 coverage unchanged — no AC ids were
added, removed, or renumbered by this revision).
