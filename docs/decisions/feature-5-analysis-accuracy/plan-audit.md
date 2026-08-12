---
audited_at: 2026-08-11T20:52:10Z
plan_sha256: d4b291a93b3806fa3ac8fe2e3c2d1e66ddead15a620ee69c28e41177bd1e25e4
flags_total: 3
material_flags: 1
critical_flags: 0
revision_recommended: true
dependencies_checked: 0
dependencies_unverified: 0
---

## Focus here first

- **[material] `Flash` allowlist cardinality contradicts its own literal set.** D4 and the
  Validation-contracts table both label the closed set "the documented, closed **26-value**
  vocabulary" (plan.md lines 237, 240, 886; also restated in the Mermaid copy-paste prompt),
  but the literal set written out at line 239–240 contains **27** distinct values (verified by
  enumeration: `{0x00,0x01,0x05,0x07,0x08,0x09,0x0D,0x0F,0x10,0x14,0x18,0x19,0x1D,0x1F,0x20,
  0x30,0x41,0x45,0x47,0x49,0x4D,0x4F,0x50,0x58,0x59,0x5D,0x5F}` → `len() == 27`). AC16 says
  "exhaustive over the **26 values**" and T1's task (T1) test plan is table-driven off this
  same table. An implementer/tester who trusts the "26" label to write
  `assert len(FLASH_ALLOWLIST) == 26` will either fail against their own correct
  transcription of the literal set or be tempted to drop a legitimate value to force the count
  to match — exactly the class of defect item #2 in the audit brief called out for scrutiny
  ("planning must define the value sets... completely"). This is the one closed-set allowlist
  requirements demanded get right, so a cardinality/literal mismatch inside the plan itself is
  material: implementation and testing both read only this file and have no way to resolve
  which of "26" or "the 27 listed values" is authoritative.
- **[advisory] `population_term`'s `neutral_fraction` input is never tied explicitly to the
  `neutral_pixel_pct` field.** The `wb_confidence` formula (plan.md ~371–374) reads
  `population_term = clip(neutral_fraction / NEUTRAL_FRACTION_FULL_CONFIDENCE, 0, 1)` but the
  only related `ImageMetrics` field defined nearby is `neutral_pixel_pct` ("percentage of the
  frame that qualified"). Nothing states whether `neutral_fraction` is `neutral_pixel_pct`
  divided by 100 or a separately-computed 0–1 ratio computed before scaling to a percentage.
  Downstream risk: implementation could plausibly divide the percentage value (0–100) by the
  0.10 constant instead of a 0–1 fraction, producing a `population_term` that is either always
  clipped to 1 (masking a real bug) or systematically wrong — and the property test (range
  `[0,1]`) and the three-scene ordering test would likely still pass because clipping absorbs
  the error and relative ordering across the canonical scenes could survive a uniform scale
  bug. Clarifying question: is `neutral_fraction` defined as `neutral_pixel_pct / 100.0`, or a
  distinct pre-scaling ratio computed once and reused for both the field and the confidence
  term?
- **[advisory] Self-audit's row count for the Validation-contracts table is off by one.**
  Self-audit (plan.md ~1042) claims "17 rows covering every boundary input"; the table
  (lines 870–887) has 16 data rows. Cosmetic — the table itself is complete and every input
  source is accounted for — but worth a quick human glance in case a row was meant to be
  present and was dropped during a revision.
- Everything else reads clean: dependency claim verified true (see below), no orphan/dangling
  tasks, STRIDE mechanisms are all concrete and file-anchored, the injection boundary and GPS
  exclusion are both structurally enforced *and* test-verified (not just aspirational
  wording), the perf-ceiling test is explicitly required to run outside the default `-m "not
  perf"` selection with results recorded to `test-results.json`, and the inherited
  `quality_ok` debt explicitly forbids a `quality_waiver` as a way out.

## Completeness

| Dimension | Status | Missing item | Blocks which agent | material/advisory |
|---|---|---|---|---|
| Layer sections present | ✓ | — | — | — |
| Acceptance criteria traced (CLAUDE.md "What done means") | ✓ | — | — | — |
| `acceptance.md` present, criteria individually traceable | ✓ | — | — | — |
| Task decomposition coverage (`tasks.md`, 9 tasks) | ✓ | Union of *ACs advanced* = AC1–AC33, no gaps; every task traces to a plan section; all `depends_on` reference real task IDs (verified by hand) | — | — |
| STRIDE mechanisms named (concrete, file-anchored) | ✓ | — | — | — |
| Input-surface controls complete (validation + rate-limit/waiver per source) | ✓ | Every boundary input (16 rows) carries a validation contract; both touched routes carry an explicit rate-limit criterion (AC32) with no waiver needed, correctly reasoned as "no new input source exposed"; per-owner tier confirmed principal-keyed post-auth, not IP-keyed | — | — |
| Param-less endpoint contract | ✓ | Re-run route explicitly gains the `NoQueryParams` binding this run (D9.4, AC22); `/analyze`'s existing NO-PARAMS contract restated | — | — |
| Data-protection complete | ✓ (n/a) | No new stored field this run; plan states this explicitly and gives the reasoning (`ExifData` is never persisted) | — | — |
| Object-level authorization tested | ✓ | Re-run route is owner-scoped; cross-owner 404 behavior stated as unchanged/re-verified (Auth section, T11); pre-existing regression test, not a new AC this run needed to add since the control is unmodified | — | advisory-level note only, not flagged separately |
| Authentication boundary tested | ✓ | Both routes keep `require_auth`, unchanged; stated explicitly (T12) | — | — |
| Safe-error handling tested | ✓ | AC13/T7 cover the new EXIF-parser failure path degrading to 200 with no client-visible error; existing error-envelope facade covers the rest | — | — |
| Security-property tests (T2-3…T2-6 triggers) | ✓ (n/a) | No token issuance/consumption, no session-lifecycle change, no multi-write/money operation, no password flow introduced by this run — none triggered | — | — |
| App-store submission criteria | ✓ (n/a) | No store target declared in `PROJECT.md`/Stack notes | — | — |
| DAST readiness | ✓ (n/a — pre-existing surface) | No new HTTP endpoint added this run; existing routes' DAST readiness is a prior-feature concern | — | — |
| ASVS compliance scoped | ✓ | Full `## ASVS Compliance` block: triggered chapters, in-scope L3 (2 items), 3 named waivers with reasons | — | — |
| Test strategy declared | ✓ | `pyramid`, with rationale tied to the pure-function-heavy nature of the new logic | — | — |
| Files affected concrete | ✓ | 22 files, each with a one-line reason | — | — |
| `Flash` allowlist cardinality | gap | Table/D4 say "26-value set"; literal set enumerates 27 values | Implementation (`app/services/exif.py`), Testing (`tests/test_exif.py`, AC16) | **material** |
| Validation-contracts self-audit row count | gap | Self-audit says "17 rows"; table has 16 | Human reviewer only (cosmetic) | advisory |

## Ambiguities

| Section | Quoted text | Downstream risk | Clarifying question | material/advisory |
|---|---|---|---|---|
| Backend — white balance, confidence formula | `population_term = clip(neutral_fraction / NEUTRAL_FRACTION_FULL_CONFIDENCE, 0, 1)` | Implementer may use `neutral_pixel_pct` (0–100 scale) directly instead of a 0–1 fraction, silently mis-scaling `wb_confidence`; clipping and ordering tests may not catch a uniform scale error | Is `neutral_fraction` exactly `neutral_pixel_pct / 100.0`, or a separately-computed ratio? | advisory |
| Backend — EXIF, D4 Flash allowlist | "the documented, closed **26-value** vocabulary" vs. the 27-element literal set two lines later | A test asserting the stated cardinality (`len == 26`) would contradict a correct transcription of the literal set | Which is authoritative — the count or the enumerated set — and what is the correct count? | material (see Focus/Completeness) |

## Proof-claim verification (provably/guaranteed/invariant/by-construction claims)

All "structural"/"by construction"/"invariant" claims in the plan carry a named enforcement
point and are backed by a specific test, not just prose:

| Claim (location) | Invariant | Enforcement point |
|---|---|---|
| "structurally impossible for a file-supplied character to reach the prompt" (EXIF intro) | No `ExifData` field can carry file text | `ExifData` is a 7-field frozen dataclass of `int/float/bool` only (type system); source-level test asserts the tag map has only 7 numeric ids; `tests/test_exif.py` hostile-strings fixture + `tests/test_recipe.py` no-substring-in-prompt assertion (AC10) |
| "This is a structural guarantee (the type system)" (D3) | GPS/text tags have nowhere to go | Same dataclass shape; GPS IFD (`0x8825`) never dereferenced, asserted by a source-level test (AC11) |
| "no character in the prompt originates from the file" (prompt invariant) | Only app-owned format strings / label lookups touch the user prompt | `tests/test_recipe.py` injection-payload exclusion assertion (AC10, AC19) |
| "preserved by construction" (memory bound) | EXIF extraction adds no pixel buffers | Existing `test_full_res_pass_never_exceeds_the_bounded_buffer` / `test_peak_rss_...` (AC26) plus new adapter read-accounting test (AC17) |
| "Bounded by construction on three axes" (T3 DoS) | Parsing cost is bounded independent of hostile tag structure | 50 MB read cap (existing), exactly-two-directories load, 1 MiB fallback cap, perf ceiling as regression gate (AC17, AC25) |
| "bounded by construction" (T8 Tampering, NaN/inf) | New metric fields stay finite and in `[0,1]`/valid range | `clip()` calls + epsilon-guarded denominators; property test sweep incl. degenerate shapes |

No unenforced "provably true" claims found — this dimension of the plan is in good shape.

## Cross-feature data-flow trace

Not applicable. This feature does not read data written by a prior feature under a different
principal/tenant key — EXIF is extracted per-request from the currently-uploaded/re-read blob
belonging to the same owner-scoped photo, not a cross-feature join.

## Dependency reality

No new dependencies. Verified against `pyproject.toml`: `pillow==12.3.0` is already an
existing pinned dependency (present since an earlier feature), and the plan's D2 explicitly
chose to use only Pillow, rejecting `exifread`/`piexif`/`pyexiv2`/an `exiftool` subprocess/a
hand-rolled parser — all as considered-and-declined alternatives, not additions. No line is
added to `pyproject.toml`'s `dependencies` list (the one `pyproject.toml` edit in "Files
affected" is a `[tool.mutmut]` scope widening, not a dependency change). The
`dependency-audit-policy` skill was **not invoked** — this is the correct, no-op outcome per
the task instructions.

## Version policy

No new dependencies — table intentionally empty (see Dependency reality above).

## Could not verify

Nothing — this run introduces no dependency, so there was no registry lookup to attempt.

## Repomix receipt check

`.pipeline/repomix-pack.xml` does not exist on disk, and the plan's frontmatter correctly
records `repomix_pack_sha256: n/a-no-pack` with an inline note explaining why. No flag — the
receipt is honest and matches the absence of a pack file (the F-M4-6 check only fires when a
pack exists but the receipt is missing or mismatched).
