---
audited_at: 2026-07-13T00:00:00Z
plan_sha256: 5d349ec403a69ec66445bb5ee8503ad02d042d3a4a19156741c347e91d8f27da
flags_total: 4
material_flags: 1
critical_flags: 0
revision_recommended: true
dependencies_checked: 9
dependencies_unverified: 0
---

# Plan audit — Feature 1: core flow + UI (LightNotes)

Audited `.pipeline/plan.md` (sha256 `5d349ec4...27da`) against `.pipeline/acceptance.md`,
`.pipeline/tasks.md`, `PROJECT.md`, `design/README.md`, and the applicable skill
conventions. `.pipeline/repomix-pack.xml` does not exist in this run, so the receipt
check (F-M4-6) is N/A — no flag.

## Focus here first

- **[material] DAST-1 (served-OpenAPI-schema readiness criterion) is asserted true in
  prose but explicitly declined as an acceptance criterion.** The plan states FastAPI's
  auto-served `/openapi.json` "satisfies the `dast-conventions` 'served schema' readiness
  item" but then says it is "kept advisory; **not** an acceptance criterion" — and indeed
  `acceptance.md` carries no DAST-1 criterion. Feature 1 serves a real HTTP surface
  (`/analyze`, `/health`), so per `dast-conventions` this is required, not opt-in
  (DAST-2/DAST-3 are correctly skipped since both endpoints are unauthenticated — that
  part is right). Fix is cheap: promote the existing prose claim to an AC14 in
  `acceptance.md` verified by an integration test asserting `/openapi.json` lists both
  routes.
- **[advisory] Two STRIDE rows name a mitigation without citing the file it lives in.**
  "Info Disclosure — image bytes" and "Elevation of Privilege — native image parser" give
  concrete mechanisms but no `Lives in`-style file citation (every other STRIDE row does).
  Both are inferable from `app/services/decode.py`/`app/services/recipe.py`, but security
  shouldn't have to infer it.
- **[advisory] New dependencies are unpinned in the plan.** Nine new PyPI packages are
  named in Stack notes with a stated intent to "pin exact versions in the lockfile," but
  no plan artifact commits to an actual version number — deferred wholesale to
  implementation. All nine are real, well-known packages (no slopsquat risk), so this is
  a determinism-policy nit rather than a blocker; see the Version policy table for the
  ≥14-day-old stable to pin.
- **[advisory] `react`/`react-dom` vendored UMD builds have no stated version either**
  (`app/static/vendor/react.production.min.js`, `react-dom.production.min.js`) — same
  unspecified-pin pattern as the PyPI deps, just outside a registry-checkable manifest.
  Recommend the plan or T7 pin an explicit React version (e.g. the current stable minus
  ~2-4 weeks) so the vendored file is reproducible/auditable.

No other blocking concerns. The completeness check, ambiguity audit, proof-claim
verification, and cross-feature data-flow trace are otherwise clean — see below.

## Completeness

| Dimension | Status | Missing item | Blocks which agent | material/advisory |
|---|---|---|---|---|
| Layer sections present | ✓ | — | — | — |
| Acceptance criteria traced | ✓ | All PROJECT.md deliverables map to AC1–AC13; `acceptance.md` lists file/layer + verification for each | — | — |
| Task decomposition coverage (tasks.md) | ✓ | Union of "ACs advanced" across T1–T9 covers AC1–AC13; every task traces to a real plan section; all `depends_on` IDs exist | — | — |
| STRIDE mechanisms named | gap | 2 of 9 rows (Info-Disclosure/image-bytes, EoP/native-parser) name a mechanism but not the file it lives in | security (verification) | advisory |
| Input-surface controls (validation + rate-limit-or-waiver) | ✓ | AC6 (validation+sink+encoding) and AC7 (rate-limit, correctly IP-keyed pre-auth — no auth exists to key on) cover the one input source; `GET /health` param-less contract stated with rationale | — | — |
| Data-protection | ✓ (N/A) | No stored data; Data section explicitly states none and why | — | — |
| Object-level authorization | ✓ (N/A) | No owner-scoped resources | — | — |
| Authentication boundary | ✓ (N/A) | No authenticated endpoints | — | — |
| Safe-error handling | ✓ | AC5/T5 assert forced-error → generic envelope, fail-closed | — | — |
| Security-property tests (T2-3…T2-6) | ✓ (N/A) | No tokens/sessions/multi-write/password-reg triggers; plan states each is N/A | — | — |
| App-store submission criteria | ✓ (N/A) | No store target declared | — | — |
| DAST readiness | gap | Served HTTP surface but DAST-1 not carried as an acceptance criterion (declared advisory-only instead) | testing/security (DAST layer has no AC to verify against) | **material** |
| ASVS Compliance block | ✓ | Triggered chapters, N/A chapters, waivers with reasons, "L3: none" all present | — | — |
| Test strategy declared | ✓ | `pyramid`, with rationale | — | — |
| Files affected concrete | ✓ | Full path + one-line reason per file, backend/frontend/tests/project | — | — |

## Ambiguities

None found. No vague directives (`appropriately`/`as needed`/`etc.`/`where appropriate`),
no undefined referents, no unresolved `TODO`/`TBD`/`???` markers, and no internal
contradictions were found in `plan.md`. The two frontend behavioral departures from the
static mock (the ANALYZING timer becoming request-driven; the sample flow routing through
the real `/analyze`) are explicitly flagged as intended adaptations rather than left
ambiguous. The Q1–Q4 Open Questions are genuinely open (not disguised ambiguity) and each
carries a concrete proposed resolution for the checkpoint.

**Q1 deferral assessed (reference-repo metrics).** Planning could not retrieve
`photography-editor-guide` and designed the four metrics from standard, named methods
(luma-weighted exposure/contrast/white-balance/sharpness with stated formulas — e.g.
`mean_luma`, `std(L)/255`, gray-world channel ratios, Laplacian variance) instead of
guessing at the original's exact constants. This is a safely specified deferral, not a
material ambiguity: every formula, threshold, and normalization is written down
concretely in the plan and testable independently of the reference repo (AC10's
discriminating unit tests — uniform-gray, sharp-vs-blurred edge, color-cast fixture — do
not depend on matching the reference's exact constants). The reconciliation step is
scoped as a bounded follow-up ("record any deviation in the code + PR"), not a blocking
unknown for implementation to guess through. No flag.

## Proof-claim verification

One instance of guarantee-shaped language: "Structured output **guarantees** the shape so
the letter/clipboard contract holds without post-hoc validation" (Backend § The Claude
call). Invariant: `RecipeResponse`'s shape (four vibe keys, each `intro` + 3 sections of
`{t}|{c}` segments) always holds for a successful Claude response. Enforcement point:
`client.messages.parse()` against the Pydantic `RecipeResponse` model — a real, named SDK
mechanism (Opus 4.8's `structured_outputs` capability), not hand-waved; a shape mismatch
raises rather than silently passing malformed data downstream. Adequately enforced — no
flag.

## Cross-feature data-flow trace

N/A — Feature 1 is the first feature; there is no prior feature's stored data to read.

## Dependency reality

| Package | Ecosystem | Exists? | Latest stable | Typosquat note |
|---|---|---|---|---|
| fastapi | PyPI | ✓ | 0.139.0 | none — expected package |
| uvicorn | PyPI | ✓ | 0.51.0 | none — expected package (`[standard]` extra is a valid extras group) |
| python-multipart | PyPI | ✓ | 0.0.32 | none — expected package |
| anthropic | PyPI | ✓ | 0.116.0 | none — official Anthropic SDK |
| rawpy | PyPI | ✓ | 0.27.0 | none — expected LibRaw binding |
| pillow | PyPI | ✓ | 12.3.0 | none — expected package |
| numpy | PyPI | ✓ | 2.5.1 | none — expected package |
| structlog | PyPI | ✓ | 26.1.0 | none — expected package |
| pydantic | PyPI | ✓ | 2.13.4 | none — expected package (also a FastAPI transitive; plan correctly notes "already via FastAPI") |

All nine resolve to the real, well-known package for the stated purpose. No
hallucinated/slopsquatted names. `claude-opus-4-8` (cited in Backend) is also verified
against the current Claude model catalogue — a real, Active model ID; no hallucination
risk there either.

## Version policy

Plan states intent ("pin exact versions in the lockfile") but commits to no concrete
version anywhere in `plan.md`/`tasks.md` — a determinism-policy gap at the plan stage
(advisory; implementation is the natural place to lock these, and nothing here indicates
the intent won't be followed). Recommended pins below satisfy the ≥14-day cooldown window
as of 2026-07-13 and are all within `n-1` of latest:

| Package | Planned version | Age (days) | License | Verdict | Recommended version |
|---|---|---|---|---|---|
| fastapi | unspecified | — | MIT-style (permissive) | ✗ unpinned | `0.138.1` (17d old) |
| uvicorn | unspecified | — | BSD-3 (permissive) | ✗ unpinned | `0.49.0` (39d old) |
| python-multipart | unspecified | — | Apache-2.0 (permissive) | ✗ unpinned | `0.0.32` (38d old) |
| anthropic | unspecified | — | MIT (permissive) | ✗ unpinned | `0.112.0` (18d old) |
| rawpy | unspecified | — | MIT (permissive) | ✗ unpinned | `0.27.0` (66d old) |
| pillow | unspecified | — | HPND/MIT-CMU (permissive) | ✗ unpinned | `12.2.0` (102d old) |
| numpy | unspecified | — | BSD-3 (permissive) | ✗ unpinned | `2.5.0` (21d old) |
| structlog | unspecified | — | MIT/Apache-2.0 dual (permissive) | ✗ unpinned | `26.1.0` (36d old) |
| pydantic | unspecified | — | MIT (permissive) | ✗ unpinned | `2.13.4` (67d old) |
| react / react-dom (vendored UMD) | unspecified | — | MIT (permissive) | ✗ unpinned | pick current stable ≥14d old; record the pinned version + a checksum note next to the vendored file |

All licenses are permissive (MIT/BSD/Apache/HPND) — no strong-copyleft or
missing-license concern for this personal-use, non-app-store build. No architectural-fit
concerns: each package is the standard, minimal choice for its named job (no redundant
overlap between them).

## Could not verify

None — all nine PyPI lookups and the model-catalogue check succeeded.
