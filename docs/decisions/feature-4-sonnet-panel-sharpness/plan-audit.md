---
audited_at: 2026-08-02T22:54:52Z
plan_sha256: 26199d0562fa3ddd0cf08f807e30b90e9e09cb64a3dae929597e1e86c3c60187
flags_total: 2
material_flags: 0
critical_flags: 0
revision_recommended: false
dependencies_checked: 0
dependencies_unverified: 0
---

# Plan audit — feature-4-sonnet-panel-sharpness

Audited `.pipeline/plan.md` (sha256 above) against `docs/feature-briefs/analyzing-status-panel.md`,
`.pipeline/acceptance.md` (31 criteria, AC31 delegated to security), `.pipeline/tasks.md` (10 tasks),
`PROJECT.md`, `CLAUDE.md`, and the working tree (`app/services/anthropic_client.py`,
`app/services/decode.py`, `app/services/metrics.py`, `requirements.txt`,
`.github/workflows/pipeline-ci.yml`, `pyproject.toml`, `docs/finding-ledger.md`).
`design_authoritative: false` and the absence of `.pipeline/requirements.md` are both operator
decisions disclosed in the plan's frontmatter and are not flagged. No
`.pipeline/repomix-pack.xml` exists this run, and the frontmatter's `repomix_pack_sha256: n/a`
matches that fact — no flag.

## Focus here first

- No blocking concerns — plan reads clean against the four audit dimensions; `revision_recommended: false`.
- [advisory] The self-reported malformed path in **Files affected** (plan.md:772,
  `teststs/property/…` → `tests/property/test_decode_properties.py`) is confirmed real but
  harmless: the corrected target is unambiguous and the file already exists at that path.
- [advisory] The self-reported missing `## Stack notes` heading is confirmed real; the substance
  (no new dependency, no stack-default change) is present under other headings (Infrastructure,
  Decision A, O3), so no downstream agent is left guessing — it's a naming/organization gap only.

## Independent verification of the two self-reported defects

1. **Malformed path (Files affected, plan.md:772).** Confirmed: the line reads
   `` `teststs/property/test_decode_properties.py` → `tests/property/test_decode_properties.py` `` —
   a typo with a stray arrow-correction left in, exactly as self-reported. Verified the corrected
   path is real (`tests/property/test_decode_properties.py` exists in the working tree today) and
   is the same file T4's task row and AC24 already reference correctly elsewhere in the plan. An
   implementer reading this line lands on the right file; nothing is ambiguous or missing, only
   untidy. **Verdict: advisory.**

2. **No `## Stack notes` heading.** Confirmed: `grep -n "^## "` over `plan.md` shows 17 top-level
   sections, none named "Stack notes". The planner's argument holds up under inspection:
   **Infrastructure** states explicitly "No new third-party dependency is introduced, so no
   dependency-audit pass is triggered" and confirms `numpy==2.5.0` is unchanged (verified against
   `requirements.txt:20`); **Decision A** carries the one real stack-relevant choice (Sonnet 5
   thinking posture) with full reasoning; **O3** carries the `effort` open question. Every fact
   CLAUDE.md's Stack section would expect a "plan.md Stack notes" pointer to resolve is present
   somewhere else in this plan with equal specificity. **Verdict: advisory** — a heading-naming
   gap, not a content gap; no downstream agent is blocked.

## Verdicts on the four named substantive risk areas

1. **DoS mitigation real, not merely asserted.** Verified `MAX_IMAGE_PIXELS = 100_000_000` in
   `app/services/decode.py:28` and the plan's tile/chunk scheme against it: `SHARPNESS_TILE_PX =
   512`, `SHARPNESS_TILE_GRID = 3` bounds sharpness sampling to ≤ 9 × 512² ≈ 2.36 M px regardless of
   source size; `CLIP_CHUNK_PIXELS = 1_000_000` bounds the clipping census to one row-band of luma
   alive at a time. Both bounds are **constants**, independent of the 100 M-px cap — peak
   *additional* allocation is stated at ≤ 100 MB against a ≥ 3 GB naive alternative. Backed by a
   concrete, named enforcement point (item 4 below), not just prose. **Verdict: real.**
2. **`sharpness_index` retirement covers every site, including privacy tests.** Decision B lists all
   five sites (ImageMetrics field, `_compute_sharpness`/computation, `recipe._build_user_prompt`
   line, and the four `tests/test_metrics.py` assertion sites) and assigns them to one atomic task,
   T5, explicitly justified as "all five sites in one commit or the suite is half-migrated." The
   prompt-side privacy tests move too: AC23/T5 add a **positive** assertion in
   `tests/test_recipe.py` that `sharpness_index` no longer appears in either prompt, and threat I2
   extends the existing three privacy tests (filename absent, no `ndarray`, no `array(`) with this
   same positive assertion — so the retirement is pinned rather than relying on silent absence.
   **Verdict: complete, all sites covered together.**
3. **Sonnet 5 thinking posture set explicitly.** Confirmed the plan does not leave `thinking` to the
   API default: Decision A adds a named module constant `THINKING_CONFIG = {"type": "disabled"}` in
   `app/services/anthropic_client.py`, passed explicitly on the one `messages.parse()` call (AC2),
   with a second test (AC2b) that introspects the **real, unmocked** installed SDK signature so a
   `MagicMock`-based assertion cannot pass vacuously against an SDK that would `TypeError` in
   production. Verified the current file's stale Opus-era docstring ("Thinking is intentionally
   omitted (Opus 4.8 runs without thinking when omitted…)" at `app/services/anthropic_client.py:49-51`)
   is real and unedited today, and the plan explicitly commits to replacing it (AC4, T1) with the
   actual Sonnet 5 behavior and rationale — not left in place. **Verdict: explicit, and the stale
   docstring is planned for replacement.**
4. **Non-perf CI-gated memory-bound test claim holds.** Confirmed CI runs
   `pytest --cov=app --cov-fail-under=80 -m "not perf"` at `.github/workflows/pipeline-ci.yml:110`,
   and `pyproject.toml:45` confirms the `perf` marker is "excluded from the CI merge gate." AC18's
   test (`test_full_res_pass_never_exceeds_the_bounded_buffer`) is explicitly **not** `perf`-marked
   and instruments `_compute_luma` to assert the largest observed buffer never exceeds
   `max(SHARPNESS_TILE_PX**2, CLIP_CHUNK_PIXELS)` and stays `< frame_pixels` — this genuinely runs
   in the merge gate and is a real, CI-gated enforcement point for the High-severity D1 threat,
   distinct from the `perf`-marked, CI-deselected RSS budget test (AC19). This also correctly
   answers finding-ledger row 19's queued efficacy question ("does any automated gate exercise
   perf-marked functional asserts?") — confirmed row 19 exists in `docs/finding-ledger.md` and
   matches the plan's description. **Verdict: claim holds.**

## Completeness

| Dimension | Status | Missing item | Blocks which agent | material/advisory |
|---|---|---|---|---|
| Layer sections present | ✓ | — Backend/Frontend/Data/Infrastructure/Auth/Logging all present; no migration needed and none claimed | — | — |
| Acceptance criteria traced | ✓ | `.pipeline/acceptance.md` exists (31 criteria, file/layer/verification per row); PROJECT.md/CLAUDE.md's "what done means" traced in plan.md's own tracing table (lines 867–880) | — | — |
| Task decomposition coverage (tasks.md present, 31 ACs ≥ 15 threshold) | ✓ | Union of `ACs advanced` T1–T10 = AC1–AC31 inclusive (verified by direct enumeration); every task traces to a real plan.md section (Decision A/B, Backend, Frontend §1–6, Data/metrics); `depends_on` references only existing task IDs (T2→T1, T4→T3, T5→T3,T4, T6→T3,T4,T5, T8→T7, T9→T8, T10→T1–T9) — no dangling references | — | — |
| STRIDE mechanisms named | ✓ | Every threat (D1–D3, T1–T3, I1–I3, R1, E1, S1) carries a concrete mechanism (named constant/function/file), not abstract advice; verified D1's mechanism against decode.py/metrics.py constants | — | — |
| Input-surface controls complete | ✓ | 7-row table; every source has a validation contract and a rate-limit-or-waiver; NO-PARAMS contracts present for both routes (row 4 explicit forbid, row 5 explicit pre-existing gap disclosed via ledger row 16, not silently reintroduced) | — | — |
| Data-protection complete | ✓ (n/a, correctly) | Feature stores no new user data (metrics never persisted, ledger row 24 verified); plan states "no `data_protection` criterion is required, and none is emitted" | — | — |
| Object-level authorization / auth boundary | ✓ (unchanged) | No new owner-scoped resource; existing owner checks on rerun (`get_photo_for_owner`, write-time re-verification) and existing auth guards on both routes are unchanged and retained (E1, S1) | — | — |
| Safe-error handling | ✓ | I1 covers the one new server-side risk this change could introduce (max_tokens truncation) — removed at source by disabling thinking, contained by the existing error-envelope facade | — | — |
| Security-property tests (T2-3…T2-6) | n/a | No token issuance/consumption change, no session-lifecycle change, no multi-write/ledger operation, no password flow — none of the triggers apply | — | — |
| App-store submission | n/a | Web app, no store target declared | — | — |
| DAST readiness | n/a (pre-existing) | No new HTTP endpoint; both routes existed before this feature and are unchanged in shape | — | — |
| ASVS Compliance scoped | ✓ | Block present: triggered chapters (V1–V5, V8, V12, V13, V15, V16) named, `n/a` chapters justified, one in-scope L3 item (5.2.6) with rationale, four L1/L2 waivers each with a reason | — | — |
| Test strategy declared | ✓ | `pyramid`, with a rationale tying it to where this feature's risk actually concentrates (arithmetic/memory correctness, cheapest tested at unit level) | — | — |
| Files affected concrete | gap (self-corrected) | See "Malformed path" verdict above | none — corrected inline | advisory |

## Ambiguities

None found. No vague directives, undefined referents, unspecified concrete choices, internal
contradictions, or unresolved `TODO`/`TBD`/`???` markers were located in `plan.md`. Two AC numbers
cited beyond this feature's own AC1–AC31 range (`AC35` at plan.md:697, `AC37` at plan.md:157) were
checked against the working tree and confirmed to be legitimate, pre-existing citations to a prior
feature's own acceptance-criteria numbering, used identically in the actual source comments they
describe (`app/services/anthropic_client.py:10`, `app/services/budget.py:92`,
`app/auth/firebase.py:68/84`, `tests/test_budget.py`, `tests/test_logging_redaction.py`, and
others) — not a defect in this plan, so not flagged.

## Proof-claim verification (U-03)

The plan's central claim — "peak memory is bounded by a constant independent of source image
size" / D1's mitigation "the full-res pass never materializes a full-frame buffer" — was checked
for a real enforcement point, not just an assertion:

- **Invariant:** no pixel buffer the full-resolution pass allocates ever exceeds
  `max(SHARPNESS_TILE_PX**2, CLIP_CHUNK_PIXELS)` = 1,000,000 px, regardless of source image size.
- **Enforcement point:** `tests/test_metrics.py::test_full_res_pass_never_exceeds_the_bounded_buffer`
  (AC18), explicitly **not** `perf`-marked so it runs inside the CI merge gate
  (`pytest -m "not perf"`, confirmed at `.github/workflows/pipeline-ci.yml:110`). The test
  instruments `_compute_luma` and asserts the largest observed buffer stays under the bound — a
  real, CI-gated enforcement point, not merely an asserted claim. The `perf`-marked RSS test
  (AC19, 256 MB budget) is the empirical complement, correctly disclosed as CI-deselected in the
  PR description per AC19's own text.
- **Verdict:** enforced, not merely asserted. No flag.

No cross-feature data-flow trace applies (U-03 3c) — this feature does not read data written by
another feature's principal-scoped tables; Part 3 reads only the caller's own already-decoded
pixel array, and no new consumer of prior-feature storage is introduced.

## Dependency reality

No new dependencies. Infrastructure section states explicitly that `numpy==2.5.0` (already
exact-pinned) covers everything Part 3 needs, and no scipy/cv2/other package is introduced.
Verified against `requirements.txt:20` (`numpy==2.5.0`) — matches exactly. The
`dependency-audit-policy` skill was not invoked (correctly — no new dependency to check).

| Package | Ecosystem | Exists? | Latest stable | Typosquat note |
|---|---|---|---|---|
| — | — | no new dependencies | — | — |

## Version policy

| Package | Planned version | Age (days) | Verdict | Recommended version |
|---|---|---|---|---|
| — | — | — | no new dependencies | — |

## Could not verify

Nothing — no network-dependent registry lookups were required this run (no new dependency).
