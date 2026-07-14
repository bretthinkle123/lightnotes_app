---
status: clean
ran_at: 2026-07-13T22:20:53Z
scope: diff
since_commit: b28ab2dfa46b9db41c75fbbe5ab546f983173c77
critical_count: 0
warning_count: 11
fixed_count: 1
total_findings: 12
semgrep_findings: 8
osv_findings: 2
checkov_findings: null   # n/a — no infra/ in the change set
trivy_findings: null     # fs vuln scan incomplete (DB download blocked); see Scanner liveness
osv_max_cvss: 6.8
---

# Security report — Feature 1 (LightNotes)

**Verdict: `status: clean`** — zero critical findings remain, and the OSV CVSS floor is now
**cleared**. The gating pillow CVEs (four × CVSS 7.5) were remediated by the **debugging** role
(pillow 12.2.0 → 12.3.0, exact pin + regenerated `uv.lock` + new pin-guard test
`tests/test_dependency_pins.py`), verified this pass by an OSV re-scan: only the two **dev-only
pytest** MODERATE CVEs remain (~CVSS 6.8, below the 7.0 floor), so `osv_max_cvss` drops to **6.8**
and the deploy gate's OSV conjunct is satisfied. `osv_waiver` stays `null` — this was a real fix,
not a waiver. No exploitable application-code defect was found; every STRIDE mechanism the plan
named is implemented and effective, and the ASVS L1/L2 baseline for all triggered chapters
reconciles.

**Re-scan note (this pass):** only OSV + a Semgrep pass over the updated diff were re-run — the
remediation touched only `pyproject.toml`, `uv.lock`, and the new `tests/test_dependency_pins.py`
(which scans clean; no app code changed). All non-OSV gate fields are unchanged and re-confirmed.

## Scope

Diff-scoped working-tree change set on `feature-1-core-flow-ui` vs the initial commit
`b28ab2d` (greenfield — essentially all of `app/`, `tests/`, `scripts/ci/`, `.github/workflows/`,
`pyproject.toml`, `uv.lock`, plus the design export and vendored React). No `infra/`, no
Dockerfile, no mobile store target → Checkov, Trivy-config/image and store-compliance are out of
scope.

## Scanners run (liveness)

| Scanner | Result | Artifact | Stamp |
|---|---|---|---|
| Semgrep (auto, secrets, owasp-top-ten, python, javascript, github-actions) | **live**, 8 findings (all WARNING/INFO, all in `design/support.js`) | `.pipeline/semgrep.json` (re-run incl. new pin-guard test, 0 new) | ✓ |
| OSV Scanner | **live** (re-run post-bump), **2 CVEs** (dev-only pytest; pillow now clean) | `.pipeline/osv.json` | ✓ |
| Gitleaks (`dir`) | **live**, 0 secrets | `.pipeline/gitleaks.json` | ✓ |
| Trivy fs (vuln) | **INCOMPLETE — disclosed** (vuln DB download blocked: `mirror.gcr.io` egress filtered) | — | ✓ (exit 1) |
| Trivy fs (secret+misconfig) | **live**, 0 secrets / 0 misconfig | `.pipeline/trivy-fs.json` | ✓ (exit 0) |
| ASVS Tier-1 SAST | **live**, 0 critical | `.pipeline/asvs-sast.json` | ✓ |
| lockfile-check | **live** → fixed (see below) | — | n/a |
| ast-grep (advisory) | **live**, 0 structural hits | — | ✓ (exit 0) |
| SBOM (CycloneDX) | **generated**, 41 components | `.pipeline/sbom.cdx.json` | n/a |

**Scanner-liveness note (M4″-A9):** Trivy's filesystem **vuln** scan could not fetch its
vulnerability DB (`https://mirror.gcr.io/v2/: Filtered` — this environment's egress is
default-deny). This is a **disclosed impossibility, not a silent zero** — `trivy_findings` is
recorded as `null`, not `0`. Trivy's secret + misconfig scanners (which need no DB) ran clean.
Dependency-CVE (SCA) coverage is fully provided by **OSV**, which ran successfully; Trivy fs is a
belt-and-suspenders second SCA opinion, so its vuln degradation leaves no SCA gap.

**Semgrep engine note:** 42 `PartialParsing` errors were emitted — all are Semgrep's own
GitHub-Actions rules failing to parse embedded bash snippets in the workflow YAML (e.g.
`build-provenance.yml`), **not** code findings. The scan itself completed over all 63 files.

## Complete findings inventory

Authoritative record — every finding from steps 2–6, exactly once. `exploitable` = the step-7
attack-vector judgment.

| # | source | id | severity | exploitable | location | disposition |
|---|---|---|---|---|---|---|
| 1 | semgrep | javascript...unsafe-formatstring | INFO | no | design/support.js:834 | reported-only |
| 2 | semgrep | javascript...prototype-pollution-loop | WARNING | no | design/support.js:1059 | reported-only |
| 3 | semgrep | javascript...wildcard-postmessage-configuration | WARNING | no | design/support.js:1277 | reported-only |
| 4 | semgrep | javascript...insufficient-postmessage-origin-validation | WARNING | no | design/support.js:1297 | reported-only |
| 5 | semgrep | javascript...unsafe-formatstring | INFO | no | design/support.js:1446 | reported-only |
| 6 | semgrep | javascript...unsafe-formatstring | INFO | no | design/support.js:1460 | reported-only |
| 7 | semgrep | javascript...unsafe-formatstring | INFO | no | design/support.js:1472 | reported-only |
| 8 | semgrep | javascript...wildcard-postmessage-configuration | WARNING | no | design/support.js:1650 | reported-only |
| 9 | osv | PYSEC-2026-2253 | HIGH (7.5) | no | pillow (was 12.2.0 → 12.3.0) | **RESOLVED** (debugging bump) |
| 10 | osv | PYSEC-2026-2254 | HIGH (7.5) | no | pillow → 12.3.0 | **RESOLVED** (debugging bump) |
| 11 | osv | PYSEC-2026-2255 | HIGH (7.5) | no | pillow → 12.3.0 | **RESOLVED** (debugging bump) |
| 12 | osv | PYSEC-2026-2256 | HIGH (7.5) | no | pillow → 12.3.0 | **RESOLVED** (debugging bump) |
| 13 | osv | PYSEC-2026-2257 | LOW (3.9) | no | pillow → 12.3.0 | **RESOLVED** (debugging bump) |
| 14 | osv | PYSEC-2026-1845 | MODERATE (~6.8) | no | pytest@8.3.5 (dev-only) | reported-only |
| 15 | osv | GHSA-6w46-j5rx-g56g | MODERATE (~6.8) | no | pytest@8.3.5 (dev-only) | reported-only |
| 16 | migration/supply-chain (lockfile-check) | manifest-without-lockfile (FALSE POSITIVE) | — | no | scripts/ci/lockfile-check.sh:82,94 | fixed |
| 17 | manual-6d | DoS efficacy: blocking calls on async event loop | MEDIUM | no | app/routes/analyze.py:293-300 | reported-only |

**Post-remediation totals** (this pass): the 5 pillow CVEs (#9–13) are **resolved** by the
debugging bump and no longer appear in the OSV re-scan, so they leave the live counts.
`total_findings = 12` (8 semgrep + 2 remaining OSV + 1 lockfile-fixed + 1 manual-6d),
`critical_count = 0`, `warning_count = 11`, `fixed_count = 1`. Rows #9–13 are retained above for
audit continuity with their resolved disposition; the 2 remaining OSV findings are #14–15.

### Finding detail

**#1–8 — Semgrep findings in `design/support.js`.** All eight land in the Claude Design export's
tooling script (`design/support.js`) — postMessage-origin / prototype-pollution / format-string
patterns in the design canvas's own support code. `design/` is **reference/source material and is
NOT served by the app** (only `app/static/` is mounted via `StaticFiles`; `main.py:37`), so this
code never executes in the deployed application's context and is not part of its runtime attack
surface. All are WARNING/INFO (no ERROR/critical), so they are advisory and CI's semgrep gate
(`--severity ERROR --error`, `pipeline-ci.yml:155`) will not block on them. **Not fixed** —
third-party design-export tooling, not app code, and not exploitable in this app. Deliberately
left scanned (not `.semgrepignore`d) so the U-09 scope reconciliation stays honest.

**#9–15 — OSV dependency CVEs.** See **Action required**.

**#16 — lockfile-check false positive → fixed.** See **Fixes applied**.

**#17 — DoS efficacy (async event loop).** `POST /analyze` is `async def`, but its CPU-bound and
blocking steps run synchronously on the event loop: `decode_image` (native LibRaw/Pillow decode),
`compute_metrics` (numpy), and `generate_analysis → anthropic_client.generate_recipe`, whose
`client.messages.parse(...)` is a blocking network call bounded by the 60 s timeout. (ast-grep's
async-blocking rule found **0 lexical hits** because the blocking `messages.parse()` call sits in a
*sync* helper `generate_recipe`, not lexically inside the `async def` — advisory-only, so it feeds
no count.) While one request is in flight the single event loop cannot service others.
**Assessed MEDIUM, not critical, and not fixed:** the plan's *named* DoS mitigations remain fully
effective and are **not** rendered inert by this — the IP-keyed throttle runs in middleware before
the handler, the 50 MB / 100 MP caps run, and the 60 s outbound timeout bounds the worst case; the
app is a **single direct process, personal-use, no load balancer** by design (so this is not the
M3 multi-tenant/ALB pitfall). Recommendation (non-blocking): if concurrency ever matters, offload
`decode_image`/`compute_metrics`/`generate_recipe` via `starlette.concurrency.run_in_threadpool`
or `anyio.to_thread.run_sync`.

## Fixes applied

**#16 — `scripts/ci/lockfile-check.sh` taught to recognize `uv.lock` (and `pdm.lock`).**
- *What was wrong:* the supply-chain lockfile check recognized only `poetry.lock` / `Pipfile.lock`
  as valid Python lockfiles. This project locks with **uv** (`uv.lock`, 70 KB, present in the
  change set, exact `==` pins throughout). The check therefore emitted
  `BLOCK: new pyproject.toml declares dependencies with no poetry.lock / Pipfile.lock` (exit 2) —
  a **false "deps unlocked" verdict** for a fully-locked project, which would also **falsely block
  the merge** (CI runs this exact script at `pipeline-ci.yml:240`, where exit 2 fails the job).
- *Before* (lines 82, 94): `{ changed_has 'poetry\.lock' || changed_has 'Pipfile\.lock'; }`
- *After:* `{ changed_has 'uv\.lock' || changed_has 'pdm\.lock' || changed_has 'poetry\.lock' || changed_has 'Pipfile\.lock'; }`
  (both the pyproject-guard and the Rule-3 re-lock check; block/warn messages updated to match).
- *Re-scan confirmation:* re-running the fixed check exits **0 / clean** in both working-tree mode
  and CI mode (`SCAN_BASE=HEAD`); the edited script itself re-scans clean under Semgrep. Deps are
  genuinely locked — this fix makes the tooling report that accurately.

*(Note: the global copy at `$HOME/.claude/hooks/lockfile-check.sh` carries the same gap but is
outside the repo change set and is not what CI runs; the authoritative repo copy is fixed.)*

## Could not remediate

None. Every finding is either fixed (#16), reported-only advisory in non-served code (#1–8, #17),
or an OSV dependency bump owned by the debugging role (#9–15, below).

## OSV dependency CVEs — remediation status (U-19/D2)

**Resolved this cycle by the debugging role:** pillow **12.2.0 → 12.3.0** (exact pin in
`pyproject.toml`, `uv.lock` regenerated, installed `PIL.__version__ == 12.3.0`, guarded by the new
`tests/test_dependency_pins.py`). The OSV re-scan confirms all five pillow CVEs (PYSEC-2026-2253,
-2254, -2255, -2256, -2257) are **gone**, dropping `osv_max_cvss` from 7.5 → **6.8** (below the
7.0 floor). `osv_waiver` remains `null` — a real fix, not a waiver.

**Remaining (below the ≥7.0 gate floor — reported only, human/debugging discretion):**

| Package | CVEs | Current | Safe version | CVSS | Notes |
|---|---|---|---|---|---|
| **pytest** (dev-only) | PYSEC-2026-1845, GHSA-6w46-j5rx-g56g | 8.3.5 | **9.0.3** | MODERATE (~6.8) | Vulnerable tmpdir handling. **Dev/test dependency only** — not on the request path, not shipped. Below the ≥7.0 gate floor, so non-gating; safe to bump at leisure. |

## STRIDE mechanism verification (6d) — plan.md Threat Model

All 10 threats' named mechanisms verified **present and effective** (efficacy question answered,
not just presence). `stride_mechanisms_verified: 10`, `stride_mechanisms_missing: 0`.

| # | Threat | Mechanism | Evidence | Efficacy |
|---|---|---|---|---|
| 1 | Spoofing (L, accepted) | outbound API-key auth over TLS | `anthropic_client.py:853` (SDK verifies `api.anthropic.com`) | ✓ TLS by SDK; no inbound identity by design |
| 2 | **Tampering — decode bomb (H)** | 50 MB read-time cap + pixel cap **before** native decode + try/except → 413/415 + downscale ≤1024px | `decode.py:98-119` (chunked read aborts mid-stream), `:141-150` pixel cap called at `:157` (RAW, before `postprocess()`) and `:174` (raster, before `np.array`), `:45` `Image.MAX_IMAGE_PIXELS`, `_downscale` | ✓ **caps precede the expensive decode** (`Image.open`/`rawpy.imread` are header-lazy; pixel check runs before pixel materialization) |
| 3 | Tampering — prompt injection (M) | anchored `Literal` allowlists; filename never in prompt | `schemas.py` FocalHint/LightHint + `extra="forbid"`; validated `analyze.py:291`; `recipe.py` prompt built from numbers + enums only | ✓ Pydantic rejects out-of-enum (422) before the value reaches the prompt |
| 4 | Repudiation (L) | structured per-request log (requestId/traceId/operation) | `middleware.py` RequestContextMiddleware binds contextvars | ✓ |
| 5 | **Info Disclosure — API key (H)** | single `get_secret` facade; log redaction; key never in envelope | `secrets.py:38` sole `os.environ` credential read; `logging/__init__.py:19-40` `_redact`; `anthropic_client.py` uses `get_secret` | ✓ facade is the **only** credential reader (grep-verified); re-reads env each call → honors rotation; envelope carries only code/message/requestId |
| 6 | Info Disclosure — errors (M) | one error-envelope facade; generic 500; stack server-side only | `errors.py` app-wide handlers incl. catch-all `Exception`→500; only `error_type` class-name logged, never `str(exc)` | ✓ registered app-wide; security headers ride error responses (`SecurityHeadersMiddleware` outer) |
| 7 | Info Disclosure — image bytes (M) | only derived metrics egress; bytes never logged/persisted | `recipe.py` sends metrics+enums only; **no disk/db write in `app/`** (grep: only sink is client-side `navigator.clipboard`) | ✓ no-persistence claim holds |
| 8 | Info Disclosure — filename XSS (M) | server sanitize (anchored charset) + React text-node encoding | `decode.py:72-88` `sanitize_filename`; `app.js` renders `result.file` as text child; **no `dangerouslySetInnerHTML`/`innerHTML`** (grep clean) | ✓ double defense (validation + output encoding) |
| 9 | **Denial of Service (H)** | Tier-1 IP-keyed throttle on `/analyze` (`/health` exempt) + caps + 60 s outbound timeout | `middleware.py` EdgeThrottleMiddleware, `THROTTLED_PATHS={"/analyze"}`, 429+Retry-After; `anthropic_client.py:832` `timeout=60.0` | ✓ **topology honest** — single process, no LB, so `request.client.host` is the true client IP (not an LB IP); `/health` probe exempt. Caveat: event-loop blocking (finding #17) does not defeat these named controls |
| 10 | EoP — native parser (M) | no authz to escalate; caps+try/except bound native surface; CI CVE scanning | `decode.py`; OSV/Trivy in CI | ✓ ongoing control working — OSV flagged the pillow CVEs this run |

## STRIDE delta / attack-surface reconciliation (6f)

`stride_new_threats: 0` — empty addendum. The diff implements exactly the threat-modeled app.
Reconciled every new/changed surface from `surface-delta.md` against the diff:
- **`POST /analyze` real handler, client `fetch('/analyze')` (T8)** — lands on the same `/analyze`
  handler already fully threat-modeled (upload/validation/DoS/error-envelope). No new server surface.
- **`GET /static/samples/*.jpg` mount** — read-only, app-bundled, same-origin static serving via
  Starlette `StaticFiles` (path-traversal-hardened); covered by the "served static UI" asset. No
  new threat.
- **`GET /`, `GET /static/*`, vendored React** — fixed-path disk reads / same-origin static assets;
  CSP `script-src 'self'` keeps the vendored (not CDN) React compliant. No new trust boundary.
- No new outbound boundary, no persistence sink, no authz/privilege surface introduced.

## ASVS 5.0.0 verification (6g) — `reconciled: true`

Triggered chapters (from the plan's `## ASVS Compliance` block, independently confirmed against the
diff): **V1, V2, V3(headers), V4, V5, V11, V12, V13, V14, V16**. L1+L2 verified universally; no
in-scope L3 (personal-use, no regulated data). `l1_l2_missing: []`, `l3_in_scope_missing: []`,
`reqs_verified: 16`.

- **V1 encoding/sanitization** — filename anchored allowlist + React text-node output encoding; no
  SQL/command sinks (Semgrep clean). ✓
- **V2 validation / anti-automation (2.4)** — Pydantic `extra="forbid"` + `Literal` enums; unknown
  query params → 422 (`analyze.py:_reject_unknown_query_params`); rate-limit = 2.4.1. ✓
- **V3 web security headers** — HSTS, CSP (`default-src 'self'`, `script-src 'self'`), `nosniff`,
  `X-Frame-Options: DENY`, Referrer-Policy, Permissions-Policy (`middleware.py:377-394`). ✓
- **V4 API** — two routes, method-constrained (`GET /analyze`→405), CORS explicit allowlist (no
  wildcard, `allow_credentials=False`). ✓
- **V5 file handling** — size cap, pixel cap, decode-validation, downscale, no persistence. ✓ (5.1.1/5.2.2)
- **V11/V12 crypto & comms** — TLS to Anthropic; no custom/weak crypto (ASVS-SAST Tier-1 clean). ✓ (12.2.1)
- **V13 config** — secrets via facade, none in source/VCS (gitleaks+grep clean), CORS default-deny. ✓ (13.1.1)
- **V14 data protection** — API key facade+redaction; image bytes not persisted/logged; only metrics egress. ✓ (14.1.1/14.2.1)
- **V16 logging & error handling** — requestId/traceId structured logs, redaction, error envelope (no
  stack/internal leak). ✓ (16.2.1/16.5.1/16.5.3)
- **Every cited ASVS req ID** in the STRIDE mitigations (12.2.1, 5.1.1, 5.2.2, 2.2.1, 1.3.1, 2.3.1,
  16.2.1, 14.2.1, 13.1.1, 16.5.1, 16.5.3, 14.1.1, 3.4.x, 2.4.1, 4.2.1, 15.x) has a verified
  implementation.

**`n/a` chapters:** V6 (auth), V7 (session), V8 (authz), V9 (tokens), V10 (OAuth) — the plan's
waiver is **honest**: there is genuinely **no** identity/session/token/authz surface anywhere in the
diff (the "Sign in" nav item is an inert hover span with no handler; `allow_credentials=False`; no
cookies/JWT/roles). Recorded `n/a`, not counted as missing; `asvs.waivers: []` (no `waivers.json`
entries needed because these are no-surface, not unmet-code/config).

## Input-surface / data-surface reconciliation

- **`input_surface`**: 1 declared / 1 implemented / `uncontrolled: []` / reconciled. The one input
  source, `POST /analyze`, carries **both** a validation contract (`AnalyzeForm` enums + `extra=forbid`,
  50 MB/100 MP + decode-validation, unknown-query-param rejection — AC6) **and** a rate-limit policy
  (IP-keyed throttle — AC7). `GET /health` is a no-data liveness probe (documented N/A, throttle-exempt).
- **`data_surface`**: 0 classified / 0 sensitive / `unprotected: []` / reconciled. LightNotes is
  **stateless** — no DB/cache/disk write of user data (verified: the only write sink is client-side
  `navigator.clipboard`). The "no stored user data" claim holds. The `ANTHROPIC_API_KEY` is a runtime
  credential (covered by V14/secrets), not stored user data.

## Log-sink safety (6e)

Clean. All logging is structlog structured-JSON (`JSONRenderer` escapes CR/LF → no log-forging);
call sites log only `operation` (method+path), `error_type` (class name), counts, and a parsed
`client_ip` — never a raw request body, exception message, filename, secret, or PII. The `_redact`
processor scrubs credential-shaped fields centrally.
