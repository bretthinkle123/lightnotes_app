---
status: clean
ran_at: 2026-07-23T21:43:10Z
scope: diff
since_commit: 11d43ef4c05faa3221ca3da9d25eb96df9c1cf39
scanned_change_hash: 2e88ec7cebc0aee8f7cd1c6edeaa0c9d9b0541e1ff8107b7113ab51185c084e5
critical_count: 0
warning_count: 0
fixed_count: 1
total_findings: 1
semgrep_findings: 1
osv_findings: 0
checkov_findings: null
trivy_findings: 0
stride_mechanisms_verified: 8
stride_mechanisms_missing: 0
stride_new_threats: 0
---

# Security report — feature-3-analysis-flow

Diff-scoped scan of the working tree vs `HEAD` (`11d43ef`, which is also `main`'s
tip). Change set: backend `photo_type` enum on `POST /analyze`
(`app/schemas.py`, `app/routes/analyze.py`, `app/services/recipe.py`), frontend
`[Type ▾]` pill + full removal of the "Try a sample photo" capability
(`app/static/app.js` + three deleted sample JPEGs), a dev-only Playwright lane
(`package.json`/`package-lock.json`, `e2e/`, `playwright.config.js`, `Makefile`),
and doc updates. No `infra/`, no Dockerfile, no migrations, no new persisted field.

**Outcome: clean.** Zero critical findings. One Semgrep warning (a ReDoS
false-positive in a dev-only Playwright test helper) was triaged and suppressed
via a committed inline `nosemgrep` — the designed waiver channel so CI's full-tree
re-scan stays green.

## Tools run this pass

| Tool | Scope | Result | Artifact |
|---|---|---|---|
| Semgrep (`auto`, `p/secrets`, `p/owasp-top-ten`, `p/python`, `p/javascript`) | 14 changed code files | 1 warning (suppressed) | `.pipeline/semgrep.json` |
| OSV Scanner | project manifests | 0 | `.pipeline/osv.json` |
| Gitleaks (`dir`, whole tree) | secrets | 0 | `.pipeline/gitleaks.json` |
| Trivy `fs` (vuln,secret,misconfig; CRIT/HIGH) | whole tree | 0 | `.pipeline/trivy-fs.json` |
| lockfile-check (supply-chain integrity) | change set | clean (exit 0) | — |
| ASVS Tier-1 SAST (`asvs-sast.sh`) | change set | 0 critical | `.pipeline/asvs-sast.json` |
| ast-grep (async-runtime KDF rule, advisory) | backend `.py` | clean (no hits) | stamped only |
| SBOM (CycloneDX) | project | 70 components | `.pipeline/sbom.cdx.json` |

Checkov not run — no `infra/` in the change set (n/a). Trivy `config` not run —
no Dockerfile/image (n/a); the broad `fs` SCA covered the dependency surface
instead. `scan_reconciled: true` (reconcile-scans re-hashed and re-counted the
claimed semgrep/osv artifacts; no mismatch, no scope gap — all 14 changed code
files appear in Semgrep's `paths.scanned`).

## Complete findings inventory

| # | source | id | severity | exploitable | location | disposition |
|---|---|---|---|---|---|---|
| 1 | semgrep | javascript...detect-non-literal-regexp | WARNING | no | e2e/helpers.js:129 | fixed (triaged FP, suppressed via committed nosemgrep) |

That is the complete list — every scanner (Semgrep/OSV/Gitleaks/Trivy/lockfile/
ASVS-SAST) and every manual check (6a–6g) below produced no additional finding.

## Fixes applied

- **e2e/helpers.js:128–132** — Semgrep `detect-non-literal-regexp` (ReDoS)
  warning on `new RegExp('name="' + fieldName + '"...')` inside
  `extractMultipartFieldValue`. Triaged as a false positive: `fieldName` is a
  dev-supplied test literal (e.g. `'photo_type'`), never attacker input, and the
  helper runs only in the Playwright dev lane, never in the served app. Added a
  triage comment plus an inline `// nosemgrep:
  javascript.lang.security.audit.detect-non-literal-regexp.detect-non-literal-regexp`
  on the line immediately preceding the match (Semgrep only honors the marker on
  the same/preceding line — an earlier placement above intervening comments did
  not suppress). Consolidated re-scan of the file confirms 0 results. This is the
  committed ignore-entry channel (M4P-12/13) so CI's full-tree re-scan agrees.

## Could not remediate

None.

## Action required (OSV / dependency CVEs)

None. OSV, Trivy `fs`, and lockfile-check all clean. The one new dependency,
`@playwright/test@1.61.1`, is exact-pinned, `devDependencies`-only, never bundled
into the served app, and carries no advisory. `osv_max_cvss: 0`.

## Manual checks (steps 6a–6g)

**6a Secrets** — No hardcoded secret in the change set. `grep` surfaced
`apiKey: 'demo-api-key'` at `app/static/app.js:549`, but that is (1) a public
Firebase client-config identifier (not a secret — the file itself documents
"Frontend Firebase config is not a secret"), (2) the literal emulator placeholder
value `demo-api-key`, and (3) **pre-existing** (feature-2 code, not in this diff).
Non-finding. `.env` is gitignored and not tracked.

**6b Row-level security** — No new query. `photo_type` is request-scoped and never
persisted; the persistence path (`_persist_or_rollback`) is unchanged and still
scopes every row by `claims.uid`, writing only `focal`/`light` (not `photo_type`).
No IDOR surface added.

**6c Input/output sanitization** — `photo_type` passes through the Pydantic
`AnalyzeForm` (`Literal["auto","portrait","scenic","landscape"]`, `extra="forbid"`)
in `_validate_shot_context` **before** any decode or Claude call; an out-of-enum
value raises a 422. No f-string/`%` SQL anywhere in the change set. Frontend: the
`[Type ▾]` pill renders labels from the app-controlled `PHOTO_TYPES` bank (not user
text) and only sets `state.photoType`; no new HTML/JS/URL sink.

**6d STRIDE mechanism verification (presence + efficacy)** — 8/8 named mechanisms
present and effective, 0 missing:
- Tampering (`photo_type` → prompt): `PhotoTypeHint` Literal in `app/schemas.py`
  ✓; `_validate_shot_context(focal, light, photo_type)` in `app/routes/analyze.py`
  ✓. Efficacy: the validate call precedes `read_upload`/`decode_image`/
  `generate_analysis` in the handler body (verified line order) — a rejected value
  costs no decode/paid work, and only allowlist members reach
  `recipe._describe_shot_context`.
- Tampering (`focal`/`light` regression): unchanged Literals ✓.
- Spoofing (`/analyze`): `Depends(require_auth)` still on the route ✓.
- DoS/cost: `Depends(require_user_quota)` (Tier-2 per-uid, post-auth) still on the
  route ✓; edge throttle + daily cap unchanged in the codebase.
- DoS (frontend handoff): macrotask + `ReactDOM.flushSync` finalize + bounded
  ticker self-heal backstop present in `app/static/app.js` ✓; `_finalizeCommitTimer`
  cleared on unmount ✓.
- Info disclosure: `EDITING_STYLE_CONTEXT` is fixed app text folded into the SYSTEM
  turn; `_build_user_prompt` places only derived numbers + allowlisted enums —
  filename/bytes/key never enter the prompt ✓.
- Repudiation: request/completion logging unchanged; `photo_type` (safe enum) is
  the only value optionally added to context — no PII/secret logged ✓.
- Supply chain: `@playwright/test` exact-pinned `1.61.1` in `package.json`,
  dev-only ✓.

**6e Log-sink safety** — No new logging call emits raw user input. `photo_type` is
a 4-value enum with no newline/PII risk. No secret/PII in logs.

**6f STRIDE delta / attack-surface reconciliation** — Reconciled the diff against
`surface-delta.md` and the plan's threat model. New/changed surface: one new
validated input field (`photo_type` on the existing `POST /analyze`) — covered by
the Tampering row. Net surface **reduction**: the client-side `fetch('/static/
samples/*.jpg')` → re-post flow and its three assets are removed (`/static/samples/*`
now 404s). The new dev dependency is covered by the supply-chain row. Nothing new
persisted, no new entry point, trust boundary, or authz surface. **`stride_new_threats: 0`**
— no uncovered surface. STRIDE delta addendum is empty.

**6g ASVS 5.0.0 verification** — Triggered chapters (from the plan's `## ASVS
Compliance` block, cross-checked against the diff): **V2** Validation (the
`photo_type` allowlist — the feature's primary control, 2.2.1 positive validation
met in `app/schemas.py`), **V6** Authentication (unauth `/analyze` denial via
`require_auth`, unchanged/met), **V4/V2.4** API anti-automation (throttles,
unchanged/met), **V16** Logging & error handling (safe error envelope + no-secret
logging, met), **V14/V13** Data protection & config (API key backend-only, never in
browser/logs, met). L1+L2 verified on each; in-scope L3: none (localhost
portfolio app, no regulated data). No unmet code/config item →
`l1_l2_missing: []`, `l3_in_scope_missing: []`, `reconciled: true`. Honored waiver
`9.2.1` (unsigned emulator tokens — human-recorded in `.pipeline/waivers.json` by
Brett). `n/a` chapters (V5/V7/V8/V9/V10/V11/V12/V17) have no matching surface in
the diff.

## STRIDE delta addendum

Empty — the diff introduces no new attack surface uncovered by the plan's threat
model (the one new input, `photo_type`, is covered by the Tampering row; the sample
path removal reduces surface).

## Prompt-injection focus (task callout)

The new prompt-bound field `photo_type` is anchored to a 4-value `Literal` allowlist
at the `AnalyzeForm` boundary with `extra="forbid"`, validated pre-decode/pre-Claude;
an out-of-enum or injection-shaped string raises a 422 before it can reach the model.
The enriched `EDITING_STYLE_CONTEXT` is fixed, non-user-controlled app text placed in
the system turn. The privacy invariant (only derived numbers + allowlisted enums in
the prompt; no filename/bytes/key) is preserved. The prompt-injection consideration
is designed out at the input boundary, exactly as the plan's Tampering row specifies.
