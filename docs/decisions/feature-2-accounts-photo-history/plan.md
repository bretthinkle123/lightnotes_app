---
feature: "Feature 2 — user accounts + private photo history (localhost simulation)"
branch: feature-2-accounts-photo-history
planned_at: 2026-07-16
revised_at: 2026-07-16
revision_pass: "1 of 1 (post plan-audit; addresses both [material] flags — see ## Revision notes)"
addresses_audit: "plan-audit.md (audited plan_sha256 702856e0aa7877d314bd59eccc2ed3ec9436333597bd432ff7caa4cbe73c9782)"
supersedes: "the AWS/GDPR plan (plan_sha256 d63b39db…) — void, see ## Scope reset"
---

# Plan — Feature 2: user accounts + private photo history (LightNotes)

## Scope reset

**This plan replaces the previous Feature 2 plan in full. Do not read the two as a diff.**

The prior plan was built for a hosted, multi-tenant, GDPR-regulated service: Amazon RDS for
PostgreSQL, S3, KMS envelope field-encryption, Secrets Manager, Terraform under `infra/`, an
append-only audit trail, GDPR lawful-basis + Art. 9 special-category consent gating, a DPIA launch
blocker, a 12-month auto-purge job, and export-my-data as a legal obligation. On 2026-07-14 the
operator rescoped the feature (`.pipeline/requirements.md`, final section — which supersedes every
earlier section of that file, including the Resolved section and the D1–D8 resolutions). **All of
that architecture is void.**

What LightNotes actually is: a personal **portfolio/showcase project on GitHub**, run on **localhost
only**, not shipped, with no real users and no real data subjects. The operator uses it occasionally
on their own RAW photos before editing in Lightroom. Accounts + photo history are a **local
simulation** that demonstrates the feature. Others will read the repo; some may clone it.

Four constraints shape every decision below:

1. **Zero paid infrastructure.** No AWS, no cloud, no `infra/`. Local SQLite, local filesystem, a
   local Firebase Auth **emulator**. The only thing that costs money is the Anthropic Claude call.
2. **The Claude API key + spend are the top risk.** The repo is **public**. A leaked key is the
   single highest-severity outcome here, and an uncapped bill is the second. These get named STRIDE
   rows, concrete mechanisms, and 11 of the 38 acceptance criteria.
3. **A stranger can clone and run it** — `uvicorn app.main:app` plus one trivial step (`make auth`).
4. **`/health` returns 200 with no DB, no emulator, and no cloud resource** — `smoke-check.sh` fires
   on every implementation segment, so a dependency-coupled boot would stall the whole run. This is
   **AC1**, and it forces both the DB and Firebase init to be lazy.

**What the reset removes, explicitly** (each was in the prior plan; none is built here): the DPIA
launch blocker, the Art. 9 special-category escalation, GDPR/CCPA lawful-basis + consent capture
(D2/D3 void — no `consent_at`, no `special_category_consent_at`, no `require_consent` guard), the
12-month auto-purge job, the 24-month audit-retention basis, data-subject-rights-as-legal-obligation
(**export-my-data is dropped** — it existed only as a DSR), the append-only audit facade, the
admin/support metadata-only role (D8 dropped — there is no role above "owner"), the KMS crypto
facade, and every Terraform module. Retained items — per-user ownership/isolation, photo history +
re-run + the 2-version bound, delete-photo, delete-account — are justified **as useful product
features**, never as compliance controls.

Behavioral intent from the earlier requirements **does** survive (it is product intent, not
architecture): accounts, photo history, view/re-run, the 2-version bound, cursor pagination,
synchronous re-run with a hard timeout, and owner-only isolation.

---

## Summary

Feature 2 gives LightNotes per-user accounts and a private photo history, entirely on localhost.
`POST /analyze` becomes authenticated and persists each run — the raw photo to a gitignored local
directory, its metadata + Claude's letter to a local SQLite file — owned by the Firebase `uid` from a
verified ID token. A new `/api/photos*` surface lists the caller's photos (keyset pagination), shows
one photo with its ≤2 result versions, streams the stored image back, re-runs the analysis
synchronously (evicting the oldest so at most 2 remain), and deletes a photo or the whole account.
Auth runs against a **local Firebase Auth emulator** through the `auth-patterns` facade with an
honest `firebase-admin` code path — no billed project exists (the project id is `demo-lightnotes`,
which Firebase treats as emulator-only).

The approach is **"the cheapest boring thing that is still honest."** SQLite over a managed DB
because there is no cloud; the local filesystem over S3 because there is no cloud; the emulator over
a real Firebase project because it is free, offline, and exercises the same SDK path a real
deployment would. The one place this plan spends real design effort is the Anthropic key and its
spend: the key stays behind the existing `app/config/secrets.py` facade, never reaches the browser,
and is scrubbed from logs by **both** field name and value shape; and every path that can trigger a
paid Claude call is throttled per-IP, throttled per-user, and counted against a **durable,
fail-closed, env-configurable global daily cap enforced inside the single SDK chokepoint** — so a
future paid path cannot be added that bypasses it. That last clause is a **claim with teeth**: a
tree-scan test (**AC37**) asserts `generate_recipe()` is the *only* caller of the Anthropic SDK in
the whole tree, so "no paid path bypasses the cap" is enforced in CI rather than asserted in prose.

**Top-level alternatives rejected:** (a) keeping the AWS design pointed at LocalStack — preserves all
the complexity (KMS, IAM, Terraform, RLS) while simulating none of the benefit, and still can't run
from a bare clone; (b) no persistence, faking history in browser `localStorage` — wouldn't
demonstrate the thing the portfolio exists to show (server-side ownership + isolation); (c) a
single-user app with no auth — owner isolation is the core of what is being simulated and isn't
demonstrable with one implicit user.

---

## Stack notes

Every default assessed against *this* project — a localhost-only, zero-infrastructure, public
portfolio app. Three defaults endorsed, three deliberately declined; the declines are the checkpoint
items.

| Concern | Pipeline default | This plan | Assessment |
|---|---|---|---|
| Backend language | Python | **Python 3.12** (unchanged) | Endorsed — existing codebase. |
| Frontend language | JavaScript | **JS, build-free vendored UMD** (unchanged) | Endorsed — matches the existing no-Node-build rule. |
| Cloud / infra | **AWS + Terraform** | **NONE** | **Declined — operator hard constraint.** Zero paid infrastructure; no `infra/` is created. `iac-conventions` deliberately not invoked. |
| Database | SQL (variant by need) | **SQLite** (stdlib `sqlite3`) | Endorsed *as SQL*; variant = SQLite (DDIA rationale below). |
| Migrations | Alembic | **NONE** — idempotent `schema.sql` + `PRAGMA user_version` | **Declined — justified below.** |
| Auth | Firebase Auth | **Firebase Auth via the local emulator** | Endorsed in shape (facade + `firebase-admin` + `require_auth`), localized in runtime. No billed project. |
| Logging | structlog → stdout | **structlog** (unchanged) + a new value-shape scrubber | Endorsed; CloudWatch/X-Ray/Sentry stay deferred (no cloud). |
| Secrets | AWS Secrets Manager behind a facade | **Environment behind the existing `app/config/secrets.py` facade** | Endorsed — `secrets-management` explicitly permits env for personal use, and the facade already exists with the documented swap-in comment. **Unchanged file.** |
| Packaging | — | **Direct process** (unchanged) | Endorsed — already justified in CLAUDE.md. |

**Declining Alembic/SQLAlchemy (what / why / how).** *What:* stdlib `sqlite3` with one committed
`app/db/schema.sql` applied idempotently (`CREATE TABLE IF NOT EXISTS`) on first DB use, stamped with
`PRAGMA user_version`. *Why over the default:* Alembic's value is managing schema **evolution across
environments you cannot drop** — a production DB with data you must migrate rather than recreate.
Here the DB is a **disposable, gitignored, single-user local file**; the operator's stated reset
procedure is *delete the file*. A migration tool would add two dependencies, a `migrations/versions/`
tree, an `env.py`, and a round-trip reversibility test — to manage the evolution of a four-table
schema with no deployed instances. That is the over-engineering the operator explicitly warned
against. *Alternatives:* SQLAlchemy Core without Alembic (rejected — buys query-building for ~12
hand-written statements and still adds a dep); full ORM + Alembic (rejected — as above). *How the gap
is covered:* `user_version` records the schema generation and the README documents "delete
`var/lightnotes.db` to reset" as the supported upgrade path. **Consequence stated plainly:** a schema
change in a future feature will require the operator to delete their history. Accepted for a local
simulation — and the moment this app grows a second environment, Alembic becomes correct.
*Pipeline note:* no migration is added, so the migration-reversibility criterion does **not** apply;
**AC25** (idempotent bootstrap) is its cheap local analogue.

**CLAUDE.md Stack lines change** (checkpoint item — this is the project's first data store and first
auth provider):

- `Data stores: none` → **`SQLite (stdlib sqlite3) — local file var/lightnotes.db, gitignored; :memory: in tests`**
- `Migration tool: none` → **stays `none`** — idempotent `app/db/schema.sql` + `PRAGMA user_version`
- `Auth provider: none` → **`Firebase Auth via the local emulator (auth-patterns facade, firebase-admin); no billed project (demo-lightnotes)`**
- `Cloud / IaC: none` → **stays `none`** — explicitly unchanged; this feature provisions nothing
- `Packaging / runtime` → unchanged (direct process) + one optional dev step (`make auth`)
- `Observability` → unchanged (structlog → stdout)

**New dependency — `firebase-admin` (exactly one).** *What:* the official Admin SDK, used solely for
`verify_id_token` and `delete_user`. *Why:* the operator asked for "an honest SDK code path" — the
same call a real deployment makes, which is what makes this a *simulation* rather than a mock. With
`FIREBASE_AUTH_EMULATOR_HOST` set the SDK talks to the emulator and skips signature verification
(documented emulator behavior); unset it and point at a real project and the same code verifies real
RS256 tokens. *Alternative rejected:* hand-verifying the emulator's JWT with PyJWT — lighter, but not
an honest SDK path, wouldn't port to real Firebase, and hand-rolled token validation is exactly what
`auth-patterns` exists to prevent. *Tradeoff accepted:* `firebase-admin` pulls a large transitive
tree (google-api-core, grpc, google-cloud-*), widening the OSV/Trivy surface of a public repo for a
localhost tool. Worth it for the honest path; a conscious cost.

**Version pin: `firebase-admin==7.4.0` — O1 RESOLVED.** *Provenance:* plan-audit performed the
registry lookup this plan could not (I was under a no-network constraint) and returned verified facts
as of **2026-07-16**: `7.5.0` released **2026-07-02** — **14 days old, inside the 30-day cooldown, so
it must not be pinned**; `7.4.0` released **2026-04-09** — ~98 days old, past cooldown, on the
**current 7.x major line**, and requires Python ≥ 3.9 (compatible with this project's 3.12). The pin
is therefore **`firebase-admin==7.4.0`**, exact (no range, no `^`, no `~`) per the determinism rule.
This supersedes the pre-audit draft's proposed `7.5.0` everywhere it appeared (*Files affected* →
`pyproject.toml`, and `tasks.md` T3). The earlier advisory to prefer "the mature 6.x line" is **not**
followed: 7.4.0 is itself past cooldown *and* current-major, so it dominates a 6.x pin on both axes —
there is no remaining reason to pin a superseded major. No other Python dependency is added.

**`firebase-tools` (dev-only, not a project dependency) — O2 RESOLVED: pinned.** The emulator starts
via `npx -y firebase-tools@<version> emulators:start --only auth --project demo-lightnotes`, wrapped
in `make auth`. *Why npx over Docker:* there is **no official Firebase emulator image**; community
images are unofficial, and putting an untrusted image reference in a public repo's compose file is a
supply-chain smell. `npx` runs the official npm package with no `node_modules/`, no lockfile, and no
build step — preserving the no-Node-build rule (this is a dev tool, outside the app's runtime and its
dependency-audit surface). *Cost:* Node ≥ 20 + a first-run download.

*The pin, and why it is specified as a rule rather than a literal.* Leaving `npx -y firebase-tools`
floating means `make auth` resolves to whatever npm published today — so "clone and run" is not
reproducible over time, and a stranger cloning in six months gets a different emulator than the one
this plan was validated against. The Makefile therefore declares the version **once**, at the top:

```make
FIREBASE_TOOLS_VERSION := <exact semver, resolved at T3 build time — see the rule below>

auth:
	npx -y firebase-tools@$(FIREBASE_TOOLS_VERSION) emulators:start --only auth --project demo-lightnotes
```

I deliberately do **not** name the version literal here: I have no verified registry snapshot for
`firebase-tools` (the audit's lookup covered `firebase-admin` only), and inventing a version number I
cannot verify is exactly the failure mode O1 existed to avoid — a fabricated pin is worse than an
honest floating one. So the plan pins the **mechanism and the selection rule**, and implementation
resolves the literal deterministically at T3: run `npm view firebase-tools versions --json`, take the
**newest version at least 30 days old** (the same cooldown applied to `firebase-admin`), and commit
that exact `MAJOR.MINOR.PATCH` string into `FIREBASE_TOOLS_VERSION`. **AC33 asserts the pin exists
and is exact** — a tree-scan for a bare `firebase-tools` invocation with no `@version` fails — which
enforces the reproducibility property regardless of which version the lookup returns. That is the
honest split: the plan owns the invariant, the build owns the lookup, the test owns the enforcement.

**Skills deliberately NOT invoked, with reasons** (so the omissions read as decisions, not gaps):
`iac-conventions` (no infrastructure); `regulated-data-conventions` (no regime, no real data subjects
— the reset removed the compliance apparatus); `audit-trail-conventions` (no regulated records; the
five `logging-conventions` categories cover the need); `data-lifecycle-conventions` (its
retention/DSR framing is exactly what the reset removed; its useful half — cascade completeness — is
handled exhaustively in *Deletion cascade* below, tractable because the entire storage surface is
**three** places: SQLite rows, one blob directory, and the emulator's user record — no caches, no
search indexes, no analytics); `containerization-conventions` (the app stays a direct process,
already justified in CLAUDE.md; the emulator is a dev tool, not app packaging).

---

## Auth

**Decision: Firebase Auth run entirely against the local emulator, through the `auth-patterns`
facade.** *What:* the frontend signs in with the Firebase JS SDK pointed at `http://127.0.0.1:9099`;
the backend verifies the ID token with `firebase-admin`, also pointed at the emulator. *Why:* the
operator requires zero cost, offline operation, and no billed project — but also an honest SDK path.
The emulator is the only option giving all four: Google's own tool, free, offline, speaking the real
protocol. *Alternatives rejected:* a real Firebase project on the free tier (a real cloud dependency
needing a Google account and console config, plus a committed API key on a public repo — and it fails
"clone and run"); a homegrown session/password store (password storage is precisely the risk
`auth-patterns` delegates, and the requirements chose social-OAuth-only to avoid it).

### What actually carries the auth boundary: `aud` + `iss`, not the signature

This is the single most important sentence in this section, so it is stated before the mechanics:
**in emulator mode `firebase-admin` skips signature verification by design, so the audience (`aud`)
and issuer (`iss`) claim checks are the only thing standing between a foreign token and an
authenticated session.** A signature check is what normally makes a token unforgeable; without it,
what remains is *scope* — a token is accepted only if it says it was minted **for this project** by
**this issuer**:

- **`aud` must equal `demo-lightnotes`** — the project id. A token minted for any other Firebase
  project (including a real, signed, perfectly valid one from someone else's production project) has
  a different `aud` and must be rejected.
- **`iss` must equal `https://securetoken.google.com/demo-lightnotes`** — the Firebase issuer for
  that project. A token from a different issuer entirely (another IdP, a hand-rolled JWT) must be
  rejected.
- `exp` / `iat` are checked as normal (expired → reject).

`firebase-admin`'s `verify_id_token` performs all three checks **locally, from the token's own
claims, with no network call and no emulator process** — emulator mode disables only the signature
step, not claim validation. Two consequences, both load-bearing:

1. **The check is testable offline.** Tests craft JWTs locally (arbitrary/absent signature) with a
   wrong `aud`, a wrong `iss`, or an expired `exp`, and assert **401** — no emulator, no network, so
   this sits inside AC34's "the suite runs with the emulator down and egress blocked" posture.
2. **The tests must include a positive control.** A wrong-`aud` test that passes because the token
   was malformed for some *unrelated* reason proves nothing — it would stay green if `aud` checking
   were removed entirely. So AC12 also asserts a **correctly-scoped token is accepted**, which is
   what makes the two rejection cases non-vacuous: same token shape, only `aud`/`iss` differ, and
   only the correctly-scoped one gets through.

**AC12** names all of it: missing · garbage · expired · **wrong-`aud`** · **wrong-`iss`** → 401, plus
the positive control. *Why the audit was right to call this material:* the prior AC12 named only
missing/garbage/expired — the three cases that would be caught by almost any implementation — and
omitted the two that specifically exercise the mechanism this design leans on **because** the
signature check is gone. Testing builds the named cases; an unnamed case is an untested case.

**Honest bound on what `aud`/`iss` buys.** It defends against a *foreign* token (wrong project, wrong
issuer, expired). It does **not** defend against a *locally minted* one: anyone who can reach the
emulator on `127.0.0.1:9099` can mint an unsigned token with the correct `aud`/`iss` for **any uid**,
and it will verify. The mitigation for *that* is the **loopback binding**, not the token check (see
the STRIDE Spoofing row). The two controls cover different attackers and neither substitutes for the
other; hosting this without swapping the emulator for real Firebase would be an immediate
account-takeover hole, which is why 9.2.1 is a **recorded waiver** rather than a silent gap.

**No bypass mode exists — by design.** There is no `AUTH_MODE=off`, no `SKIP_AUTH`, no
`if DEBUG: return fake_user()`. An auth-disable switch in a **public** repo outlives the reason it
was added — and it isn't needed: `/health` never touches auth (**AC1**), so the smoke check is green
without the emulator, and the SPA shell renders without it. Emulator down ⇒ sign-in fails in the
browser and every protected route returns **401**: the app **fails closed**, which is correct and
honest. This absence is itself a mitigation and appears in the STRIDE table.

**The facade + the portability seam.** Per `auth-patterns`, no route calls the SDK:

- `app/auth/firebase.py` — the **only** module importing `firebase_admin`. Lazy-initializes (first
  use, never at import — AC1's constraint) and exposes `verify_id_token(raw) -> Claims`, returning
  the **normalized claims object** (`uid`, `mfa_verified: bool`, `roles: list[str]`). This is the one
  place provider differences are absorbed; nothing else sees a Firebase type. It is also the one
  place `FIREBASE_PROJECT_ID` is consumed — the value that `aud`/`iss` are checked against.
- `app/auth/guards.py` — `require_auth`, a FastAPI dependency: extracts `Authorization: Bearer
  <jwt>`, calls the facade, returns `Claims`, raises `Unauthorized` (→ 401 envelope) on a
  missing/malformed/invalid/expired/**wrong-audience/wrong-issuer** token. Guard ordering per
  `auth-patterns` is `require_auth` → `require_mfa` → `require_role`; **`require_mfa` and
  `require_role` are not built** — MFA is out of scope and there is no role above "owner" (D8's admin
  role dropped by the reset). The `mfa_verified`/`roles` fields stay in the normalized claims
  **unused rather than removed**, per the requirements' explicit instruction, so a later feature adds
  a *guard* rather than a claim shape.
- `app/auth/__init__.py` — re-exports the guard + `Claims`; the only import surface routes use.

**How a user starts the emulator, exactly** (the "one trivial step"):

```
make auth      # → npx -y firebase-tools@$(FIREBASE_TOOLS_VERSION) emulators:start --only auth --project demo-lightnotes
```

- `firebase.json` (committed, repo root) configures it: auth emulator on `127.0.0.1:9099`, UI
  disabled. **`127.0.0.1`, not `0.0.0.0`** — an enabling condition, not cosmetics: emulator tokens
  are unsigned, so anyone reaching port 9099 can mint a token for any uid. Loopback binding is what
  makes that acceptable (STRIDE Spoofing row).
- **How the app points at it** — two env vars, read as ordinary non-secret config (not via
  `get_secret()`, whose fail-loud contract is for credentials; this follows the existing
  `ALLOWED_ORIGINS` precedent in `app/middleware.py`): `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099`
  (the SDK reads this variable itself — it is the documented switch that puts `firebase-admin` in
  emulator mode) and `FIREBASE_PROJECT_ID=demo-lightnotes`. Both ship in `.env.example` and are
  defaulted in code, so the documented run works with no `.env` at all.
- **The `demo-` prefix is load-bearing.** Firebase treats `demo-*` project ids as emulator-only: they
  can never reach a real project, so a stray billed call is impossible. That is why the id is
  `demo-lightnotes`.
- **The frontend Firebase config is committed and is NOT a secret.** `apiKey: "demo-api-key"`,
  `projectId: "demo-lightnotes"` in `app/static/app.js`, with `connectAuthEmulator(auth,
  'http://127.0.0.1:9099')`. A Firebase web apiKey is a public project identifier, never a credential
  — and this one is a placeholder for a project that does not exist. Called out to pre-empt both
  reviewer confusion and a gitleaks false positive on a public repo.
- **No service-account key file exists anywhere in the tree** (**AC13**). Emulator mode needs none;
  committing one would be the second-worst secret leak available in this repo.

**Sign-in providers.** Google via `signInWithPopup(auth, new GoogleAuthProvider())` — against the
emulator this opens Google's fake account-chooser, where any email creates a fake account, offline.
*Why popup over `signInWithRedirect`:* redirect flows use an iframe and would force a CSP `frame-src`
relaxation; popup does not. GitHub (D1's second provider) is **dropped**: against the emulator every
provider renders the identical fake chooser, so a second provider adds a button and zero value.

**Identity model.** The Firebase `uid` from the verified token is the only identity stored. **No
email, no display name, no photo URL is ever persisted** — the SPA reads those from its own Firebase
session for display. Genuine data minimization (nothing to leak), and it is *why* the
data-protection story below is as small as it is (**AC30**).

---

## Data / migrations

### Datastore selection — SQLite (DDIA rationale)

*What:* one local SQLite file, `var/lightnotes.db` (gitignored), via stdlib `sqlite3`. *Why (per
`ddia-patterns`):* the access pattern is **relational** — users own photos own results, with foreign
keys, a transactional 2-version eviction, and an ordered paginated scan. `ddia-patterns` says start
relational unless there is a clear reason not to; there is none. Among relational options SQLite is
the only one that costs nothing, runs **in-process** (no service to start — protecting "clone and
run" and AC1), is stdlib, and is maximally *boring* — the most-deployed database on earth, needing no
operational knowledge from a stranger. *Alternatives rejected:* Postgres in Docker (a second required
service, breaking the one-step budget and coupling the smoke check to a container); RDS (void); JSON
files on disk (no transactions — the 2-version eviction and the daily-cap increment both become racy,
and the cap's atomicity is a bill-protection control I won't hand-roll).

**DDIA answers for the record:** *Replication* — none (single local file; no availability
requirement). *Partitioning* — none (<1k photos). *Consistency* — a single writer process, so reads
are trivially read-after-write. *Operability* — **Proven:** yes. **Observable:** structlog events on
every write path. **Recoverable:** *no backups by design* — the DB is disposable and the photos are
copies of files already on the same disk; "recovery" is re-analyzing. An explicitly accepted risk,
not an oversight. **Access-controlled:** see below.

**Row-level security: NOT available — the one DDIA control this design cannot satisfy, flagged
rather than glossed.** `ddia-patterns` requires RLS for user-scoped relational data. **SQLite has
none** — no roles, no policies, no session variables; it is a library reading a file as whatever
process opened it. No version of this design gets RLS. The compensating control is structural:

> **Every function in `app/services/photos.py` that reads or writes a photo or result takes
> `owner_uid` as a mandatory first parameter and emits `WHERE owner_uid = ?`. There is no
> `get_photo(photo_id)` overload, no `list_all_photos()`, no unscoped read — the unscoped function
> does not exist to be called.** That module is the only one in the codebase writing SQL against
> `photos`/`results`.

*Why this is weaker than RLS, honestly:* RLS survives an application bug; this does not. It only
makes the bug **harder to write** — you must add a new unscoped function, visible in a diff and
greppable by the security agent, rather than forgetting a `WHERE` clause among a dozen scattered
queries. *Why acceptable here:* single-tenant, single-user, localhost, no network-reachable surface.
**If this app is ever hosted, this is the first thing that must change** (Postgres + RLS with `FORCE
ROW LEVEL SECURITY`, since the app role would own the tables). **AC14** (behavioral: cross-owner →
404) and **AC15** (structural: no unscoped function exists) are its teeth.

### Schema

`app/db/schema.sql` — four tables, applied idempotently:

```sql
PRAGMA foreign_keys = ON;   -- enabling condition — see below

CREATE TABLE IF NOT EXISTS users (
  uid          TEXT PRIMARY KEY,           -- Firebase uid from the verified token; nothing else
  created_at   TEXT NOT NULL,              -- ISO 8601 UTC
  last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS photos (
  id               TEXT PRIMARY KEY,       -- server-generated UUID4 — never client-supplied
  owner_uid        TEXT NOT NULL REFERENCES users(uid) ON DELETE CASCADE,
  display_filename TEXT NOT NULL,          -- sanitize_filename() output; DISPLAY ONLY, never a path
  extension        TEXT NOT NULL,          -- from decode.py's allowlist
  byte_size        INTEGER NOT NULL,
  created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_photos_owner_created
  ON photos(owner_uid, created_at DESC, id DESC);   -- serves the keyset page exactly

CREATE TABLE IF NOT EXISTS results (
  id           TEXT PRIMARY KEY,           -- UUID4
  photo_id     TEXT NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
  created_at   TEXT NOT NULL,
  tool_version TEXT NOT NULL,              -- D7 survives: which analyzer wrote this
  focal        TEXT NOT NULL,              -- the allowlisted enum used for this run
  light        TEXT NOT NULL,
  result_json  TEXT NOT NULL               -- the AnalysisResult, serialized
);
CREATE INDEX IF NOT EXISTS idx_results_photo_created
  ON results(photo_id, created_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS claude_call_budget (
  day   TEXT PRIMARY KEY,                  -- UTC date, 'YYYY-MM-DD'
  calls INTEGER NOT NULL
);
```

**`PRAGMA foreign_keys = ON` is an enabling condition, not a nicety (U-02).** SQLite defaults foreign
keys **OFF**, **per connection**, for backwards compatibility. Without it every `ON DELETE CASCADE`
above is **silently inert** — `DELETE FROM users` would leave orphaned photos and results, and
delete-account (**AC24**) would appear to succeed while leaking the user's entire history. The pragma
is therefore issued **on every connection** in `app/db/__init__.py`'s connection factory (it does not
persist in the file), and **AC24 asserts the cascade actually fires** rather than asserting the
pragma is written — the test is what proves the mechanism is live.

`result_json` stores the `AnalysisResult` as JSON text rather than shredded columns because it is an
opaque, self-contained aggregate always read whole and never queried into — the document-shaped
exception `ddia-patterns` explicitly allows inside a relational store.

### Per-field data classification + at-rest controls (`data-protection-conventions`)

The reset removed KMS. That does not remove the obligation to classify every stored field and name a
mechanism **or an honest waiver** — so, the full storage surface, with waivers stated as reasoning a
reader can check rather than a shrug:

| Field | Class | At-rest control |
|---|---|---|
| `users.uid` | personal (pseudonymous) | **waiver** — an emulator-issued opaque id for a fake local account; no email/name/PII stored beside it, so it links to a person only via an emulator on the same disk. |
| `users.created_at` / `last_seen_at` | non-sensitive | none required |
| `photos.display_filename` | personal | **waiver** — user-chosen filename, may embed a name (`brett-wedding.NEF`); a copy of a filename already on the same disk. |
| `photos.id` / `extension` / `byte_size` / `created_at` | non-sensitive | none required |
| `photos.owner_uid` | personal (pseudonymous) | **waiver** — as `users.uid`. |
| **the raw photo blob** (`var/photos/<uid>/<id>.<ext>`) | **sensitive** (may contain faces) | **waiver** — the reasoning below; this is the one that matters. |
| `results.result_json` | personal | **waiver** — Claude's letter, derived from numeric metrics; no image content. |
| `results.*` (ids, timestamps, tool_version, focal, light) | non-sensitive | none required |
| `claude_call_budget.*` | non-sensitive | none required — an aggregate day counter with **no user reference at all**. |

**`data_protection_waiver` (one reason, applied to every sensitive/personal row above): the app
stores copies of files that already sit unencrypted on the same local disk, in a gitignored directory
owned by the same OS user that runs the app. Encrypting them would require a key on that same disk —
which protects against no attacker in this threat model. A local key beside local ciphertext is
theater, and the operator explicitly required that anything retained be justified as useful.**

Two honest riders. **(1)** The pre-reset classification of photos as Art. 9 biometric data was not
wrong about the *data* — faces are expected — it was wrong about the *context*: there are no data
subjects but the operator, and no processing but on their own machine. **(2) Every waiver here is
void the instant this app is hosted.** If LightNotes ever serves a second real user, the prior plan's
design (Postgres + RLS, KMS envelope field-encryption for the blob and the letter, SSE underneath) is
what it needs, and that is not a small retrofit. Recorded so a future reader inherits the *reasoning*
rather than the conclusion.

**No credential is stored — anywhere.** No password (social OAuth only; the emulator holds the fake
account), no session (Firebase-managed; the token is never persisted), no API key (fetched from env
per call through the facade), no token. The taxonomy's *credential → slow KDF* row has **no fields to
apply to**, and the crypto facade is dropped in full. **AC30 asserts this structurally**: the schema
has no password/token/secret/key column and stores no email/name — cheap to test, and it keeps the
claim true as the schema grows.

### Blob storage — local filesystem

*What:* `var/photos/<owner_uid>/<photo_id>.<ext>`, gitignored. *Why filesystem over a SQLite BLOB
column:* RAW files here are 10–50 MB. SQLite's own guidance puts the crossover around 100 KB — below
it blobs-in-DB are faster; far above it they bloat the file, are read wholly into memory, and make
streaming worse than `FileResponse` off disk. At 50 MB we are ~500× past the crossover. *Why not S3:*
void. *Tradeoff accepted:* two stores means deletion must cascade across both explicitly — the one
real cost of this choice, handled below.

**Path construction is the path-traversal mitigation, by construction** (`app/services/blobs.py`):
every component is server-controlled — `owner_uid` from the **verified token**, `photo_id` a
**server-generated UUID4**, `<ext>` from `decode.py`'s existing allowlist. **The user's filename is
never a path component** — it lives in `photos.display_filename` as display metadata only. A filename
of `../../../../etc/passwd` cannot influence the path because the path never reads the filename.
**AC27**.

### Deletion cascade — exhaustive (since `data-lifecycle-conventions` was not invoked)

The storage surface is three places, so the cascade is enumerable in full:

| Target | Removed by | Notes |
|---|---|---|
| `results` rows | FK `ON DELETE CASCADE` from `photos` | requires `PRAGMA foreign_keys=ON` |
| `photos` rows | FK `ON DELETE CASCADE` from `users` | same |
| `users` row | explicit `DELETE` | the transaction root |
| blob files (`var/photos/<uid>/`) | explicit `shutil.rmtree` | **not** covered by any FK — which is why it is listed |
| the emulator's user record | `firebase_admin.auth.delete_user(uid)` | without it the fake account survives its own deletion |
| `claude_call_budget` | **nothing to do** | holds no user reference; stated so the omission is a decision |

**Order, and why: DB transaction first → blobs → the emulator user.** The failure modes are
asymmetric. Blobs-first means a mid-way failure leaves rows pointing at missing files — a broken UI
every later read hits. DB-first means a mid-way failure leaves orphaned *files* — invisible to the
user (their data is already unreachable), costing only disk. Crucially, **the blob directory path is
derivable from `uid` alone**, so an orphan is always recoverable: a retried delete removes
`var/photos/<uid>/` without needing the rows. That asymmetry is the whole argument. A `rmtree` or
`delete_user` failure after the commit logs at `error` and returns 500; the retry is idempotent.
**Delete-photo** follows the same rule with one wrinkle: its blob path needs the row's `extension`,
so the path is **captured before** the DB delete and unlinked after commit. An unlink failure there
leaves an orphan that is *not* path-derivable — logged at `error`, accepted (one stale local file).

---

## Backend

### `POST /analyze` — now authenticated and persistent

*Decision: `/analyze` requires auth; anonymous analysis is removed* (D6, which the reset does not
contradict). *Why:* every run is owned and stored, the Tier-2 per-user cap needs an identity to key
on, and a dual anonymous/authenticated path would double the persistence branches for no gain.
*Consequence, stated:* a stranger must run `make auth` and sign in to analyze anything — within the
operator's "one trivial local step" budget, and `/health` + the SPA shell still work without it.

Flow (extending the existing route, preserving its cheapest-rejects-first discipline):

1. `_reject_unknown_query_params(request)` — **existing**, unchanged.
2. `Depends(require_auth)` → `Claims` — **new**. 401 before any work.
3. `Depends(require_user_quota)` — **new**, Tier-2 per-uid, post-auth.
4. `_validate_shot_context(focal, light)` — **existing**, unchanged.
5. `read_upload_within_cap(file)` + `sanitize_filename(...)` — **existing**, unchanged.
6. `_resolve_api_key_or_fail_closed()` — **existing**, unchanged. Still before decode.
7. **New:** per-user photo-count check → 409 if at the cap.
8. `decode_image` → `compute_metrics` — **existing**, unchanged.
9. `generate_analysis(...)` — **existing**; the global daily cap now fires **inside** it.
10. **New:** persist — blob, then `photos` + `results` rows in one transaction.

**Persist order + fail-closed:** the blob is written first (temp file → `os.replace`, atomic), then
the rows commit. If the Claude call fails, step 10 never runs and **nothing is stored** — no orphan
blob, no half photo. If the row commit fails after the blob write, the blob is unlinked in the
exception path. **AC16** asserts both directions.

**Per-user photo cap — new, cheap, genuinely useful** (`LIGHTNOTES_MAX_PHOTOS_PER_USER`, default
**100**). *Why it exists:* the requirements' "<100 photos/user" budget had no teeth, and 50 MB ×
unbounded photos fills a local disk — the only unbounded-growth path this feature adds. *Why a hard
refusal (409 `photo_limit_reached`) over evicting the oldest:* silently deleting a user's photo to
make room for another is a data-loss behavior nobody asked for. The user deletes one and retries.
Bounds disk at ~5 GB/user. **AC22**.

### History, detail, image, re-run, delete

All in `app/routes/photos.py`, all `Depends(require_auth)`, all owner-scoped:

- **`GET /api/photos`** — the caller's photos, **keyset (cursor) paginated**:
  `WHERE owner_uid = ? AND (created_at, id) < (?, ?) ORDER BY created_at DESC, id DESC LIMIT ?`.
  *Why keyset over `OFFSET`:* offset re-scans skipped rows (O(n) deep pages) and can skip or
  duplicate rows when a row is inserted mid-pagination; keyset is O(page) and stable. It also
  **structurally guarantees** the "every listing SELECT carries a LIMIT" requirement — there is no
  code path that builds this query without one. The composite index serves it exactly. Cursor =
  base64url of `created_at|id`, validated by an anchored pattern before it reaches SQL. **AC17**.
  - *That "structurally guarantees" is now enforced, not asserted (**AC38**).* The audit correctly
    noted this was a bare proof-claim: only the behavioral AC17 tests exercised the one list
    endpoint, so nothing would catch a **second**, unbounded multi-row read added later. The
    enforcing rule is mechanical and stated here so it can be tested: **every `SELECT` in
    `app/services/photos.py` that can return more than one row carries a `LIMIT`; the only exemption
    is a primary-key equality read (`WHERE id = ?`), which returns at most one row by definition.**
    Two consequences worth naming: the per-photo results read (`WHERE photo_id = ?`) is *not*
    PK-scoped, so it carries an explicit **`LIMIT 2`** — which is also genuine defense-in-depth, since
    it keeps the read bounded even if the 2-version invariant (AC18) were ever broken by a bug. And
    the list function's `limit` parameter is **mandatory** (no default in the signature), so a caller
    physically cannot omit it; `PhotoListQuery` bounds it 1–50 at the boundary. *Severity honesty:*
    this stays a lower-stakes control than AC15's — worst case is an oversized page, not a spend or
    isolation breach — but it costs one test and makes the claim true by construction rather than by
    current headcount of queries.
- **`GET /api/photos/{photo_id}`** — one photo's metadata + its ≤2 result versions.
- **`GET /api/photos/{photo_id}/image`** — streams the file via `FileResponse` with
  **`Cache-Control: no-store`** (a shared browser cache shouldn't retain someone's photo — one of the
  few controls still meaningful locally). Ownership is checked against the row *before* the file is
  opened; the path is rebuilt from the row, never from input.
- **`POST /api/photos/{photo_id}/rerun`** — **synchronous**: read blob → `decode_image` →
  `compute_metrics` → `generate_analysis` (bounded at **30 s**, below the SDK's 60 s default) →
  persist a **new result version, evicting the oldest so at most 2 remain**.
  - *How the 2-version bound and preserve-on-failure coexist (salvaged from the prior plan — still
    correct):* the insert **and** the eviction happen in the **same transaction**, and that
    transaction is only opened **after** the Claude call returns successfully. A failed or timed-out
    call never opens it, so existing versions are preserved **inherently** rather than by a rollback
    path someone must remember to write. **AC18/AC19**.
  - *Failure behavior:* prior result untouched, safe envelope, retry allowed, nothing partial
    persisted. The re-run **still consumes daily budget** (attempts cost money — see *Spend control*).
- **`DELETE /api/photos/{photo_id}`** — product feature (see *Deletion cascade*). **AC23**.
- **`DELETE /api/account`** (`app/routes/account.py`) — product feature; typed confirmation body
  (`confirm: Literal["DELETE MY ACCOUNT"]`), full cascade. *Why no fresh-re-auth challenge* (the
  prior plan had one): re-auth defends against a stolen long-lived token — a threat needing a remote
  attacker with the operator's token, outside this model. The typed confirmation is the useful half
  (it defends against the realistic risk: a misclick). **AC24**.
- **`GET /api/account/export`** — **dropped.** It existed solely as a GDPR/CCPA data-subject right.
  With the compliance apparatus removed there is no obligation and no product reason to build an
  exfiltration primitive for a local single-user DB the operator can open with `sqlite3`.

**Cross-owner responses are 404, not 403.** A 403 confirms the id exists; 404 does not distinguish
"not yours" from "not real". Applied uniformly across detail/image/rerun/delete. **AC14**.

### Spend control — the operator's hard requirement

Three independent layers. **Every path that can trigger a paid Claude call is covered by all three.**

**Layer 1 — Tier-1 edge throttle (existing, extended).** `EdgeThrottleMiddleware` in
`app/middleware.py`, IP-keyed, pre-auth, 10 req/min. *The change it needs:* `THROTTLED_PATHS` is an
**exact-match frozenset**, and the re-run path is **parameterized** (`/api/photos/{id}/rerun`) — so
today's exact match would **silently never throttle it**. Matching becomes a small `_is_throttled(path)`
helper: exact `/analyze`, or regex `^/api/photos/[^/]+/rerun$`. Missing this is the whole bug class
the operator is guarding against, so it is called out rather than left as "extend the set".
*Enabling conditions (U-02):* `request.client.host` is trustworthy **only because there is no proxy
or load balancer** — a direct uvicorn process on loopback (already documented in `middleware.py`'s
own comment; still true). **`/health` stays exempt** — never in the throttled set, as
`api-edge-conventions` requires of probe paths. **AC6**.

**Layer 2 — Tier-2 per-user throttle (new).** *Why it must be a dependency, not middleware:* keying
on identity at a pre-auth hook is the defect `api-edge-conventions` names explicitly — the principal
doesn't exist yet, so the key silently degrades to IP. So `require_user_quota` is a **FastAPI
dependency declared after `require_auth`**, keyed on the authenticated `uid`. Reuses the existing
`_InProcessRateLimiter` class (a second instance) — justified by the same reasoning already recorded
for Tier-1: one process, no LB, so an in-process counter is not the "silently fails open behind a
load balancer" trap; it is exact. **AC7 is the discriminating test `api-edge-conventions` demands:
two principals on one IP get independent buckets; one principal across two IPs shares one bucket.**
If that test can't distinguish them, the limiter is mis-keyed.

**Layer 3 — the global daily cap (new). This is the bill-protection control.**

*What:* a hard ceiling on total Claude calls per UTC day, `LIGHTNOTES_DAILY_CLAUDE_CALL_CAP` (default
**50**), across all users and all paths.

*Where — the key design decision: **inside the single SDK chokepoint**.*
`app/services/anthropic_client.py:generate_recipe()` is already the **only** function touching the
Anthropic SDK (its docstring says so; it is the sole caller of `client.messages.parse`). The
reservation goes **there**, not in each route.

*Why over per-route checks:* the requirement is "**every** path that can trigger a paid Claude call
must be counted and capped" — a requirement about paths that **do not exist yet**. Per-route checks
satisfy it only until someone adds route #3 and forgets, and nothing would catch that. At the
chokepoint the property is **structural**: a paid call that bypasses the cap would have to bypass the
SDK facade — a visible, greppable, convention-violating diff. This is the M4″ lesson — *no stage owns
the undeclared* — applied at design time: put the control where it cannot be bypassed rather than
where it is convenient. `/analyze` and re-run are covered by construction, and so is path #3. **AC9**.

*And the chokepoint claim is itself enforced — **AC37**, the fix for the audit's first material flag.*
The paragraph above says a bypass "would have to bypass the SDK facade — a visible, greppable,
convention-violating diff." The audit's objection was exact and correct: **greppable by whom?**
`AC2` (the secrets facade is the sole key reader) and `AC15` (no unscoped photo accessor exists) both
make the identical "sole caller / does not exist" claim and **both back it with a tree-scan test**.
This one — protecting the operator's *hard bill-protection requirement* — had nothing. An unenforced
by-construction claim is exactly the "no stage owns the undeclared" bug class this design invokes to
justify itself, so leaving it as prose was self-refuting. **AC37 does the grepping, in CI, on every
run.** Its assertions, precisely:

1. **Sole importer.** AST-parse every `app/**/*.py`; collect `Import`/`ImportFrom` nodes whose
   **root module name is exactly `anthropic`** (`import anthropic`, `from anthropic import …`,
   `from anthropic.x import …`). The only file that may appear is
   `app/services/anthropic_client.py`. *Why AST and not a substring grep — a real trap:* a naive
   `grep -r anthropic app/` matches `from app.services import anthropic_client` in
   `app/services/recipe.py`, which is the **facade** import and entirely legitimate. Matching the
   import's *root module* distinguishes the third-party package (`anthropic`) from the local module
   (`app.services.anthropic_client`); a substring test would either false-positive on every honest
   caller or be loosened until it caught nothing.
2. **Sole call site.** Within `anthropic_client.py`, every `anthropic.Anthropic(...)` construction
   and every `client.messages.*` invocation is **lexically inside `generate_recipe`'s function body**
   (AST-walk the function node; assert no such node exists elsewhere in the module). This is what
   forbids a sibling `generate_something_else()` that shares the module but skips the reservation.
3. **Therefore** every paid call in the tree passes through the one function that holds the
   reservation — and AC8/AC10/AC11 test what that reservation *does* (429 at the cap, 503 on a
   budget-store error with no call made, durable, attempts-not-successes). AC37 supplies the
   universal quantifier those behavioral tests cannot: *for all paid paths*, including ones that do
   not exist yet.

*What AC37 does and does not buy, honestly:* it does not stop someone from `pip install`ing a second
LLM SDK, nor from calling the Anthropic REST API with raw `httpx`. It makes the **specific** bypass
this design is exposed to — "a future route imports the SDK and calls Claude directly" — a **failing
test in CI**, not a code review someone has to remember to do. That is the same bar AC2 and AC15
clear, and it is the bar the operator's requirement deserves.

*How the reservation is atomic (no TOCTOU):* check-and-increment in **one** statement —

```sql
INSERT INTO claude_call_budget(day, calls) VALUES (?, 1)
  ON CONFLICT(day) DO UPDATE SET calls = calls + 1
  WHERE calls < ?
RETURNING calls;
```

If the `WHERE` fails, no row is updated and `RETURNING` yields **nothing** → cap reached → raise
`ClaudeBudgetExceeded` → **429 `daily_cap_reached`**. There is no read-then-write window for two
concurrent requests to race through. (`RETURNING` requires SQLite ≥ 3.35 / 2021; Python 3.12 ships
well past it.)

*Fail closed — three ways, because each has its own failure mode:*
1. **Store unavailable/errors** → the request is **refused (503)** and **no Claude call is made**.
   The reservation is *before* the SDK call inside the facade, so a budget failure cannot fall
   through to a paid call. **AC10**.
2. **Malformed config** (`LIGHTNOTES_DAILY_CLAUDE_CALL_CAP=banana`) → log `error`, use the **default
   (50)**. It must **never** parse to "unlimited" — a typo in an env var must not remove the bill
   ceiling. **AC10**.
3. **Explicit `0`** → a legitimate kill switch: every paid call refused. **AC8**.

*Attempts, not successes — no refund on failure.* The counter increments **before** the call and is
**never decremented**, because (a) an attempt is what can incur cost (a call that fails during
response parsing was still billed), and (b) refunding on failure would let a reliably-failing loop
bypass the cap entirely. A failed re-run consumes budget — intended, and documented in the README so
it isn't a surprise. **AC11**.

*Durability.* The counter lives in SQLite, not process memory. *Why:* an in-process counter resets on
every restart, so a crash-loop (or an impatient Ctrl-C/rerun cycle) would reset the ceiling and the
day's spend could run past the cap arbitrarily. The DB makes the cap mean what it says across
restarts. **AC11**. *Interaction with AC1:* the budget table is only touched on the paid path, so a
missing DB still cannot affect `/health`.

*Placement relative to decode:* the reservation sits inside the SDK facade, i.e. **after** decode and
metrics. A rejected image therefore does **not** burn budget, while the reservation is still strictly
before the paid call. That is the right side of both trade-offs, and it falls out of the chokepoint
placement rather than needing its own rule.

### Validation contracts (every boundary input)

| Input (source) | Contract (type · bound · allowlist) | Sink it protects | Lives in |
|---|---|---|---|
| `POST /analyze` — `file` | multipart; ≤ **50 MB** streamed cap (unchanged — see **O3**); ≤ 100 M pixels (header-checked pre-decode); extension ∈ {nef,cr3,arw,dng,jpg,jpeg,png} | native decoder (rawpy/Pillow) + local blob write | `app/services/decode.py` (existing) |
| `POST /analyze` — `focal`, `light` | `Literal` enums (`FocalHint`/`LightHint`) | Claude prompt (prompt injection) | `app/schemas.py` (existing) |
| `POST /analyze` — filename | anchored allowlist `^[A-Za-z0-9._ \-]{1,120}$`, else fixed default | display echo + log line + `photos.display_filename` | `app/services/decode.py` (existing) |
| `POST /analyze` — query params | **NO-PARAMS**: any query param → 422 | — | `app/routes/analyze.py` (existing `_reject_unknown_query_params`) |
| all protected routes — `Authorization: Bearer <jwt>` | `firebase-admin` `verify_id_token`: `exp`/`iat`, **`aud` = `demo-lightnotes`**, **`iss` = `https://securetoken.google.com/demo-lightnotes`**; **signature skipped in emulator mode — so `aud`/`iss` ARE the boundary here, not a formality** (see *Auth* + STRIDE Spoofing) | every authorization decision | `app/auth/firebase.py` (new) — **AC12** tests wrong-`aud`, wrong-`iss`, expired, garbage, missing, **plus a correctly-scoped positive control** |
| `GET /api/photos` — `cursor` | `constr(pattern=r'^[A-Za-z0-9_=-]{1,256}$')`, base64url, decoded to `created_at\|id` and re-validated; `extra='forbid'` | keyset `WHERE` clause | `app/schemas.py` (`PhotoListQuery`, new) |
| `GET /api/photos` — `limit` | `conint(ge=1, le=50)`, default 20; **mandatory (no default) in the service signature** — AC38 | `LIMIT` clause / response size | `app/schemas.py` (`PhotoListQuery`) |
| `GET/DELETE /api/photos/{id}`, `/image`, `/rerun` — `photo_id` | Pydantic `UUID` path param (malformed → 422) | owner check + blob path component | `app/routes/photos.py` (new) |
| `GET /api/photos/{id}` + `/image` + `DELETE /api/photos/{id}` — query params | **NO-PARAMS**: unknown query params → 422 (`extra='forbid'` bound via `Query()`) | — | `app/routes/photos.py` |
| `POST /api/photos/{id}/rerun` — body | optional `{focal, light}` reusing the `Literal` enums; `extra='forbid'` | Claude prompt | `app/schemas.py` (`RerunRequest`, new) |
| `DELETE /api/account` — body | `confirm: Literal["DELETE MY ACCOUNT"]`; `extra='forbid'`; **NO query params** | the destructive cascade | `app/schemas.py` (`DeleteConfirm`, new) |
| `LIGHTNOTES_DAILY_CLAUDE_CALL_CAP` (env) | `int >= 0`; unparseable → **default 50**, never unlimited; `0` = refuse all | the bill | `app/services/budget.py` (new) |
| `LIGHTNOTES_MAX_PHOTOS_PER_USER` (env) | `int >= 1`; unparseable → default 100 | local disk | `app/services/photos.py` (new) |
| `LIGHTNOTES_DB_PATH` / `LIGHTNOTES_BLOB_DIR` (env) | path; defaults `var/lightnotes.db` / `var/photos`; resolved once at first use | filesystem | `app/db/__init__.py`, `app/services/blobs.py` |

**Param-less endpoints carry explicit NO-PARAMS rows** (the F4-01 escape shape: an endpoint that
declares nothing checks nothing, silently ignores `?owner_uid=X`, and no stage owns the gap). Every
`GET`/`DELETE` above has one. **AC28**.

**Input-surface rate-limit accounting** (the gap the prior audit material-flagged) lives in
`acceptance.md`'s *Input-surface controls* table: `/analyze` and `/rerun` carry all three layers;
the three authenticated own-data reads carry a reasoned `rate_limit_waiver`; **both destructive
writes (`DELETE /api/photos/{id}`, `DELETE /api/account`) carry Tier-2** — a destructive write is not
covered by a read-only waiver.

### DAST readiness (`dast-conventions`)

The feature serves an authenticated HTTP surface, so it must *arrive* ready — the prior audit
material-flagged the absence of these:

- **DAST-1 — served OpenAPI schema (AC31).** FastAPI already serves `/openapi.json` (`app/main.py`).
  Every new `/api/*` route is declared with typed Pydantic request/response models, so the generated
  schema matches the implemented routes with no hand-drift. An endpoint absent from the schema is one
  a fuzzer never visits.
- **DAST-2 — seeded non-production test user (AC32).** `scripts/seed_dev_user.py` creates a fake
  account in the **emulator** via its REST API (`accounts:signUp` against
  `FIREBASE_AUTH_EMULATOR_HOST`) and prints its uid + ID token. Emulator-only by construction — the
  `demo-` prefix forbids a real-project code path — and it hardcodes no credential.
- **DAST-3 — auth context (AC32).** There is no password login endpoint to POST (social OAuth only),
  so a scanner is handed a **pre-minted emulator ID token** from DAST-2 and sends
  `Authorization: Bearer <token>`. Recorded here so ZAP/Schemathesis auth is configurable without
  reverse-engineering. Layers 2–3 stay staging-gated and inert (there is no staging); this makes a
  **local** run possible at zero cost.

---

## Logging

Through the **existing** `app/logging/__init__.py` structlog facade — one logger, imported
everywhere, no second logger. Two changes and one field set.

**Change 1 — a value-shape scrubber for the Anthropic key (new, ~10 lines, directly serves the #1
risk).** The current `_redact` matches on **field name** (`anthropic_api_key`, `api_key`,
`authorization`, `token`, `secret`, …). That misses the realistic leak: a key **interpolated into a
message string** (`log.error(f"call failed with {key}")`) has no sensitive field name to match. So
`_redact` gains a second pass replacing any `sk-ant-[A-Za-z0-9_-]{20,}` substring **in rendered
values** with `[REDACTED]`. *Why this and not more:* cheap, defense-in-depth on the exact failure the
operator named, and it catches the case field-name redaction structurally cannot. **AC4 tests the
interpolated case specifically** — not just the well-behaved field case.

**Change 2 — Firebase ID tokens.** Already covered: `authorization` is in `_REDACTED_KEYS`. Bearer
tokens are never logged as their own field.

**Event set — concrete levels** (the prior audit flagged "the appropriate level" as too vague to
implement). All inherit `timestamp`/`level`/`service`/`request_id`/`trace_id` from the existing
facade + `RequestContextMiddleware`.

| Category (`logging-conventions`) | `operation` | Level | Fields beyond the standard set |
|---|---|---|---|
| Authentication | `auth.verify` (failure) | **warning** | `reason` (`expired`/`invalid`/`missing`/`wrong_audience`/`wrong_issuer`) — never the token |
| Authentication | `auth.signin` (first-seen user upsert) | **info** | `user_id` |
| Access control | `photo.access_denied` (cross-owner → 404) | **warning** | `user_id`, `photo_id` — an attack signal |
| CRUD | `photo.create` · `photo.read` · `photo.list` · `photo.delete` | **info** | `user_id`, `photo_id`, `outcome` |
| CRUD | `analysis.rerun` | **info** (`error` on failure) | `user_id`, `photo_id`, `outcome`, `duration_ms` |
| User security | `account.delete` | **info** | `user_id`, counts removed |
| Admin/system | `claude.budget.exceeded` | **warning** | `day`, `cap` — cost signal |
| Admin/system | `claude.budget.error` (fail-closed refusal) | **error** | `error_type` |
| Admin/system | `db.bootstrap` (schema applied) | **info** | `user_version` |
| (existing) | rate-limit 429 · validation failure | **warning** | unchanged |

**`user_id` is the Firebase `uid`** — `logging-conventions` requires it be hashed/opaque and never raw
email/PII. The `uid` **is** opaque (a random Firebase identifier), and this app never even holds an
email, so it satisfies the rule directly with no hashing step. Stated rather than assumed. **AC35**.

**Not built:** the append-only audit sink, immutable log groups, retention tiers, and CloudWatch
alarms from `logging-conventions`' AWS half — all presuppose cloud and a compliance regime, both of
which the reset removed. stdout only. Accepted risk (STRIDE Repudiation row).

---

## Frontend

**Design-source status: the new screens have NO design source.** `.pipeline/design-spec.md` covers
Feature 1's SCREEN-1/2/3 only, and explicitly records that the nav "Sign in" pill is *decorative, no
handlers* and that there is *no empty/returning-user, auth, or Sign in screen*. There is no
`.pipeline/design-approved` marker for any new bundle. Per the *Frontend design source* rule:
**replicate what exists, design freely what does not.** The existing SCREEN-1/2/3 port — including
the generative aperture-lens background, which the design-spec marks non-regressable — is **settled
and must not regress** (**AC36**). The four new screens are designed here from the established visual
language (warm paper `#f7f6f4`, ink `#1f1e1c`, Instrument Serif/Sans, ink pills, the letter card,
monospace meta) and **reuse existing components** (CMP-4 hero, CMP-8/15 buttons, CMP-12 vibe tabs,
CMP-13/14 letter card) rather than inventing new primitives. **Their visual design is flagged for the
human checkpoint (O4)** — designing freely is correct, but Brett should vouch for the look.

*Architecture decision — one new top-level `view`, not a router.* The SPA gains
`view: 'loading' | 'signin' | 'home' | 'history' | 'detail' | 'account'` **alongside** the existing
`stage: idle|analyzing|done|error` analyze machine. *Why not a router library:* the no-build
constraint (vendored UMD, no bundler) makes a router a fourth vendored script for six screens with no
deep-linking requirement; a `view` field in the existing `App` state matches how the app already
works. *Tradeoff accepted:* no URLs per screen, no back-button history — a fair trade for a local
single-page tool; a router is the answer if deep links are ever wanted.

- **SCREEN-A — Sign in.** Centered card in the existing shell: wordmark + serif headline + a single
  "Continue with Google" ink pill + a line explaining this is a local emulator. The **decorative
  "Sign in" pill at `app.js:1019` becomes functional.** Sign-in failure (emulator not running — the
  common case) reuses the existing inline error-box pattern with an honest message pointing at
  `make auth`.
- **SCREEN-B — Photo history** (the authenticated home): the caller's photos — filename, date,
  latest-result summary, thumbnail via the image endpoint. **"Load more"** drives the cursor. Empty
  state: "No photos yet — analyze your first RAW."
- **SCREEN-C — Photo detail / re-run:** the stored image + its ≤2 versions with a **latest/prior**
  switcher (reusing CMP-12 tabs + CMP-13 letter card) and a **"Re-run analysis"** button. In-flight
  re-run reuses the existing analyzing spinner; **re-run failure surfaces the error while the prior
  letter stays on screen** — preserve-on-failure made visible, which is the whole point of AC19.
- **SCREEN-D — Account:** delete-my-account (typed confirmation); delete-photo lives on SCREEN-C; an
  honest note about the daily Claude cap and where data lives (`var/`).
- **Nav:** authenticated links (History, Account, Sign out); the pill toggles Sign in ↔ Sign out.
- **Auth wiring:** vendored `firebase-app-compat.js` + `firebase-auth-compat.js` in
  `app/static/vendor/` with `.sha256` files — matching the existing vendored-React pattern exactly.
  `connectAuthEmulator(auth, 'http://127.0.0.1:9099')`. Every `fetch` to `/analyze` and `/api/*`
  attaches `Authorization: Bearer ${await user.getIdToken()}`.
- **Copy reversal (unavoidable):** `app.js:1190` currently promises *"No account, no upload."* — the
  exact opposite of this feature. Proposed: *"Straight off the card — NEF, CR3, ARW or DNG. Saved
  privately to your own history."* Exact wording flagged (**O5**); the old promise must not remain.

**CSP change (concrete, `app/middleware.py`).** The current policy is `connect-src 'self'`, which
would **block** the Firebase SDK's XHR to the emulator. It becomes
`connect-src 'self' http://127.0.0.1:9099 http://localhost:9099`. *Why both spellings:* the SDK
resolves the host as configured and browsers treat them as distinct origins. *Why no other
relaxation:* `script-src 'self'` still holds (Firebase is vendored, not CDN-loaded), and
`signInWithPopup` was chosen over `signInWithRedirect` specifically so no `frame-src` relaxation is
needed. Both added origins are loopback — nothing cloud-reachable enters the policy.

---

## Files affected

**Backend — data layer (new)**
- `app/db/__init__.py` — connection factory (**lazy**, `PRAGMA foreign_keys=ON` per connection, row
  factory) + `transaction()` + idempotent bootstrap on first use.
- `app/db/schema.sql` — the four tables + two indexes.
- `app/db/README.md` — directory doc (`doc-conventions`).

**Backend — services (new)**
- `app/services/photos.py` — the **only** SQL for `photos`/`results`; every accessor takes
  `owner_uid` first (the AC15 structural control); every multi-row `SELECT` carries a `LIMIT` (the
  AC38 structural control). Persist, list (keyset), detail, delete.
- `app/services/blobs.py` — local blob store; `blob_path()` builds paths from verified components only.
- `app/services/budget.py` — the daily cap: fail-closed config parse + the atomic reservation.
- `app/services/rerun.py` — re-run orchestration: 30 s timeout, 2-version bound, preserve-on-failure.

**Backend — auth (new)**
- `app/auth/__init__.py` — facade re-export.
- `app/auth/firebase.py` — the **only** `firebase_admin` importer; lazy init; normalized `Claims`;
  the one consumer of `FIREBASE_PROJECT_ID` (the value `aud`/`iss` are checked against).
- `app/auth/guards.py` — `require_auth`.
- `app/auth/README.md` — directory doc.

**Backend — routes (new)**
- `app/routes/photos.py` — `/api/photos` list/detail/image/rerun/delete.
- `app/routes/account.py` — `DELETE /api/account`.

**Backend — modified**
- `app/routes/analyze.py` — `require_auth` + `require_user_quota` + photo-count check + persist.
- `app/services/anthropic_client.py` — the **cap reservation at the chokepoint** + a `timeout` param.
  Stays the **sole** SDK importer and `generate_recipe` stays its **sole** call site (AC37).
- `app/middleware.py` — `_is_throttled()` pattern match (adds the re-run path); the Tier-2
  `require_user_quota` dependency + its limiter instance; the CSP `connect-src` change.
- `app/errors.py` — new domain errors → envelopes: `Unauthorized`→401, `NotFound`→404,
  `ClaudeBudgetExceeded`→429 `daily_cap_reached`, `BudgetUnavailable`→503, `PhotoLimitReached`→409,
  `RerunFailed`→502.
- `app/logging/__init__.py` — the `sk-ant-` value-shape scrubber.
- `app/schemas.py` — `PhotoListQuery`, `PhotoSummary`, `PhotoDetail`, `RerunRequest`, `DeleteConfirm`.
- `app/main.py` — register the two new routers (which also puts them in `/openapi.json`, AC31).
- `app/config/secrets.py` — **unchanged** (listed explicitly: the facade already does exactly what
  the hard requirement asks).
- `app/routes/health.py` — **unchanged** (listed explicitly: it must stay dependency-free, AC1).

**Frontend — modified/new**
- `app/static/app.js` — the `view` machine, SCREEN-A–D, nav, token attachment, copy reversal.
- `app/static/index.html` — vendored Firebase script tags in the helmet.
- `app/static/vendor/firebase-app-compat.js`, `firebase-auth-compat.js` (+ `.sha256` each) — new.

**Project**
- `firebase.json` — emulator config (auth on `127.0.0.1:9099`, UI off).
- `Makefile` — `make auth` (emulator, **pinned** via `FIREBASE_TOOLS_VERSION` — O2/AC33), `make run`,
  `make test`.
- `.env.example` — `ANTHROPIC_API_KEY=` placeholder + the emulator/cap vars, **no real values**.
- `.gitignore` — add `var/`. (`.env`, `*.db`, `*.sqlite*` are already ignored.)
- `pyproject.toml` — add **`firebase-admin==7.4.0`** (O1 resolved by plan-audit's registry lookup;
  7.5.0 is inside the 30-day cooldown — see *Stack notes*).
- `CLAUDE.md` — the Stack lines listed in *Stack notes*.
- `README.md` — clone-and-run, `make auth`, **bring your own Anthropic key**, the daily cap (and that
  failed calls consume it), "delete `var/` to reset", history is local and unencrypted.
- `scripts/seed_dev_user.py` — DAST-2 seed.

**Tests** — unit: `tests/test_budget.py` (incl. the **AC37 SDK-chokepoint tree-scan**),
`test_blobs.py`, `test_auth_guards.py`, `test_pagination.py` (incl. the **AC38 bounded-read scan**),
`test_version_bound.py`, `test_logging_redaction.py` (additions), `test_schemas.py` (additions),
`test_key_secrecy.py` (the key tree-scan assertions), `test_main.py` (additions: README + the
`firebase-tools` pin assertion).
Integration: `tests/integration/test_health_no_deps.py`, `test_auth_boundary.py` (incl. the **AC12
wrong-`aud`/wrong-`iss` cases + the positive control**), `test_owner_isolation.py`,
`test_persist_on_analyze.py`, `test_history.py`, `test_rerun.py`, `test_delete_cascade.py`,
`test_rate_limit_tier2.py`, `test_daily_cap.py`, `test_openapi_schema.py`.
Existing `tests/integration/test_analyze.py` — **modified** (`/analyze` now needs auth; uses the
dependency-override seam).

---

## Test strategy

**`integration-heavy`.** *Rationale:* this feature's load-bearing correctness lives at the route+DB
boundary, not in pure functions — owner isolation (which, with **no RLS to lean on**, is only real if
the route+query composition is right), the atomic daily-cap reservation under concurrency, the FK
cascade actually firing (`PRAGMA foreign_keys=ON` is a per-connection enabling condition a mock would
never catch), preserve-on-failure across a real transaction boundary, and `/health` booting with
nothing configured. SQLite makes real-datastore integration tests as cheap as unit tests (in-memory
or a tmp file — no container, no service), so there is no reason to mock the thing under test. Unit
tests still cover the genuinely pure logic: cursor encode/decode, 2-version eviction arithmetic,
budget config parsing, `blob_path()` construction, and the log scrubber. **A tier-priority bias, not
a relaxation of the ≥80% coverage gate.**

**Four structural (tree-scan) tests are first-class here, not lint.** AC2 (secrets facade is the
sole key reader), AC15 (no unscoped photo accessor exists), **AC37 (`generate_recipe` is the sole
Anthropic SDK caller)**, and **AC38 (no unbounded multi-row read)** assert properties over the
*shape of the tree*, which no behavioral test can express: they are the universal quantifiers —
"*no other module*…", "*no such function exists*" — behind claims this plan makes in prose. They are
cheap (AST walks over `app/**/*.py`, no I/O) and they are what turns "by construction" from a promise
into a gate.

**Test seams (so CI needs no emulator and no network — AC34):** `require_auth` is overridden via
`app.dependency_overrides` to inject fake `Claims`; `app/auth/firebase.py`'s SDK call is mocked at its
single boundary for token-validation unit tests; `generate_recipe` is stubbed everywhere except the
two tests asserting the cap wraps it; SQLite runs in-memory. **No test starts the emulator, and no
test makes a network call or a paid Claude call.**

**The AC12 auth-boundary seam specifically.** The `aud`/`iss` cases run against the **real**
`verify_id_token` (not the mock — mocking it would test the mock), and that works offline because
emulator mode validates claims **locally with no network call**: the tests hand it locally crafted
JWTs differing only in `aud` / `iss` / `exp` and assert 401, plus a correctly-scoped token asserting
200 as the positive control that keeps the rejections non-vacuous. This is fully inside AC34's
"emulator down, egress blocked" posture — the same property that makes the emulator cheap makes its
most important check cheaply testable.

---

## Open questions

Each carries a proposed answer; none blocks the build if the checkpoint endorses the proposal.
**O1 and O2 were resolved by plan-audit and are recorded closed** (kept visible, not deleted, so the
decision trail survives). **O3 and O6 remain open operator calls and are the two items that most need
an explicit nod at this checkpoint** — both reverse or reinterpret something previously written down.

- **O1 — `firebase-admin` pin. ✅ RESOLVED → `firebase-admin==7.4.0`.** The plan drafted `7.5.0` as
  the only version it could name under a no-network constraint and handed the call to plan-audit's
  registry lookup. That lookup (2026-07-16) returned: **7.5.0 released 2026-07-02 — 14 days old,
  inside the 30-day cooldown, do not pin**; **7.4.0 released 2026-04-09 — ~98 days old, current 7.x
  major, Python ≥3.9 (fine for 3.12)**. Pinned exactly as **`firebase-admin==7.4.0`** in
  `pyproject.toml`. *No checkpoint action needed — recorded for the trail.*
- **O2 — `firebase-tools` version. ✅ RESOLVED → pinned (mechanism + rule; literal resolved at build).**
  Floating `npx -y firebase-tools` makes "clone and run" non-reproducible over time. The Makefile now
  declares `FIREBASE_TOOLS_VERSION := <exact semver>` once and `make auth` invokes
  `firebase-tools@$(FIREBASE_TOOLS_VERSION)`. I do **not** name the literal: no verified registry
  snapshot for `firebase-tools` exists (the audit's lookup covered `firebase-admin` only), and
  inventing one is the exact failure O1 existed to avoid. Implementation resolves it at T3 —
  `npm view firebase-tools versions --json`, take the newest release **≥ 30 days old** — and commits
  the literal. **AC33 asserts the pin exists and is exact**, so the reproducibility property is
  enforced regardless of which version the lookup returns. *No checkpoint action needed.*
- **O3 — the 50 MB vs 10 MB upload cap. ⚠️ OPEN — OPERATOR CALL. I recommend REVERSING the pre-reset
  D5 decision.** D5 (2026-07-14) resolved to reduce `MAX_UPLOAD_BYTES` from 50 MB → 10 MB. The 10 MB
  figure came from the requirements' "small tier" budget for a **hosted, multi-tenant service** where
  every stored byte was an S3 bill and every upload came from an untrusted user — **a cost model that
  no longer exists**. Post-reset the operator analyzes **their own RAW files** on **their own disk**,
  and real RAW files routinely exceed 10 MB (a 45 MP NEF is ~50 MB). Applying D5 would **break the
  app's actual use case** to save local disk that the new per-user photo cap already bounds.
  **Proposed: keep the existing 50 MB cap — zero diff to `app/services/decode.py`.**
  **Checkpoint note (per plan-audit):** the *Validation contracts* table above already writes "50 MB
  (unchanged)" as settled, and `tasks.md` plans no diff to the cap — i.e. **the plan is built as if
  this is approved**. That is deliberate (it is the zero-diff option), but it reverses a previously
  *resolved* decision, so **Brett should explicitly nod or veto it here**. Vetoing it is a one-line
  change to `decode.py` plus the contracts row; nothing else in the plan depends on it.
- **O4 — visual design of SCREEN-A/B/C/D.** Proposed: as specified in *Frontend*, built from the
  existing design language and reusing CMP-4/8/12/13/14/15. There is no design source for these
  screens, so designing freely is correct — but Brett should vouch for the look before build. (If a
  design export appears, the design-spec stage should run and the frontend section be re-planned
  against it.)
- **O5 — copy for `app.js:1190`.** Proposed: *"Straight off the card — NEF, CR3, ARW or DNG. Saved
  privately to your own history."* The current *"No account, no upload"* is now false and cannot stay.
- **O6 — the re-run p95 < 5 s budget (AC21) is reinterpreted, deliberately. ⚠️ OPEN — OPERATOR CALL.**
  The requirements set p95 < 5 s / hard timeout 30 s for a synchronous re-run. The **hard timeout is
  enforceable and is enforced** (AC20). The **p95 is not honestly gate-able end-to-end**: a Claude
  Opus call dominates it and its latency is a third party's, not ours — an AC that fails when
  Anthropic is slow tests Anthropic, not LightNotes. **Proposed: AC21 measures the app-owned work
  only** (blob read → decode → metrics → persist, Claude stubbed) against p95 < 5 s on the bundled
  sample JPEG, with AC20's 30 s timeout covering the real end-to-end bound.
  **Checkpoint note (per plan-audit):** `acceptance.md`'s AC21 already encodes this reinterpretation
  as fact, so **Brett is being asked to ratify a redefinition of a written requirement**, not just to
  review an implementation detail. Stated plainly rather than buried: if the original end-to-end
  reading is wanted, AC21 becomes a flaky test whose failures are Anthropic's, and the honest
  alternative is to drop the p95 AC entirely and rely on AC20's timeout.

---

## Acceptance-criteria trace (CLAUDE.md "What done means" + the reset's explicit asks)

| Criterion (source) | Traced to |
|---|---|
| Smoke check passes | ✓ **AC1** + *Auth* (lazy init) + *Data* (lazy connect) — `/health` has no DB/key/emulator dependency; every `tasks.md` boundary is independently smoke-clean |
| Security report clean | ✓ *Threat Model* + *ASVS Compliance* — every credible threat carries a mechanism + file; the `input_surface` and `data_surface` reconciliations are pre-accounted (rate-limit table in `acceptance.md`, classification table above) |
| Tests pass at ≥ 80 % coverage | ✓ *Test strategy* (`integration-heavy`; seams named so CI needs no emulator/network) |
| Docs updated for touched directories | ✓ *Files affected* — `app/db/README.md`, `app/auth/README.md`, updates to `app/services/README.md`, `app/routes/README.md`, `app/static/README.md`, `README.md`, `CLAUDE.md` |
| PR description written | ✓ documentation stage (unchanged) |
| **Reset: no cloud / no paid infra / no `infra/`** | ✓ *Stack notes* (Cloud/IaC stays `none`; `iac-conventions` not invoked; no `infra/` in *Files affected*) |
| **Reset: local SQLite, file default, in-memory for tests** | ✓ *Data / migrations* — `var/lightnotes.db`, `:memory:` in tests, gitignored |
| **Reset: local blob storage, no KMS** | ✓ *Blob storage* + *classification table* (crypto facade dropped, waivers reasoned) |
| **Reset: Firebase emulator, zero cost, exact start steps** | ✓ *Auth* — `make auth`, `firebase.json`, `demo-` project id, the two env vars, **AC13** |
| **Reset: compliance apparatus removed** | ✓ *Scope reset* (enumerated) — nothing GDPR/DPIA/consent/purge/audit-retention is planned |
| **Reset: stranger can clone and run** | ✓ **AC33** + *Auth* + README in *Files affected* (incl. the pinned `firebase-tools` — O2) |
| **Reset: `/health` 200 with no deps** | ✓ **AC1** |
| **Hard req 1: key never committed/shared/logged/exposed to frontend** | ✓ **AC2, AC3, AC4, AC5** + STRIDE *Info Disclosure — Anthropic key* (three rows, five mechanisms) |
| **Hard req 2: hard rate limiting, per-user + global daily cap, fail closed, covers re-run** | ✓ **AC6–AC11** + **AC37** (the chokepoint claim, enforced) + *Spend control* + STRIDE *DoS — runaway Claude spend* |
| **Hard req 2 (cont.): "EVERY path that can trigger a paid call is counted and capped"** | ✓ **AC37** — the tree-scan that makes "every path, including future ones" a CI gate rather than a convention |
| Behavioral: accounts, history, view/re-run | ✓ *Backend* + *Frontend* (**AC12, AC16, AC17**) |
| Behavioral: 2-version bound | ✓ *Re-run* (**AC18**) |
| Behavioral: cursor pagination | ✓ *History* (**AC17** behavioral + **AC38** structural) |
| Behavioral: sync re-run, timeout 30 s / p95 < 5 s | ✓ *Re-run* (**AC20, AC21** — see **O6**) |
| Behavioral: owner-only isolation | ✓ *RLS discussion* (**AC14, AC15**) |
| Behavioral: delete photo / delete account | ✓ *Deletion cascade* (**AC23, AC24**) |
| **Auth boundary holds without signature verification** | ✓ *Auth → "What actually carries the auth boundary"* (**AC12**: wrong-`aud` + wrong-`iss` + expired + garbage + missing + positive control) + STRIDE *Spoofing* + ASVS waiver 9.2.1 |

`.pipeline/acceptance.md` holds all 38 criteria (`criteria_total: 38`, `delegated_criteria: []`).

---

## Threat Model

Scoped to **this feature** on **this deployment**: a single-user app on **localhost**, bound to
loopback, with a **public source repository**. That context sets the severities — and it is why the
highest-severity rows are not about the photos at all. The photos live on a disk an attacker would
already have to own; **the API key and the bill are the only assets that can be lost from outside the
machine.**

### Assets

- **The Anthropic API key** (env → `app/config/secrets.py`) — the one asset with real-world value.
  Its exposure paths are the **public repo**, **logs**, and the **browser**. *Highest severity.*
- **The Anthropic account balance** — spendable by anyone who can reach `/analyze` or re-run.
- **Stored raw photos** (`var/photos/`) — may contain faces; copies of files already on the disk.
- **Stored results** (`results.result_json`) — Claude's letters.
- **Firebase ID tokens** — bearer credentials in transit; **emulator-issued and unsigned**.
- **The identity mapping** (`users.uid` ↔ photos) — the isolation boundary being simulated.
- **The SQLite file** (`var/lightnotes.db`) — all metadata + the spend counter.

### Trust boundaries

1. **Browser ↔ FastAPI** (loopback HTTP) — every request crosses it; unauthenticated until `require_auth`.
2. **FastAPI ↔ Firebase Auth emulator** (loopback HTTP) — token verification.
3. **FastAPI ↔ Anthropic API** (TLS) — the only egress off the machine; **the only paid boundary**.
4. **FastAPI ↔ local disk** (SQLite file + blob dir) — same user, same machine.
5. **Repo ↔ the public internet** — a *build-time* boundary, and the one that matters most: anything
   committed is world-readable forever.

### STRIDE table

| Category | Asset / Boundary | Attack vector | Sev | Mitigation (with enabling conditions) | ASVS |
|---|---|---|---|---|---|
| **Info Disclosure** | **Anthropic key** / repo↔public | Key committed in source, `.env`, or a fixture and pushed to a public repo — permanent, world-readable, immediately abusable | **H** | **Five independent mechanisms.** (1) `get_secret("ANTHROPIC_API_KEY")` is the **sole reader** — `app/config/secrets.py` (unchanged); **AC2** asserts no other reader exists in `app/` by tree-scan. (2) `.env` gitignored (`.gitignore:151`, already present) + a committed `.env.example` with **placeholders only**. (3) Never a default/literal: the facade raises `SecretNotConfiguredError` rather than falling back. (4) `gitleaks` in CI over the tree. (5) The committed Firebase config is a `demo-*` placeholder, **not** a credential — so no real credential is normalized into the repo. **Enabling condition:** the key is supplied at **runtime** via process env, never a tracked file. **AC5**. | 13.1.x, 14.2.x |
| **Info Disclosure** | **Anthropic key** / app→logs | Key reaches a log line — as a **field** or **interpolated into a message string** — then pasted into a public issue/PR | **H** | **Two-layer redaction in `app/logging/__init__.py:_redact`.** (a) existing **field-name** matching (`anthropic_api_key`, `api_key`, `authorization`, `token`, `secret`, case-insensitive); (b) **new value-shape** scrubber replacing any `sk-ant-[A-Za-z0-9_-]{20,}` substring in rendered values. **Enabling condition (why (b) exists):** field-name redaction structurally cannot catch an interpolated value — there is no key name to match. **AC4** tests the **interpolated** case, not just the well-behaved field. | 16.3.x, 14.2.x |
| **Info Disclosure** | **Anthropic key** / app→browser | Key serialized into a response body/header, or referenced from the frontend bundle, and read via devtools | **H** | The Claude call is **backend-only**, made exclusively in `app/services/anthropic_client.py`; no response model in `app/schemas.py` has a key field; `app/static/**` never references it (**AC3**, tree-scan). **Enabling condition:** the frontend never calls Anthropic directly — the browser has no reason to hold a key, which is what makes this a grep-verifiable property rather than a judgment call. **AC37** independently pins the SDK to the backend facade, so no frontend-adjacent module can acquire a reason to hold one. | 14.2.x |
| **DoS (cost)** | **Account balance** / browser→`/analyze`, `/rerun` | An unbounded or looping caller drives paid Claude calls until the bill runs away — the operator's named #2 risk | **H** | **Three layers, all fail-closed.** (1) **Tier-1** IP throttle, 10/min, `app/middleware.py` — **`_is_throttled()` regex now also matches `^/api/photos/[^/]+/rerun$`** (the old exact-match frozenset would silently miss the parameterized re-run path). (2) **Tier-2** per-**uid** throttle, `app/middleware.py:require_user_quota`, a **dependency declared after `require_auth`** so the principal exists at key time. (3) **Global daily cap** — `app/services/budget.py`, reserved **inside `app/services/anthropic_client.py:generate_recipe()`**, the single SDK chokepoint. **Enabling conditions:** *(i)* `request.client.host` is trustworthy **only because there is no proxy/LB** (direct uvicorn on loopback) — behind an LB this must switch to validated `X-Forwarded-For`; *(ii)* **`/health` is exempt** from Tier-1 so the probe can't be drained; *(iii)* the cap is atomic — one `INSERT … ON CONFLICT DO UPDATE … WHERE calls < ? RETURNING`, **no read-then-write race**; *(iv)* **durable in SQLite**, so a restart/crash-loop can't reset the ceiling; *(v)* counts **attempts, never refunds**, so a failing loop can't bypass it; *(vi)* a **budget-store error refuses (503) before the SDK call**, and a **malformed cap config falls back to the default, never to unlimited**; *(vii)* **the chokepoint is the only SDK call site, and AC37 proves it** — without that, (3) covers only the paths that exist today. **AC6–AC11, AC37**. | 2.4.x, 4.x |
| **Elevation of Privilege** | **Account balance** / future code | A future paid code path is added that never calls the cap, silently uncapping the bill | **M** | **Structural *and enforced*, not procedural.** The counter lives at the **SDK chokepoint** (`generate_recipe`), already the only function touching `client.messages.parse`. A bypass would require bypassing the SDK facade itself — and **AC37 fails the build if anything does**: an AST tree-scan asserts (a) `app/services/anthropic_client.py` is the **only** file in `app/**` importing the `anthropic` package (root-module match, so the legitimate `from app.services import anthropic_client` facade import is not a false positive), and (b) every `anthropic.Anthropic(...)` / `client.messages.*` node in that file is **lexically inside `generate_recipe`**. The M4″ *"no stage owns the undeclared"* lesson applied at design time — **and then given an owner**, since an unenforced by-construction claim reproduces the very bug class it invokes. **AC9** additionally asserts re-run counts against the **same** counter as `/analyze`. *Residual, stated:* AC37 does not stop a second LLM SDK or a raw `httpx` call to Anthropic's REST API — it closes the specific, plausible bypass (a future route importing the SDK), which is the same bar AC2/AC15 clear. | 4.x, 15.x |
| **Spoofing** | **Identity** / browser→API | Forged, absent, expired, `alg:none`, or **foreign-project** token accepted → any user impersonated | **M** | `require_auth` (`app/auth/guards.py`) → `app/auth/firebase.py:verify_id_token()` → `firebase-admin` `auth.verify_id_token`, which checks `exp`/`iat`, **`aud` = `demo-lightnotes`**, and **`iss` = `https://securetoken.google.com/demo-lightnotes`**. **Enabling condition + accepted risk, stated plainly:** in emulator mode `firebase-admin` **skips signature verification by design** — so **`aud`/`iss` are what carry this boundary**, and they are what reject a token minted for/by anyone else (including a real, validly-signed token from someone else's Firebase project). They do **not** stop a *locally* minted token: anyone who can reach the emulator can mint a correct-`aud` token for any uid. **Against that attacker the mitigation is the loopback binding, not the token check** — the emulator is on **`127.0.0.1:9099`** (`firebase.json`) and uvicorn on loopback, neither reachable off-host. Two controls, two different attackers, neither substitutes for the other. **AC12** tests both rejection classes (wrong-`aud`, wrong-`iss`) **plus a correctly-scoped positive control** so the tests cannot pass vacuously. Hosting this without swapping the emulator for real Firebase would be an **immediate account-takeover hole**. | 9.2.3 (checked), 9.2.1 (**waived**), 6.x, 10.x |
| **Spoofing** | **Identity** / API | The app "fails open" when the emulator is down — e.g. a debug bypass that skips auth | **M** | **No bypass mode exists by design** — no `AUTH_MODE=off`, no `SKIP_AUTH`, no `if DEBUG`. Emulator down ⇒ `verify_id_token` raises ⇒ **401** on every protected route. **Enabling condition:** `/health` never calls auth (`app/routes/health.py`, unchanged), so fail-closed auth does **not** conflict with AC1's dependency-free probe — which is precisely why no bypass is needed. **AC12** (incl. a tree-scan for the absence of any bypass flag). | 6.x, 13.x |
| **Elevation of Privilege** | **Stored photos/results** / API→SQLite | IDOR — a caller passes another owner's `photo_id` and reads/re-runs/deletes it | **H** | Every function in `app/services/photos.py` takes **`owner_uid` as a mandatory first parameter** and emits `WHERE owner_uid = ?`; **the unscoped function does not exist** (no `get_photo(photo_id)`, no `list_all_photos()`). Cross-owner ⇒ **404, not 403** (a 403 confirms existence). **Enabling condition + honest gap:** **SQLite has no RLS** — no roles, no policies, no session vars — so unlike the Postgres design this is **application-enforced and does not survive an app bug**; it only makes the bug require a *new, greppable, unscoped function* rather than a forgotten `WHERE`. Single-user localhost is what makes that acceptable. **AC14** (behavioral) + **AC15** (structural, tree-scan). | 8.2.2 |
| **Tampering** | **SQLite** / API→DB | SQL injection via `cursor`, `photo_id`, or `display_filename` | **M** | **Parameterized `?` placeholders exclusively** in `app/services/photos.py` / `app/services/budget.py` — no f-string/`%`/`+` SQL anywhere. Defense in depth: `cursor` is `constr(pattern=r'^[A-Za-z0-9_=-]{1,256}$')` and `photo_id` is a Pydantic `UUID` (`app/schemas.py`), so a malicious value is rejected at the boundary before the query. **AC26**. | 1.2.4, 2.x |
| **Tampering** | **Local filesystem** / API→disk | Path traversal — a filename like `../../../../etc/passwd` escapes the blob dir on write or read | **M** | `app/services/blobs.py:blob_path()` builds the path from **server-controlled components only**: `owner_uid` (from the **verified token**), `photo_id` (**server-generated UUID4**), `<ext>` (from `decode.py`'s allowlist). **Enabling condition:** the **user's filename is never a path component** — it is stored in `photos.display_filename` as display metadata only, so traversal has no channel to reach the path. **AC27**. | 5.x, 2.x |
| **Tampering** | **Native decoder** / browser→`decode.py` | Decompression bomb / malformed image crashes or exhausts rawpy/LibRaw or Pillow | **M** | **Existing, unchanged:** `read_upload_within_cap()` (streamed byte cap, rejects before full buffering) + `_reject_if_over_pixel_cap()` (checked from **header metadata before** decode/demosaic) + `Image.MAX_IMAGE_PIXELS`. **Enabling condition:** both guards run **before** bytes reach a native decoder — after would be worthless. | 5.x |
| **Tampering** | **Claude prompt** / browser→Anthropic | Prompt injection via `focal`/`light`/filename steering the model | **L** | **Existing, unchanged:** `focal`/`light` are anchored `Literal` enums (`app/schemas.py`); the prompt carries **only server-computed numeric metrics + those enums**; the filename **never enters the prompt** (`app/services/recipe.py`'s stated invariant). Near-zero free-form surface. | 2.x |
| **Info Disclosure** | **Any** / API→browser | An error leaks a stack trace, exception type, SQL fragment, or filesystem path (e.g. a raw `sqlite3.OperationalError` or a `var/photos/...` path) | **M** | **Existing single envelope facade** (`app/errors.py:build_error_envelope`), extended with the new domain errors (`Unauthorized`/`NotFound`/`ClaudeBudgetExceeded`/`BudgetUnavailable`/`PhotoLimitReached`/`RerunFailed`). The catch-all `Exception` handler maps everything else to a fixed generic 500. **Enabling condition:** new services raise **domain errors**, never build responses — so no new path can bypass the envelope. **AC29**. | 16.5.1, 16.5.3 |
| **Info Disclosure** | **Stored photos** / disk | Photos + letters sit **unencrypted** on local disk | **L** *(H if hosted)* | **Accepted, not mitigated — with reasoning.** The files are copies of photos already unencrypted on the same disk, in a **gitignored** dir (`.gitignore: var/`), owned by the same OS user running the app. Encryption would need a key **on that same disk** — protecting against no attacker in this model. Partial mitigations that *are* useful: **data minimization** (only the opaque `uid` is stored — never email/name/photoURL; **AC30**) and `Cache-Control: no-store` on the image endpoint. **This waiver is void the moment the app is hosted** (→ KMS envelope encryption + Postgres RLS). | 14.x *(waived)* |
| **DoS** | **Local disk** / browser→disk | Unbounded stored photos fill the disk (50 MB × ∞) | **M** | **Per-user photo cap** — `LIGHTNOTES_MAX_PHOTOS_PER_USER` (default 100), checked in `app/services/photos.py` before persist ⇒ **409 `photo_limit_reached`**, a hard refusal, **not** silent eviction of the user's oldest photo. Bounds disk at ~5 GB/user; compounded by the daily cap, which bounds **new blobs/day**. **AC22**. | 15.x, 4.x |
| **DoS** | **Response size / DB** / browser→API | An unbounded multi-row read (a future listing query with no `LIMIT`) returns the caller's entire history in one response | **L** | **Bounded-read rule, enforced:** every `SELECT` in `app/services/photos.py` that can return >1 row carries a `LIMIT`; the sole exemption is a PK-equality read (`WHERE id = ?`, ≤1 row by definition). The keyset list takes a **mandatory** `limit` (no signature default) bounded 1–50 by `PhotoListQuery`; the per-photo results read carries `LIMIT 2`, which also keeps it bounded if the 2-version invariant were ever broken. **Enabling condition:** the rule is a tree-scan (**AC38**), not a convention — otherwise it holds only for the queries that exist today. *Low severity by honest accounting:* worst case is an oversized local response, not a spend or isolation breach. | 4.x, 15.x |
| **DoS** | **Request thread** / API→Anthropic | A synchronous re-run hangs on a slow Claude call, pinning the request | **M** | **30 s hard timeout** passed to `generate_recipe(timeout=…)` from `app/services/rerun.py` — below the SDK's existing 60 s default. Timeout ⇒ safe envelope, prior result intact, retry allowed. **AC20**. | 15.x |
| **Repudiation** | **All write paths** / API | No record of who deleted / re-ran / stored what | **L** | structlog events through the **single facade** with `user_id` (the opaque Firebase `uid`), `operation`, `outcome`, `request_id`, `trace_id` — the five `logging-conventions` categories at the levels named in *Logging* (**AC35**). **Accepted gap, stated:** there is **no append-only sink** — stdout only, and the operator can edit their own terminal history. `audit-trail-conventions` deliberately not invoked (no regulated records, no second party to be accountable to). | 16.2.x |
| **Tampering** | **Repo** / public→clone | A cloner is handed a `.env` or key by accident, or CI leaks one | **M** | `.env` gitignored; `.env.example` placeholders only; **README instructs bring-your-own-key**; `gitleaks` in CI; the Firebase web config is a documented `demo-*` non-credential. **AC5, AC33**. | 13.1.x |

**Cloud attack surface: N/A.** This change provisions **no** cloud resources and creates no `infra/`
directory, so the IAM / public-bucket / unencrypted-at-rest / security-group / CloudTrail rows of the
cloud trigger have no surface to apply to. A *deliberate architectural outcome* of the scope reset,
not an unexamined omission — and it is why the prior plan's entire cloud STRIDE block is gone.

### Accepted risks / out of scope

1. **Emulator tokens are unsigned** — anyone reaching `127.0.0.1:9099` can mint any uid, and `aud`/
   `iss` cannot stop a *locally* minted token (they stop *foreign* ones — see the Spoofing row).
   Accepted: loopback-bound, single-user, localhost. **Blocks hosting.**
2. **No RLS** — SQLite has none; isolation is application-enforced and does not survive an app bug.
   Accepted: single tenant, single user. **Blocks hosting.**
3. **Photos/letters unencrypted at rest** — reasoned above; a local key protects nothing.
4. **No append-only audit trail** — stdout logs only; no regulated records exist.
5. **No backups** — the DB is disposable by design; photos are copies of originals on the same disk.
6. **No TLS** — loopback HTTP. The `Strict-Transport-Security` header is retained but inert.
7. **A failed Claude call still consumes daily budget** — deliberate (refunds would let a failing loop
   bypass the cap); documented in the README.
8. **In-process rate-limit counters** — Tier-1 and Tier-2 reset on restart. Accepted because the
   **durable** control is the SQLite daily cap; the throttles are burst-shaping, not the bill ceiling.
9. **`firebase-admin`'s large transitive tree** widens the OSV/Trivy surface of a public repo for a
   localhost tool — accepted as the cost of an honest SDK path.
10. **AC37's residual:** the chokepoint tree-scan closes the plausible bypass (a future module
    importing the Anthropic SDK) but not an exotic one (a second LLM SDK, or raw `httpx` against
    Anthropic's REST API). Accepted — the same residual AC2 and AC15 carry.
11. **Out of scope entirely:** MFA (`require_mfa` unbuilt, claim retained), roles/admin
    (`require_role` unbuilt), photo sharing/ACLs, native mobile, billing, export-my-data, and every
    removed compliance control.

### ASVS Compliance

**Triggered chapters** (V1–V17; the rest are `n/a` for lack of surface):

| Chapter | Triggered by | Scope |
|---|---|---|
| **V1 Encoding & Sanitization** | SQL sinks, filename echo, log fields | L1+L2 — parameterized queries (1.2.4), anchored filename allowlist |
| **V2 Validation & Anti-automation** | every boundary input; the throttles + daily cap | L1+L2 — the contracts table; **2.4.x** is where the spend control lands |
| **V3 Web Frontend Security** | the served SPA | L1+L2 — CSP/headers (existing middleware, `connect-src` amended) |
| **V4 API** | the new `/api/*` surface | L1+L2 — typed schemas, envelope, rate limits, bounded reads (AC38) |
| **V5 File Handling** | image upload + local blob store | L1+L2 — byte/pixel caps, extension allowlist, server-built paths |
| **V6 Authentication** | Firebase sign-in | L1+L2 **delegated to the provider**; password items **waived** (no password path) |
| **V7 Session Management** | Firebase ID tokens | L1+L2 — provider-managed; **no app-issued session id** to rotate/fixate |
| **V8 Authorization** | owner isolation | L1+L2 — **8.2.2** (object-level authz) is the load-bearing one here |
| **V9 Self-contained Tokens** | ID-token verification | L1+L2 — **9.2.3** (`exp`/`aud`/`iss` via `firebase-admin`) is **the load-bearing item in this deployment** and is tested by AC12 in both directions; **9.2.1 (signature) waived in emulator mode** |
| **V10 OAuth/OIDC** | Google provider | L1+L2 — delegated to Firebase; emulator-simulated |
| **V13 Configuration** | secrets, env config, CSP | L1+L2 — the secrets facade, fail-closed config parse |
| **V14 Data Protection** | stored photos/results | L1+L2 — data minimization, `no-store`; **at-rest encryption waived** (reasoned) |
| **V15 Secure Coding** | resource exhaustion, timeouts | L1+L2 — photo cap, 30 s timeout, streamed reads, bounded reads |
| **V16 Logging & Error Handling** | the new event set + envelope | L1+L2 — one facade, redaction, no internals to client |
| **V11 Cryptography** | — | **n/a** — the app performs **no cryptographic operation**: no password hashing (provider), no field encryption (waived), no signing. Nothing to get wrong. |
| **V12 Secure Communication** | — | **waived** — loopback HTTP, no network transit. |
| **V17** | — | **n/a** |

**In-scope L3 items: none.** L3 targets regulated data, high monetary value, or breach-critical
systems. This is a single-user localhost simulation with no regulated data and no real data subjects
— the reset removed exactly that framing. L3 here would be ceremony.

**Waivers** (only recorded waivers are honored by the security agent):

| ASVS id | Reason |
|---|---|
| 9.2.1 (verify token signature) | **Emulator mode skips signature verification by design.** Two compensating controls, each covering a different attacker: **(a) `aud`/`iss` validation (9.2.3, NOT waived, tested by AC12 in both directions incl. a positive control)** rejects any token minted for/by another project or issuer — including validly-signed real ones; **(b) loopback binding** (`127.0.0.1:9099` + uvicorn on loopback) is what covers the locally-minted-token case that (a) cannot. Void if hosted — the same code verifies real RS256 tokens once pointed at a real project, at which point 9.2.1 is met rather than waived. |
| V6 password items (6.2.x breached-password, strength, rotation) | No password path exists — social OAuth only; the app never sees or stores a credential. |
| V12.x (TLS in transit) | Loopback HTTP only; no network transit. HSTS header retained but inert. |
| V14.x at-rest encryption (photos, letters, filenames) | Local disk, operator's own machine; a local key beside local ciphertext protects against no attacker in this model. Full reasoning in *Data / classification*. **Void if hosted.** |
| V11.x (crypto operations) | The app performs no cryptographic operation. No surface. |
| V7 session rotation/fixation | Provider-managed opaque ID token; no app-issued session identifier exists. |

### Threat-model diagram (Mermaid DFD)

```mermaid
flowchart TD
    subgraph public["Public internet (build-time boundary)"]
        REPO["GitHub — PUBLIC repo<br/>⚠ anything committed is forever"]
    end

    subgraph browser["Browser (untrusted input)"]
        USER["Photographer<br/>(the operator)"]
        SPA["LightNotes SPA<br/>app/static/app.js"]
    end

    subgraph localhost["localhost / loopback only — 127.0.0.1"]
        T1("Tier-1 IP throttle ⚠<br/>/analyze + /rerun regex<br/>/health EXEMPT")
        HDRS("Security headers + CSP")
        AUTH("require_auth → verify_id_token<br/>aud+iss checked ⚠ signature NOT<br/>app/auth/guards.py")
        T2("Tier-2 per-uid throttle<br/>post-auth dependency")
        HEALTH("GET /health ⭐<br/>NO deps — always 200")
        ANALYZE("POST /analyze<br/>persist-on-analyze")
        PHOTOS("GET/DELETE /api/photos*<br/>owner_uid mandatory ⚠ no RLS<br/>every multi-row SELECT has LIMIT")
        RERUN("POST /api/photos/id/rerun")
        CHOKE("generate_recipe ⚠ SOLE SDK CALLER<br/>tree-scan enforced AC37<br/>+ daily cap reservation")
        BUDGET("budget.reserve ⚠<br/>atomic · fail-closed")
        SECRETS("get_secret ⚠ SOLE KEY READER<br/>app/config/secrets.py")
        LOGS("structlog + _redact ⚠<br/>name + sk-ant value scrub")
        EMU[["Firebase Auth emulator<br/>127.0.0.1:9099 ⚠ unsigned tokens"]]
        DB[("SQLite var/lightnotes.db<br/>users · photos · results<br/>claude_call_budget")]
        BLOB[("var/photos/uid/id.ext<br/>⚠ plaintext (waived)")]
        ENV[["process env<br/>ANTHROPIC_API_KEY ⚠"]]
    end

    subgraph paid["The ONLY paid boundary (TLS egress)"]
        CLAUDE["Anthropic Claude API<br/>⚠ every call costs money"]
    end

    USER -->|"photo + focal/light"| SPA
    SPA -->|"Sign in (popup)"| EMU
    EMU -->|"unsigned ID token ⚠"| SPA
    SPA -->|"HTTP + Bearer token"| T1
    T1 --> HDRS
    HDRS --> HEALTH
    HDRS --> AUTH
    AUTH -->|"verify — emulator mode:<br/>NO signature check ⚠<br/>aud/iss carry the boundary"| EMU
    AUTH -->|"Claims{uid}"| T2
    T2 --> ANALYZE
    T2 --> PHOTOS
    T2 --> RERUN
    ANALYZE -->|"metrics only<br/>no bytes, no filename"| CHOKE
    RERUN -->|"timeout 30s"| CHOKE
    CHOKE -->|"reserve BEFORE the paid call"| BUDGET
    BUDGET -->|"atomic INSERT…WHERE calls<cap<br/>RETURNING"| DB
    BUDGET -.->|"cap hit → 429 · error → 503<br/>NO call is made ⚠"| CHOKE
    CHOKE -->|"api_key"| SECRETS
    SECRETS -->|"read once, never logged"| ENV
    CHOKE ==>|"PAID CALL ⚠"| CLAUDE
    CLAUDE ==>|"letter"| CHOKE
    ANALYZE -->|"blob write, server-built path"| BLOB
    ANALYZE -->|"rows: owner_uid = verified uid"| DB
    PHOTOS -->|"WHERE owner_uid = ? ⚠"| DB
    PHOTOS -->|"FileResponse no-store"| BLOB
    ANALYZE -.-> LOGS
    AUTH -.-> LOGS
    BUDGET -.-> LOGS
    ENV -.->|"⚠ MUST NEVER REACH"| REPO
    ENV -.->|"⚠ MUST NEVER REACH"| LOGS
    ENV -.->|"⚠ MUST NEVER REACH"| SPA

    classDef danger fill:#ffe0e0,stroke:#c00,stroke-width:2px
    classDef safe fill:#e0ffe0,stroke:#080,stroke-width:2px
    class REPO,CHOKE,CLAUDE,SECRETS,ENV,EMU,BUDGET danger
    class HEALTH safe
```

The three dotted `⚠ MUST NEVER REACH` edges draw the feature's top risk as **prohibitions**: the key
must never reach the repo, the logs, or the browser (AC2–AC5). The `==>` double edge is the only path
that spends money, and it is drawn passing **through** the chokepoint that holds the cap — a
single-call-site property that **AC37 enforces** rather than merely depicts.

### Copy-paste visualization prompt

```text
Render an OWASP Threat Dragon-style threat model diagram for the system described below.
This description is self-contained; no other context is available.

SYSTEM: "LightNotes" — a personal photography tool. A user uploads a RAW/JPEG photo; the backend
decodes it locally, computes numeric image metrics, sends ONLY those numbers to the Anthropic Claude
API, and returns a written "editing letter". Feature 2 adds user accounts and a private photo
history. CRITICAL CONTEXT: it runs on LOCALHOST ONLY, bound to the loopback interface, single-user,
with NO cloud infrastructure of any kind. Its SOURCE REPOSITORY IS PUBLIC on GitHub. The only thing
that costs money is the Anthropic API call.

TECH: Python 3.12 / FastAPI backend; static vendored-React frontend; SQLite (local file) for
metadata; local filesystem for photo blobs; Firebase Auth EMULATOR on 127.0.0.1:9099 for identity
(no real Firebase project — project id "demo-lightnotes"); structlog to stdout.

ASSETS:
- Anthropic API key (in process env, read via a single secrets facade) — HIGHEST VALUE. Exposure
  paths: the public repo, log output, the browser.
- Anthropic account balance — spendable by anyone who can reach the analyze or re-run endpoints.
- Stored raw photos (local dir var/photos/) — may contain human faces; plaintext.
- Stored analysis results (Claude's letters, in SQLite).
- Firebase ID tokens — bearer credentials, EMULATOR-ISSUED AND UNSIGNED.
- Identity mapping (Firebase uid -> photos) — the isolation boundary.
- SQLite file var/lightnotes.db — metadata + the daily spend counter.

TRUST BOUNDARIES:
1. Browser <-> FastAPI (loopback HTTP, unauthenticated until the require_auth guard)
2. FastAPI <-> Firebase Auth emulator (loopback HTTP; token verification)
3. FastAPI <-> Anthropic API (TLS; the ONLY egress off the machine; the ONLY paid boundary)
4. FastAPI <-> local disk (SQLite file + blob directory; same user, same machine)
5. Repository <-> the public internet (BUILD-TIME boundary: anything committed is world-readable
   forever) — the highest-consequence boundary in this model.

PROCESSES: edge middleware (Tier-1 IP throttle, security headers, CORS); require_auth guard; Tier-2
per-user throttle (post-auth); GET /health (NO dependencies, always 200); POST /analyze
(authenticated, persists); GET/DELETE /api/photos* (owner-scoped); POST /api/photos/{id}/rerun;
generate_recipe (the SINGLE Anthropic SDK chokepoint, which also holds the daily-cap reservation);
budget.reserve (atomic, fail-closed); get_secret (the SOLE reader of the API key); structlog
redaction.
DATA STORES: SQLite (users, photos, results, claude_call_budget); local blob dir; process env.
EXTERNAL ENTITIES: the photographer's browser; the Firebase Auth emulator; the Anthropic API; the
public GitHub repository.

STRIDE THREATS (category | asset/boundary | vector | severity | mitigation + concrete mechanism):

1. Information Disclosure | Anthropic key | repo<->public | Key committed in source/.env/fixture and
   pushed to a PUBLIC repo — permanent, world-readable, immediately abusable | HIGH | Five
   mechanisms: get_secret() in app/config/secrets.py is the sole reader (asserted by tree-scan);
   .env gitignored + .env.example placeholders only; the facade raises rather than defaulting;
   gitleaks in CI; the committed Firebase config is a "demo-*" placeholder, not a credential.
   Enabling condition: the key is supplied at RUNTIME via process env, never a tracked file.
2. Information Disclosure | Anthropic key | app->logs | Key reaches a log line as a field OR
   interpolated into a message string, then pasted into a public issue/PR | HIGH | Two-layer
   redaction in app/logging/__init__.py: (a) field-NAME matching (api_key, authorization, token,
   secret…); (b) NEW value-SHAPE scrubber replacing any sk-ant-[A-Za-z0-9_-]{20,} substring.
   Enabling condition: name-based redaction structurally cannot catch an interpolated value.
3. Information Disclosure | Anthropic key | app->browser | Key serialized into a response or
   referenced by the frontend bundle | HIGH | The Claude call is backend-only in
   app/services/anthropic_client.py; no response model has a key field; app/static/** never
   references it (tree-scan asserted).
4. Denial of Service (COST) | Anthropic balance | browser->/analyze,/rerun | A looping or unbounded
   caller drives paid Claude calls until the bill runs away | HIGH | Three fail-closed layers:
   Tier-1 IP throttle 10/min (regex now also matches the parameterized ^/api/photos/[^/]+/rerun$);
   Tier-2 per-uid throttle as a post-auth dependency; a global daily cap reserved INSIDE the single
   SDK chokepoint. Enabling conditions: the client IP is trustworthy only because there is no
   proxy/LB; /health is exempt from throttling; the cap is one atomic INSERT…ON CONFLICT DO
   UPDATE…WHERE calls<cap RETURNING (no read-then-write race); durable in SQLite so restarts can't
   reset it; counts attempts and never refunds; a budget-store error refuses (503) BEFORE any paid
   call; a malformed cap config falls back to the default, NEVER to unlimited; and the chokepoint is
   provably the only SDK call site (see threat 5) — without that, this layer covers only the paths
   that exist today.
5. Elevation of Privilege | Anthropic balance | future code | A new paid path is added that never
   calls the cap | MEDIUM | Structural AND ENFORCED: the counter lives at the SDK chokepoint
   (generate_recipe), the only function touching the Anthropic SDK. An AST tree-scan test asserts
   (a) app/services/anthropic_client.py is the ONLY file under app/** importing the `anthropic`
   package (matched by import ROOT MODULE, so the legitimate `from app.services import
   anthropic_client` facade import is not a false positive), and (b) every anthropic.Anthropic(...)
   construction and client.messages.* call in that file is lexically inside generate_recipe. So a
   bypass is a FAILING BUILD, not a code review someone must remember. Residual: it does not stop a
   second LLM SDK or a raw HTTP call to Anthropic's REST API.
6. Spoofing | identity | browser->API | A forged/absent/expired/alg:none/FOREIGN-PROJECT token
   impersonates any user | MEDIUM | require_auth -> firebase-admin verify_id_token, which checks
   exp/iat, aud == "demo-lightnotes", and iss == "https://securetoken.google.com/demo-lightnotes".
   ACCEPTED RISK + ENABLING CONDITION: emulator mode SKIPS SIGNATURE VERIFICATION by design, so
   aud/iss ARE what carry this boundary — they reject any token minted for or by another project or
   issuer (including a validly-signed real one), and are tested in both directions plus a
   correctly-scoped positive control so the tests cannot pass vacuously. They do NOT stop a LOCALLY
   minted token: anyone who can reach the emulator can mint a correct-aud token for any uid — against
   that attacker the mitigation is LOOPBACK BINDING (emulator + app on 127.0.0.1, unreachable
   off-host). Two controls, two attackers, neither substitutes for the other. Hosting this without
   real Firebase = immediate account takeover.
7. Spoofing | identity | API | The app fails OPEN when the emulator is down (a debug bypass) |
   MEDIUM | NO bypass mode exists by design (no AUTH_MODE=off/SKIP_AUTH/if DEBUG), asserted by a
   tree-scan. Emulator down => 401 on every protected route. Enabling condition: /health never calls
   auth, so fail-closed auth doesn't conflict with the dependency-free health probe.
8. Elevation of Privilege | stored photos/results | API->SQLite | IDOR: a caller passes another
   owner's photo_id to read/re-run/delete it | HIGH | Every function in app/services/photos.py takes
   owner_uid as a mandatory first parameter and emits WHERE owner_uid = ?; the unscoped function
   does not exist (tree-scan asserted). Cross-owner returns 404, not 403 (403 confirms existence).
   HONEST GAP: SQLite has NO row-level security, so this is application-enforced and does not survive
   an app bug.
9. Tampering | SQLite | API->DB | SQL injection via cursor / photo_id / filename | MEDIUM |
   Parameterized ? placeholders exclusively (no f-string/%/+ SQL); cursor is an anchored regex
   constr and photo_id is a Pydantic UUID — rejected at the boundary before the query.
10. Tampering | local filesystem | API->disk | Path traversal (../../etc/passwd) escapes the blob
    dir | MEDIUM | blob_path() builds paths from server-controlled components only: owner_uid from
    the verified token, photo_id a server-generated UUID4, extension from an allowlist. Enabling
    condition: the user's filename is NEVER a path component (stored as display metadata only).
11. Tampering | native decoder | browser->decoder | Decompression bomb / malformed image exhausts
    rawpy/LibRaw or Pillow | MEDIUM | A streamed byte cap + a header-metadata pixel cap enforced
    BEFORE bytes reach the native decoder; Image.MAX_IMAGE_PIXELS set globally.
12. Tampering | Claude prompt | browser->Anthropic | Prompt injection via focal/light/filename | LOW
    | focal/light are anchored Literal enums; the prompt carries only server-computed numeric
    metrics; the filename never enters the prompt.
13. Information Disclosure | any | API->browser | An error leaks a stack trace, exception type, SQL
    fragment, or filesystem path | MEDIUM | One centralized error-envelope facade
    (app/errors.py build_error_envelope) plus a catch-all mapping everything else to a generic 500.
    Enabling condition: services raise DOMAIN errors and never build responses.
14. Information Disclosure | stored photos | disk | Photos and letters sit unencrypted at rest | LOW
    (HIGH if ever hosted) | ACCEPTED, NOT MITIGATED, with reasoning: the files are copies of photos
    already unencrypted on the same disk, in a gitignored dir owned by the same OS user; encryption
    would require a key on that same disk, protecting against no attacker in this model. Useful
    partial mitigations: data minimization (only an opaque uid is stored — never email/name) and
    Cache-Control: no-store on the image endpoint.
15. Denial of Service | local disk | browser->disk | Unbounded stored photos fill the disk | MEDIUM |
    A per-user photo cap (default 100) => 409 hard refusal, never silent eviction; compounded by the
    daily cap bounding new blobs/day.
16. Denial of Service | response size / DB | browser->API | An unbounded multi-row read (a future
    listing query with no LIMIT) returns the caller's whole history at once | LOW | Bounded-read
    rule, tree-scan enforced: every SELECT in app/services/photos.py that can return more than one
    row carries a LIMIT; the only exemption is a primary-key equality read. The keyset list's limit
    parameter is mandatory (no signature default) and bounded 1-50 at the boundary; the per-photo
    results read carries LIMIT 2.
17. Denial of Service | request thread | API->Anthropic | A synchronous re-run hangs on a slow Claude
    call | MEDIUM | A 30s hard timeout passed to the SDK call, below its 60s default; timeout =>
    safe envelope, prior result preserved, retry allowed.
18. Repudiation | all write paths | API | No record of who deleted/re-ran/stored what | LOW |
    structlog events through one facade with an opaque uid, operation, outcome, request_id, trace_id.
    ACCEPTED GAP: no append-only sink — stdout only.
19. Tampering | repo | public->clone | A cloner is handed a key by accident, or CI leaks one |
    MEDIUM | .env gitignored; .env.example placeholders only; the README instructs
    bring-your-own-key; gitleaks in CI.

NOTE: there is NO cloud attack surface — this system provisions no cloud resources at all.

Render this as an OWASP Threat Dragon diagram. Output either (a) valid Threat Dragon JSON importable
at app.threatdragon.com, or (b) a labeled data flow diagram with trust boundaries if JSON is not
feasible. No additional context is available beyond what is in this prompt.
```

---

## Revision notes (post-audit, 2026-07-16)

Single revision pass against `.pipeline/plan-audit.md` (`revision_recommended: true`, 2 material + 5
advisory flags; audited `plan_sha256 702856e0…`). Both material flags addressed; all five advisories
folded in. **Scope unchanged** — no new features, no new architecture; every change either enforces a
claim the plan already made or closes a decision the plan already surfaced. Criteria count **36 → 38**.

### Material flag 1 — the daily-cap chokepoint was an unenforced by-construction claim

*The flag:* the plan asserted "no paid path bypasses the cap" as **structural** ("a bypass would
require bypassing the SDK facade — a greppable diff") while AC2 and AC15 back their *identical*
"sole reader / does not exist" claims with tree-scan tests. The operator's hard bill-protection
requirement had the weakest enforcement of the three. Correct, and self-refuting: the plan invokes
the M4″ "no stage owns the undeclared" lesson to justify the chokepoint, then left the chokepoint
itself undeclared.

*What changed:*
- **Added AC37** (`acceptance.md`, tagged **[CAP]**, mirroring AC2/AC15's tree-scan shape): an AST
  scan asserting (a) `app/services/anthropic_client.py` is the **only** file under `app/**` importing
  the `anthropic` package — matched by **import root module**, since a substring grep false-positives
  on the legitimate `from app.services import anthropic_client` facade import in
  `app/services/recipe.py`; and (b) every `anthropic.Anthropic(...)` construction and
  `client.messages.*` call in that file is **lexically inside `generate_recipe`** (forbidding a
  sibling function that shares the module but skips the reservation). Verified against the real tree
  before writing: `app/services/anthropic_client.py:7` is today the only `import anthropic`, and the
  SDK call at line 38 is inside `generate_recipe` — so AC37 is green on day one and the test's job is
  keeping it that way.
- **Wired into T2** (`tasks.md`) — the task that already wires the reservation into `generate_recipe`,
  so the claim and its enforcement land in the same segment. T2's AC list: `+AC37`; its test slice
  gains `tests/test_budget.py::test_anthropic_sdk_is_only_called_at_the_capped_chokepoint`.
- **plan.md** — *Spend control* gains a subsection deriving AC37's three assertions and stating its
  residual honestly (it does not stop a second LLM SDK or raw `httpx` to Anthropic's REST API — the
  same residual AC2/AC15 carry); the STRIDE **Elevation of Privilege / future code** row now reads
  "structural *and enforced*" and names AC37's mechanism; the **DoS (cost)** row gains enabling
  condition *(vii)*; the *Summary*, the trace table, the Mermaid `CHOKE` node, and prompt item 5 all
  updated. New accepted-risk item 10 records the residual.

### Material flag 2 — AC12 omitted the auth case that matters most

*The flag:* AC12 named missing/garbage/expired but **not** a wrong-`aud`/wrong-`iss` token — the case
that matters *because* the plan admits signature verification is skipped in emulator mode. Testing
builds the named cases, so the one check actually carrying the boundary was the one nothing tested.

*What changed:*
- **Extended AC12** (kept in place, no renumber): adds a **wrong-`aud`** token, a **wrong-`iss`**
  token, and — the detail that makes the other two mean something — a **correctly-scoped positive
  control**. Without it, a wrong-`aud` test can pass because the token was malformed for an unrelated
  reason, and would stay green with `aud` checking removed entirely. Named tests:
  `::test_wrong_audience_token_rejected_401`, `::test_wrong_issuer_token_rejected_401`,
  `::test_correctly_scoped_token_accepted`.
- **plan.md *Auth* gains a lead subsection — "What actually carries the auth boundary: `aud` + `iss`,
  not the signature"** — stating the exact expected values (`aud` = `demo-lightnotes`,
  `iss` = `https://securetoken.google.com/demo-lightnotes`), that `verify_id_token` validates claims
  **locally with no network call** so these tests run under AC34's emulator-down/egress-blocked
  posture, and the honest bound: `aud`/`iss` reject *foreign* tokens; only the **loopback binding**
  covers a *locally minted* one. Two controls, two attackers, neither substitutes for the other.
- Also updated: the *Validation contracts* Bearer row; the STRIDE **Spoofing** row (now cites 9.2.3
  as checked vs. 9.2.1 as waived); the ASVS **V9** row; the **9.2.1 waiver** (now names both
  compensating controls and what each covers); the `auth.verify` log `reason` enum
  (`+wrong_audience`, `+wrong_issuer`); *Test strategy* (the AC12 seam runs the **real**
  `verify_id_token`, not the mock — mocking it would test the mock); the trace table; prompt item 6.

### Advisory items folded in

- **`firebase-admin` pin → `7.4.0`, NOT 7.5.0 (O1 RESOLVED).** Per the audit's verified registry
  lookup (2026-07-16): 7.5.0 released 2026-07-02 = **14 days old, inside the 30-day cooldown — not
  pinned**; **7.4.0** released 2026-04-09 (~98 days, current 7.x major, Python ≥3.9 ✓ 3.12). Changed
  in *Stack notes* (the provenance paragraph rewritten — it no longer reads as an unresolved
  offline guess), *Files affected* (`pyproject.toml — firebase-admin==7.4.0`), *Open questions* (O1
  marked ✅ RESOLVED, kept for the trail), and `tasks.md` **T3**. The audit's older "prefer the mature
  6.x line" advisory is deliberately **not** followed: 7.4.0 is past cooldown *and* current-major, so
  it dominates a 6.x pin on both axes.
- **`firebase-tools` pinned (O2 RESOLVED).** `make auth` no longer floats: the Makefile declares
  `FIREBASE_TOOLS_VERSION` once and invokes `firebase-tools@$(FIREBASE_TOOLS_VERSION)`. I do **not**
  name the literal — there is no verified registry snapshot for `firebase-tools` (the audit's lookup
  covered `firebase-admin` only), and inventing one is precisely the failure O1 existed to avoid. So
  the plan pins the **mechanism + selection rule** (resolve at T3 via `npm view`, take the newest
  release ≥30 days old, commit the exact semver) and **AC33 asserts the pin exists and is exact** —
  a bare `firebase-tools` invocation with no `@version` fails the test. The invariant is enforced
  regardless of which literal the lookup returns.
- **Keyset "always has a LIMIT" → enforced (AC38).** Added the structural test the audit found
  missing, mirroring AC15. The testable rule: **every `SELECT` in `app/services/photos.py` that can
  return >1 row carries a `LIMIT`; sole exemption is a PK-equality read (`WHERE id = ?`).** Two
  consequences: the per-photo results read carries an explicit **`LIMIT 2`** (also defense-in-depth
  if AC18's version bound were ever broken), and the list function's `limit` is **mandatory** (no
  signature default). Wired into **T5**. A new **DoS / response-size** STRIDE row carries it at
  **Low** severity — matching the audit's own accounting that the worst case is an oversized page,
  not a spend or isolation breach.
- **O3 (50 MB cap) and O6 (p95 reinterpretation) — deliberately NOT changed, and NOT buried.** Both
  are soundly reasoned and already reflected in the plan/acceptance as built. Per the audit's point
  that each asks the human to ratify a *reversal* (O3 reverses resolved decision D5) or a
  *redefinition* (O6 rewrites a written requirement), both now carry a **⚠️ OPEN — OPERATOR CALL**
  marker and an explicit **Checkpoint note** naming what is being asked, that the plan is built as if
  approved, and what a veto costs (O3: a one-line `decode.py` change + the contracts row; O6: drop
  the p95 AC and rely on AC20's timeout). Surfaced for a nod, not silently settled.

### Artifact coherence

`plan.md`, `acceptance.md`, and `tasks.md` re-checked against each other after the edits:
**AC1–AC38** (`criteria_total: 38`, `delegated_criteria: []`, unchanged — every criterion still maps
to a named test, nothing delegated); the union of every task's *ACs advanced* still covers
**AC1–AC38** with no criterion unbuilt and no task advancing a nonexistent AC (AC37→T2, AC38→T5, and
the extended AC12 stays on T3); every new criterion is traced **both** directions (plan section →
AC, and AC → plan section + task); `tasks_total: 12` unchanged — the two new criteria attach to
existing tasks rather than adding segments, since both are tests over code those tasks already write.
