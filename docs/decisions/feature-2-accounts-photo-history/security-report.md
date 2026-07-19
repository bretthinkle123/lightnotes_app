---
status: clean
ran_at: 2026-07-19T04:48:52Z
scope: diff
since_commit: b10d31cb836492138ca28fb814b9832ab00a3431
scanned_change_hash: c9dfbe6a0f044f22b279ef41eda487c5e6db62eb56ee405f91372f59421e6270
critical_count: 0
warning_count: 2
fixed_count: 0
total_findings: 9
semgrep_findings: 1
osv_findings: 0
checkov_findings: n/a (no infra/ in change set)
trivy_findings: 0
---

# Security report — Feature 2 (accounts + private photo history)

**One line:** Semgrep + OSV + Gitleaks + Trivy-fs + ASVS-SAST + lockfile + ast-grep over the
diff-scoped working tree (68 files); code quality is exceptionally high and every planned STRIDE
mechanism verifies present and effective. The single ASVS finding (9.2.1, token signature not
verified in emulator mode) was **human-waived by Brett** (`.pipeline/waivers.json`,
2026-07-19T04:06:14Z), so **`critical_count: 0`, `asvs.reconciled: true`, status `clean`.** The two
standing warnings are advisory false positives and do not block.

## Delta re-scan note (2026-07-19T04:48:52Z)

This report was refreshed after the **testing stage** modified four files post-scan; the
`scanned_change_hash` is now current (`c9dfbe6…`, matching testing's `tested_change_hash`). The delta
is **test/CI configuration only — no runtime app code and no dependency change**:
`pyproject.toml` (registers the `perf` pytest marker; expands the mutmut advisory scope to
`app/services/budget.py`), `.github/workflows/pipeline-ci.yml` (adds `-m "not perf"` to the CI test
command), `tests/integration/test_rerun.py` (applies the `perf` marker), and
`tests/test_logging_redaction.py` (a new budget-events redaction test). Semgrep was re-run over the
full current code-shaped change set (51 files — the newly in-scope `.github/workflows/pipeline-ci.yml`
included in `paths.scanned`); Gitleaks was re-run whole-tree (new test file). **The delta introduced
zero new findings.** OSV and Trivy-fs are **carried forward** from the prior full scan (the dependency
manifest's dependency set is unchanged — `firebase-admin==7.4.0` was already present and scanned; only
`[tool.pytest]`/`[tool.mutmut]` sections changed). The human **ASVS 9.2.1 waiver** remains honored.
Everything else below is unchanged from the prior full scan of the rest of the tree.

## Scope & tooling

- **Change set:** uncommitted working tree vs `HEAD b10d31c` — 27 tracked + 41 untracked files
  (Firebase auth facade + guards, SQLite persistence, new `/api/photos*` + `/api/account` routes,
  Tier-1/Tier-2 throttling + CSP, structured logging w/ redaction, vendored Firebase compat JS,
  frontend auth/history screens).
- **Scanners run this pass** (all native — Docker was down at scan start, native binaries present;
  stamped in `.pipeline/scan-log.jsonl`): Semgrep 1.x (`auto` + `p/secrets` + `p/owasp-top-ten` +
  `p/python`, 50 code files), OSV-Scanner 2.4.0, Gitleaks (dir), Trivy 0.71.2 fs
  (vuln+secret+misconfig), ASVS Tier-1 SAST, lockfile-check, SBOM (CycloneDX, 70 components),
  ast-grep (advisory).
- **Not run — disclosed:** Checkov (no `infra/`), Trivy config/image (no Dockerfile). Neither is a
  required scanner for this change set.

## Result summary

| Source | Findings (pre-fix) | Critical remaining | Notes |
|---|---|---|---|
| Semgrep | 6 | 0 | 5 SQL/urllib false positives waived via committed `# nosemgrep`; 1 WARNING FP on vendored 3rd-party JS |
| OSV | 0 | 0 | 1 dev-only pytest CVE (6.8) filtered by committed `osv-scanner.toml`, below the 7.0 floor |
| Gitleaks | 0 | 0 | clean |
| Trivy fs (SCA) | 0 | 0 | 0 crit/high vulns, 0 secrets, 0 misconfig |
| ASVS Tier-1 SAST | 0 | 0 | no JWT-none / fast-hash / non-CSPRNG / weak-cipher |
| lockfile-check | 1 (warn) | 0 | FP — hook doesn't recognize `uv.lock`, which IS updated with the exact pin |
| Manual 6a–6g | 1 | 0 | ASVS 9.2.1 — human-waived by Brett (`.pipeline/waivers.json`) |

## The one ASVS finding — now human-waived (no longer blocking)

### ASVS 9.2.1 — token signature not verified (emulator mode) — WAIVED

- **Location:** `app/auth/firebase.py:180` (`firebase_auth.verify_id_token(..., check_revoked=False)`
  runs in emulator mode via `FIREBASE_AUTH_EMULATOR_HOST`).
- **What:** In emulator mode `firebase-admin` skips ID-token **signature** verification by design.
  As the app is actually deployed (localhost + emulator is its only supported runtime, per CLAUDE.md
  and plan.md), tokens are accepted without signature validation. The audience/issuer checks
  (**9.2.3**, `aud=demo-lightnotes` / `iss=securetoken.google.com/demo-lightnotes`) ARE implemented
  and tested (AC12) and reject *foreign* tokens; they do not substitute for signature validation
  against a *locally minted* token. The plan documents this extensively and calls it "an immediate
  account-takeover hole" if hosted, mitigated locally by loopback binding.
- **Why it was surfaced:** ASVS 9.2.1 is a V9 L1 item; L1/L2 are mandatory, and plan-declared ASVS
  waivers are not honored by the security gate — only ids recorded by a human in
  `.pipeline/waivers.json` (via `record-waiver.sh`) are. At scan time no such record existed, so this
  correctly surfaced as a blocking unmet-and-unwaived item (an AI-authored plan cannot self-waive the
  acceptance of unsigned auth tokens; that acceptance must be a recorded human decision).
- **Resolution — human waiver recorded:** Brett recorded the waiver in `.pipeline/waivers.json`
  (`asvs[].id = "9.2.1"`, `approved_by: Brett`, `recorded_at: 2026-07-19T04:06:14Z`, reason: emulator
  tokens unsigned by design, auth emulator loopback-bound, personal-use localhost app, no real
  Firebase project exists). The security gate honors this human record: it is reflected into
  `asvs.waivers = ["9.2.1"]`, removed from `asvs.l1_l2_missing`, so `asvs.reconciled = true` and
  `critical_count = 0`.
- **Disposition:** waived (human-recorded). Loopback binding already makes this non-exploitable on
  localhost; the waiver formalizes the risk acceptance. Void the instant the app is hosted — pointing
  the same (unchanged) `verify_id_token` code at a real Firebase project verifies RS256 signatures and
  9.2.1 is met rather than waived.

## STRIDE mechanism verification (6d) — all present AND effective

Every non-accepted-risk STRIDE threat in `plan.md`'s threat model was verified present in the diff,
with the U-02 efficacy question answered (not just presence):

| # | Threat | Mechanism | Evidence | Efficacy |
|---|---|---|---|---|
| 1 | InfoDisc: key→repo | secrets facade sole reader; `.env` gitignored; `.env.example` placeholders; gitleaks; demo Firebase config | `secrets.py`, `.gitignore:151`, `.env.example`, `app.js:530` | ✓ no real key in tree (gitleaks clean) |
| 2 | InfoDisc: key→logs | two-layer `_redact` (field-name + `sk-ant-` value-shape) | `app/logging/__init__.py:40,57` | ✓ value-shape pass catches interpolated key; structlog JSON escapes newlines |
| 3 | InfoDisc: key→browser | backend-only SDK; no key field in schemas; frontend never references it | `anthropic_client.py`, grep clean | ✓ |
| 4 | DoS (cost) | Tier-1 IP throttle (+rerun regex) + Tier-2 uid dep + durable daily cap | `middleware.py:184,327`, `budget.py:85` | ✓ cap atomic, fail-closed, counts attempts, durable in SQLite |
| 5 | EoP: future paid path | reservation at sole SDK chokepoint, AC37 AST tree-scan | `anthropic_client.py:70`, `tests/test_budget.py:150` | ✓ `anthropic` imported only in the facade (verified) |
| 6 | Spoofing: token | `verify_id_token` exp/aud/iss (+ own exp recheck for emulator gap) | `firebase.py:141` | ⚠ aud/iss effective vs foreign tokens; signature NOT verified in emulator mode → ASVS 9.2.1, human-waived (see ASVS finding) |
| 7 | Spoofing: fail-open | no bypass mode; emulator down → 401 | `guards.py`, tree-scan test | ✓ fails closed |
| 8 | EoP: IDOR | mandatory `owner_uid` scope on every photos/results query; 404 not 403; no unscoped accessor | `photos.py` (all fns) | ✓ app-enforced (no RLS in SQLite — honestly documented, single-user localhost) |
| 9 | Tampering: SQLi | parameterized `?` exclusively | `photos.py`, `budget.py` | ✓ no f-string/%/+ SQL (only PRAGMA constants — waived FPs) |
| 10 | Tampering: path traversal | server-built blob path; filename never a path component; owner_uid charset guard | `blobs.py:72,90` | ✓ belt-and-suspenders vs locally-forged uid |
| 11 | Tampering: decompression bomb | existing byte/pixel caps before native decode | `decode.py` (unchanged) | ✓ |
| 12 | Tampering: prompt injection | `focal`/`light` Literal enums; filename never in prompt | `schemas.py`, `recipe.py` | ✓ |
| 13 | InfoDisc: error leak | single envelope facade; catch-all 500 stamps headers; no internals echoed | `errors.py` | ✓ |
| 14 | DoS: disk | per-user photo cap → 409 hard refusal | `photos.py:103`, `errors.py:189` | ✓ fail-closed default |
| 15 | DoS: response size | bounded reads — every multi-row SELECT has LIMIT; mandatory `limit` param; AC38 tree-scan | `photos.py:253–431` | ✓ |
| 16 | DoS: request thread | 30s re-run timeout below SDK 60s default | `anthropic_client.py:28`, `rerun.py` | ✓ |
| 17 | Repudiation | structlog single facade w/ user_id/operation/outcome/request_id/trace_id | `middleware.py`, `photos.py` | ✓ (append-only sink is an accepted gap — no regulated records) |
| 18 | Tampering: repo clone | gitignore, placeholder `.env.example`, gitleaks, demo Firebase config | `.gitignore`, `.env.example` | ✓ |

**Efficacy notes (U-02 classes):** *Topology* — no proxy/LB (direct uvicorn on loopback), so
`request.client.host` is trustworthy and `/health` is throttle-exempt: correct. *DB privilege* —
SQLite has no RLS; isolation is application-enforced and honestly flagged as not surviving an app
bug (acceptable for single-user localhost). *Async runtime* — route handlers are `async def` and
call synchronous sqlite3 / file I/O / the Claude SDK on the event loop; for a single-user localhost
app with no request concurrency this is an accepted, documented design (advisory, not a defect).
*Contract drift* — `get_secret` is re-resolved per `generate_recipe` call (no stale-credential
caching); the redaction scrubber covers the rendered `event` message (the interpolation case).

## STRIDE delta / attack-surface reconciliation (6f)

`surface-delta.md` (T12) correctly reports no new product surface in the final task. Across the whole
Feature 2 diff, every new entry point (`/api/photos*`, `/api/account`, authenticated `/analyze`),
new trust boundary (Firebase emulator, `firebase-admin`), new data sink (SQLite tables, blob dir),
and new authz surface (owner isolation) is **already covered** by the plan's threat model — the plan
was authored for exactly this feature. **`stride_new_threats: 0`; no addendum entries.**

## ASVS 5.0.0 verification (6g)

Triggered chapters V1–V10, V13–V16 verified at L1+L2 (V11 n/a — no crypto op; V12 n/a — loopback,
no transit; V17 n/a). Load-bearing items confirmed met: 1.2.4 (parameterized SQL), 2.x (boundary
validation), CSP/headers (V3), typed schemas + envelope + rate limits + bounded reads (V4),
byte/pixel caps + extension allowlist + server-built paths (V5), 8.2.2 (object-level authz),
**9.2.3** (aud/iss/exp, tested both directions), V13 secrets facade + fail-closed config, V14 data
minimization + `no-store`, V15 caps/timeouts, V16 one-envelope + two-layer redaction. **`9.2.1`
(signature) was the single unmet L1 code/config item; it is now human-waived** (`asvs.waivers =
["9.2.1"]`, recorded by Brett in `.pipeline/waivers.json`), so `asvs.l1_l2_missing = []` and
**`asvs.reconciled = true`**. Plan-declared waivers (9.2.1, V6 passwords, V12 TLS, V14 at-rest, V11
crypto, V7 session) are read for context; V6/V11/V7 are genuinely n/a (no surface), V14 at-rest is
reconciled via the declared `data_protection_waiver` (data_surface), V12 is n/a (loopback); 9.2.1 is
now covered by the human-recorded ASVS waiver.

## Input-surface & data-surface reconciliation

- **input_surface (reconciled):** 7 implemented request sources = 7 declared (acceptance.md
  Input-surface table). Each carries a validation contract (AC28 typed schema / cursor+limit) plus a
  rate-limit control or a reasoned read-only waiver. `/analyze` + `/rerun`: Tier-1 IP + Tier-2 uid +
  daily cap; `DELETE /photos/{id}` + `DELETE /account`: Tier-2 uid; the three own-data GET reads:
  keyset-bounded read waivers. `uncontrolled: []`.
- **data_surface (reconciled):** 13 stored fields classified; the raw photo blob is the one sensitive
  field. Every sensitive/personal field carries a recorded `data_protection_waiver` in acceptance.md
  (localhost single-user, copies of files already unencrypted on the same disk; useful controls
  applied instead: data minimization, owner-scoping, `no-store`, gitignored `var/`, server-built
  paths). `unprotected: []`. (Void the instant the app is hosted — KMS envelope + RLS required.)

## Complete findings inventory

| # | source | id | severity | exploitable | location | disposition |
|---|---|---|---|---|---|---|
| 1 | semgrep | formatted-sql-query | WARNING | no | app/db/__init__.py:73 | reported-only (waived: `# nosemgrep`, PRAGMA + int constant) |
| 2 | semgrep | sqlalchemy-execute-raw-query | ERROR | no | app/db/__init__.py:73 | reported-only (waived: `# nosemgrep`, PRAGMA + int constant) |
| 3 | semgrep | dynamic-urllib-use-detected | WARNING | no | scripts/seed_dev_user.py:69 | reported-only (waived: `# nosemgrep`, dev-only, loopback emulator host) |
| 4 | semgrep | formatted-sql-query | WARNING | no | tests/test_key_secrecy.py:56 | reported-only (waived: `# nosemgrep`, PRAGMA + catalog table names) |
| 5 | semgrep | sqlalchemy-execute-raw-query | ERROR | no | tests/test_key_secrecy.py:56 | reported-only (waived: `# nosemgrep`, PRAGMA + catalog table names) |
| 6 | semgrep | detect-non-literal-regexp | WARNING | no | app/static/vendor/firebase-auth-compat.js:1 | reported-only (3rd-party vendored minified SDK FP; cannot inline-waive without breaking committed `.sha256`) |
| 7 | osv | GHSA-6w46-j5rx-g56g (PYSEC-2026-1845 / CVE-2025-71176) | MEDIUM (6.8) | no | pytest 8.3.5 (dev-only) | reported-only (committed `osv-scanner.toml` waiver; below 7.0 gate floor; fixed in pytest 9.0.3) |
| 8 | manual-6a (lockfile) | pyproject-without-recognized-lockfile | LOW (warn) | no | pyproject.toml / uv.lock | reported-only (FP — hook doesn't recognize `uv.lock`, which IS updated with exact `firebase-admin==7.4.0`) |
| 9 | manual-6g | ASVS 9.2.1 | CRITICAL | no (loopback-bound) | app/auth/firebase.py:180 | waived — human-recorded (`.pipeline/waivers.json`, approved_by Brett) |

## Fixes applied

None. No exploitable code defect was found. The `# nosemgrep` triage comments added to
`app/db/__init__.py:73`, `tests/test_key_secrecy.py:56`, and `scripts/seed_dev_user.py:69` are
false-positive waivers (the designed, diff-reviewable waiver channel — CI re-runs Semgrep full-tree
and honors committed ignore markers), not fixes of real vulnerabilities. `fixed_count: 0`.

## Could not remediate (human review required)

None outstanding. The one finding that was here — **ASVS 9.2.1** (finding #9) — has been resolved by a
human-recorded waiver in `.pipeline/waivers.json` (approved_by Brett, 2026-07-19T04:06:14Z). See the
ASVS finding section above.

## Action required (dependency / advisory)

- **OSV / pytest CVE-2025-71176 (6.8, dev-only):** already filtered by the committed
  `osv-scanner.toml`; below the 7.0 deploy-gate floor. If desired, bump dev dependency `pytest` to
  **9.0.3**. Not gating.
- **lockfile-check FP:** none needed — `uv.lock` is updated in lockstep with the exact
  `firebase-admin==7.4.0` pin; the warning is the hook's lack of `uv.lock` awareness.

## STRIDE delta addendum

Empty — the diff introduced no attack surface uncovered by the plan's threat model.
