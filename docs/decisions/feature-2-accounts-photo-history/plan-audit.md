---
audited_at: 2026-07-16T18:04:12Z
plan_sha256: 63158dec5ed55badab4df2b74027d1faed1be09ed1fe0bbf9a36d2175b83a4ff
flags_total: 3
material_flags: 0
critical_flags: 0
revision_recommended: false
dependencies_checked: 1
dependencies_unverified: 0
---

# Plan audit — Feature 2: user accounts + private photo history (LightNotes)

This run independently re-verifies `.pipeline/plan.md` (`plan_sha256` above — **unchanged since the
prior audit run**, which recorded the same hash and `revision_recommended: false`). Rather than
trusting that prior report, I re-derived every finding from the live repo, the plan/acceptance/tasks
artifacts, and a live PyPI registry lookup. `.pipeline/repomix-pack.xml` does not exist, so the
receipt check (F-M4-6) does not apply.

## Focus here first

- **[advisory]** AC37's residual is honestly scoped but worth a checkpoint nod: the AST tree-scan
  stops "a future module imports `anthropic`" but cannot stop `pip install openai` (or any other LLM
  SDK) or a raw `httpx` POST to `api.anthropic.com`. Plan.md states this outright (accepted-risk item
  10) rather than implying full coverage — no action needed, noted only so AC37 isn't read as a
  universal spend guarantee.
- **[advisory]** O3 (reversing the pre-reset 50MB→10MB cap decision, D5) and O6 (reinterpreting the
  re-run p95 budget to app-owned work only, dropping the end-to-end reading) are both live, correctly
  flagged `⚠️ OPEN — OPERATOR CALL` items. Both are soundly reasoned, and plan.md/acceptance.md are
  already built as if approved — Brett should give each an explicit nod or veto at the checkpoint;
  either veto is cheap (cost stated inline in `## Open questions`).
- **[advisory]** `firebase-tools`'s pin is a mechanism + selection rule (resolved to a literal at T3
  build time via `npm view`), not a literal in the plan itself — because no verified registry snapshot
  for `firebase-tools` was available to this audit (only `firebase-admin` was checked). This is the
  honest choice (inventing a literal would repeat the mistake `firebase-admin`'s pin process exists to
  avoid), and AC33 enforces the pin's *shape* (exact `@X.Y.Z`, no floating invocation) regardless of
  which literal `npm view` resolves. Noted for the human as an open detail, not a gap.

No blocking concerns beyond the three advisory notes above — the plan reads clean against all four
audit dimensions plus the proof-claim and cross-feature checks. `revision_recommended: false`.

## Independent verification performed

- **Plan hash.** `sha256sum .pipeline/plan.md` = `63158dec5ed…` — matches the plan-audit-consumed
  hash on both this run and the prior run; the plan has not drifted since the last audit.
- **AC37's chokepoint claim, checked against the live file, not taken on faith.**
  `grep -rn "import anthropic" app/` returns exactly one hit: `app/services/anthropic_client.py:7`.
  `app/services/recipe.py` imports the facade module (`from app.services import anthropic_client`),
  confirming the plan's stated reason for matching on import *root module* rather than a substring
  (a naive grep would false-positive on that legitimate facade import). Reading
  `anthropic_client.py` directly: the sole `anthropic.Anthropic(...)` construction and the sole
  `client.messages.parse` call are both lexically inside `generate_recipe()`, the only function in
  the file. AC37's "day-one green" claim holds exactly as written against the real tree.
  Note for implementation (not a plan flag): `generate_recipe()`'s current signature has no `timeout`
  parameter — it uses a fixed `REQUEST_TIMEOUT_SECONDS = 60.0` module constant. T2 (adds the `timeout`
  param) and T6 (re-run passes `timeout=30`) both plan this change explicitly, so this is expected
  pre-implementation state, not a plan/repo contradiction.
- **Dependency reality-check (live PyPI lookup, not reused from the prior audit).**
  `firebase-admin` releases confirmed directly from `https://pypi.org/pypi/firebase-admin/json`:
  `7.4.0` uploaded `2026-04-09T20:53:06Z` (~98 days before today, 2026-07-16 — past the 30-day
  cooldown); `7.5.0` uploaded `2026-07-02T15:06:28Z` (14 days old — inside the cooldown, correctly not
  pinned); PyPI's `info.version` (latest) is `7.5.0`, confirming no newer release exists that would
  change the "7.4.0 is current-major" reasoning. The plan's pin (`firebase-admin==7.4.0`, exact, no
  range) in *Stack notes*, *Files affected*, and `tasks.md` T3 all agree with each other and with these
  independently-verified facts. `pyproject.toml` does not yet list `firebase-admin` (expected — the
  dependency is planned, not yet implemented).
- **CLAUDE.md diff sanity.** The current `CLAUDE.md` (`Data stores: none`, `Auth provider: none`)
  matches the plan's stated *before* state, and the proposed *after* state (SQLite / Firebase emulator)
  is the correct diff — no stale premise.
- **`.gitignore` sanity.** `var/`, `.env`, `*.db`, `*.sqlite*` are already present (matches the plan's
  claim in *Files affected* that only `var/` needs adding, and it already is).
- **`.pipeline/repomix-pack.xml`** confirmed absent — F-M4-6 receipt check does not apply.

## Completeness

Complete — all applicable dimensions present, matching an independent read of `plan.md` §§ Stack
notes/Auth/Data/Backend/Frontend/Files affected/Test strategy/Threat Model/ASVS Compliance, plus
`acceptance.md` and `tasks.md`.

| Dimension | Status | Note | material/advisory |
|---|---|---|---|
| Layer sections present | ✓ | Auth, Data/migrations, Backend, Logging, Frontend, Files affected all present and feature-appropriate; Infrastructure explicitly "none" with reasoning, not an omission | — |
| Acceptance criteria traced (both directions) | ✓ | `acceptance.md` frontmatter: `criteria_total: 38`, `delegated_criteria: []`; plan.md's trace table maps every CLAUDE.md "what done means" line + every reset-driven requirement to a section and AC; every AC1–AC38 traces back to a plan section | — |
| Task decomposition coverage (tasks.md, triggered at ~30 files) | ✓ | Coverage-check table's union = AC1–AC38 exactly, no criterion unbuilt; every task traces to a real plan section; every `depends_on` resolves to a real task id (T1…T12); dependency ordering is acyclic and coherent | — |
| STRIDE mechanisms named | ✓ | Every row in the 19-row STRIDE table names a concrete file/function/mechanism (e.g. `blob_path()`, the atomic `INSERT…ON CONFLICT…RETURNING`, the AST tree-scans) — none is abstract advice | — |
| Input-surface controls (validation + rate-limit-or-waiver, incl. param-less endpoints) | ✓ | *Validation contracts* table covers every boundary input; `acceptance.md`'s *Input-surface controls* table covers every route with either a named rate-limit tier or a reasoned waiver; destructive writes correctly excluded from read-only waivers; every param-less GET/DELETE has an explicit NO-PARAMS row (AC28) | — |
| Data-protection classification + mechanism-or-waiver | ✓ | Every stored field classified in the *Per-field data classification* table; every sensitive/personal field carries a reasoned `data_protection_waiver` (no field left unclassified); AC30 structurally asserts no credential/PII column exists | — |
| Object-level authorization tested | ✓ | AC14 (behavioral 404 cross-owner, all four owner-scoped routes) + AC15 (structural: mandatory `owner_uid`, no unscoped accessor) | — |
| Authentication boundary tested | ✓ | AC12 covers missing/garbage/expired/wrong-`aud`/wrong-`iss` **plus** a correctly-scoped positive control (verified present in the current `acceptance.md`) | — |
| Security-property tests (T2-3 token validation) | ✓ | AC12's wrong-`aud`/wrong-`iss` cases are exactly the T2-3 shape for a self-contained-token feature; T2-4/T2-5/T2-6 don't trigger (no app-issued session, no multi-write ledger op, no password path) | — |
| App-store submission criteria | n/a | No store target declared in `PROJECT.md`/CLAUDE.md Stack notes | — |
| DAST readiness | ✓ | AC31 (served OpenAPI, matches implemented routes), AC32 (seeded emulator-only test user + auth context) | — |
| ASVS Compliance block | ✓ | Present, scopes triggered chapters, states "L3: none in scope" with reasoning, and records waivers (9.2.1, V6 password items, V12 TLS, V14 at-rest, V11 crypto, V7 session rotation) each with a stated reason | — |
| Proof-claim enforcement (U-03) | ✓ | Both prose "by construction" claims in this plan (SDK sole-caller; every listing SELECT bounded) now carry a named enforcement point — AC37 and AC38 tree-scans — verified against the live repo above, not merely asserted | — |
| Cross-feature data-flow trace (U-03) | n/a | Feature 2 does not read data written by a prior feature under a different principal key; it is the first feature to write persistent per-user data, so there is no existing writer/reader scope mismatch to trace | — |
| Test strategy declared | ✓ | `integration-heavy`, with a rationale specific to this feature (owner isolation only real at the route+query boundary with no RLS to lean on; FK-cascade enabling condition a mock would never exercise) | — |
| Files affected concrete | ✓ | Every new/modified file carries a one-line reason, matching the per-layer sections and the task table | — |

## Ambiguities

None found. No `TODO`/`TBD`/`???`/placeholder markers anywhere in the plan body. No vague directives
("handle appropriately", "as needed") — every mechanism names a concrete file/function/regex/SQL
statement. No undefined referents. No internal contradictions found between plan.md, acceptance.md,
and tasks.md (cross-checked AC counts, task coverage, dependency pin, and STRIDE row content). Test
strategy is declared and justified.

## Dependency reality

| Package | Ecosystem | Exists? | Latest stable | Typosquat note |
|---|---|---|---|---|
| `firebase-admin` | PyPI | Yes — official Google/Firebase Admin Python SDK (verified live at pypi.org) | 7.5.0 (released 2026-07-02) | None — real, official, high-download package; no lookalike name risk |

`firebase-tools` is a dev-only tool (npm, invoked via `npx`, never added to a project manifest) and is
explicitly outside the dependency-audit surface per the plan's own reasoning — pinned by mechanism +
selection rule rather than a literal, with AC33 enforcing the pin's shape. No other new dependency
(Python or JS-manifest) is introduced; the vendored `firebase-*-compat.js` files follow the existing
vendored-UMD + `.sha256` pattern already used for React, not a package-manager dependency.

## Version policy

| Package | Planned version | Age (days, as of 2026-07-16) | Verdict | Recommended version |
|---|---|---|---|---|
| `firebase-admin` | `7.4.0` (exact pin) | ~98 (released 2026-04-09) | **Correct** — past the 30-day cooldown, current 7.x major line (7.5.0 is the only newer release and is itself only 14 days old, inside cooldown), Python ≥3.9 requirement compatible with this project's 3.12 | `7.4.0` (unchanged) |

## Could not verify

None. `firebase-admin`'s release dates were independently re-fetched from the live PyPI JSON API in
this run (not reused from the prior audit) and match the plan's stated facts exactly. `firebase-tools`'s
literal is deliberately left unresolved until T3's build-time `npm view` lookup — a stated, reasoned
deferral (AC33 enforces the pin's shape, not a specific value), not an unverifiable claim this audit
failed to check.
