# Feature brief — deploy readiness

> **Line numbers in this brief are as of commit `1618183` (2026-07-23).** Locate every
> reference by its **symbol name** (function, constant, test name) rather than its line
> number — earlier runs in this sequence modify several of these files, so the numbers
> drift even though the symbols do not. If a symbol is genuinely gone, that is a signal
> the brief needs re-auditing, not a licence to guess.


Status: **not started** — a brief for a future pipeline run, not an approved plan.
Feed this to `requirements-elicitation` (required — item 4 is an unanswered
architecture question, not a task) then `planning`.

**Run this third**, and only when a deploy is actually intended. Nothing here
affects local use or a localhost demo. Both blocking items are recorded in
[docs/finding-ledger.md](../finding-ledger.md) as `accepted:deploy-precondition` —
they were deferred *on the explicit condition* that they land in any deploy PR.

Sequencing note: running this before
[analyzing-status-panel.md](analyzing-status-panel.md) and
[analysis-accuracy.md](analysis-accuracy.md) means re-verifying the threadpool work
against code those runs change (both touch the `/analyze` and re-run paths).

---

## Item 1 — CSP hardcodes dev emulator origins into the production header

**Blocking. Ledger: `accepted:deploy-precondition`.**

[`SECURITY_HEADERS`](../../app/middleware.py#L99-L138) is a module-level constant,
served identically in every environment. Two directives carry local dev origins
unconditionally — verified at
[middleware.py:118](../../app/middleware.py#L118) and
[middleware.py:132](../../app/middleware.py#L132):

```
frame-src   'self' http://127.0.0.1:9099 http://localhost:9099 https://apis.google.com
connect-src 'self' http://127.0.0.1:9099 http://localhost:9099
```

Those loopback origins exist for the Firebase Auth **emulator**. In a deployed
environment the emulator does not exist, so they are pure attack surface in the
policy that is supposed to be constraining the app — a plaintext-HTTP loopback
origin permitted to frame the page and receive XHR.

**Required:** build the CSP from environment configuration so emulator origins
appear only when the emulator is actually configured (the natural key is
`FIREBASE_AUTH_EMULATOR_HOST`, already the switch the backend uses to decide
whether to trust emulator tokens).

**Do not weaken the existing tests while doing it.** The original finding here was
that header tests *self-ratified* — they asserted the response equalled the
`SECURITY_HEADERS` constant, so any wrong constant passed. That was fixed with
literal, constant-independent assertions at
[test_health.py:126-163](../../tests/integration/test_health.py#L126-L163). Those
tests pin exact source sets for `script-src` and `frame-src` and **will fail** once
the header becomes env-dependent. They must be rewritten to assert the literal
expected set *per environment posture* — emulator-configured and not — never by
comparing to whatever the code just built.

**Acceptance criteria**

1. With `FIREBASE_AUTH_EMULATOR_HOST` unset, the served CSP contains no
   `127.0.0.1` or `localhost` origin in any directive.
2. With it set, the emulator origins appear in `frame-src` and `connect-src` and
   local sign-in still works end-to-end (`make e2e` plus a real browser sign-in).
3. Both postures are covered by literal, constant-independent assertions.
4. `https://apis.google.com` remains in `script-src`/`frame-src` in **both**
   postures — it is the gapi popup helper, not an emulator artifact, and removing
   it breaks sign-in everywhere.

---

## Item 2 — Blocking work runs on the event loop

**Blocking. Ledger: `accepted:deploy-precondition`.**

Verified: **zero** uses of `run_in_threadpool`, `asyncio.to_thread`, or any
thread-pool dispatch anywhere in `app/`. Every heavy route handler is `async def`,
so its synchronous work executes directly on the event loop:

| Handler | Blocking work |
| --- | --- |
| [`analyze`](../../app/routes/analyze.py#L134) | rawpy/LibRaw decode, numpy metrics, the Claude SDK call (up to 60 s) |
| [`rerun_photo`](../../app/routes/photos.py#L198) | blob read, decode, metrics, Claude call (up to 30 s) |
| [`delete_account`](../../app/routes/account.py#L29) | `shutil.rmtree` over the user's blob directory |
| [`get_photo_image`](../../app/routes/photos.py#L166) | blob file read (up to 50 MB) |
| [`list_photos`](../../app/routes/photos.py#L97) / [`get_photo_detail`](../../app/routes/photos.py#L134) | synchronous `sqlite3` |

Single-user localhost hides this completely: with one request in flight there is
nothing to starve. Deployed, **one re-run freezes the entire process for up to
30 seconds** — including `/health`, which means an orchestrator's liveness probe
fails and the container gets killed mid-analysis.

**Two approaches, and the choice matters:**

- **Convert the handlers to `def`.** FastAPI automatically runs sync path
  operations in a threadpool. Smallest diff, but it changes execution context for
  everything in the handler — **check the auth guards and DI dependencies first**
  (`require_auth`/`require_mfa` per `auth-patterns`); an async dependency on a sync
  handler behaves differently, and this app's guards are the security boundary.
- **Wrap the blocking sections in `run_in_threadpool`.** More surgical, keeps
  handlers async, but touches more lines and is easier to miss a spot in later.

Planning should pick one and apply it uniformly — a mix is how the next reader
gets it wrong.

**The ledger's linked finding applies here too:** the existing perf test measures
elapsed time, not loop starvation, which is why this escaped. A test that only
times a single request will pass on the broken version.

**Acceptance criteria**

1. No route handler performs rawpy decode, numpy metrics, an Anthropic SDK call,
   `rmtree`, blob file I/O, or `sqlite3` work directly on the event loop.
2. A concurrency test proves it: issue a slow request (stubbed Claude, ~2 s) and
   assert `GET /health` returns 200 in well under that while it is in flight. This
   test must **fail** against current `main` — if it passes before the fix, it is
   not testing loop starvation.
3. The chosen approach is applied uniformly across all six handlers, with the
   auth-guard interaction verified.

---

## Item 3 — CORS is misconfigured for this app's own API (conditional)

**Fires only if a separately-hosted frontend is introduced.** Ledger: `new
deterministic check`.

Verified at [middleware.py:176-177](../../app/middleware.py#L176-L177):

```python
"allow_methods": ["GET", "POST"],
"allow_headers": ["Content-Type"],
```

`ALLOWED_ORIGINS` defaults to empty ([middleware.py:166](../../app/middleware.py#L166)),
so CORS never engages today and this is latent. But the app has two `DELETE` routes
(`/api/photos/{id}`, `/api/account`) and **every** authenticated request sends
`Authorization: Bearer`. The moment a cross-origin frontend is configured,
preflight fails on every authenticated call and every delete.

**Required if and only if this run sets `ALLOWED_ORIGINS`:** add `DELETE` to
`allow_methods`, `Authorization` to `allow_headers`, and a test asserting both.
If the deploy keeps the frontend same-origin (the current architecture — the
backend serves `app/static/`), leave this alone and note in the PR that it stays
latent by design.

---

## Item 4 — Unanswered: what is being deployed to?

**Not a task. This is the question requirements elicitation must answer before
planning can scope items 1–2 properly.**

[CLAUDE.md](../../CLAUDE.md) currently declares: no cloud environment, no
container, no IaC, direct `uvicorn` process, SQLite on local disk, Firebase Auth
**emulator** with no billed project. None of that survives a real deploy:

- **Auth** — the emulator is not a production identity provider. A deploy needs a
  real Firebase project, which changes item 1's env-gating and introduces billing.
- **Data** — `var/lightnotes.db` and `var/photos/` are local disk. Any container
  or multi-instance deploy needs a persistence decision.
- **Packaging** — `containerization-conventions` and `delivery-conventions` apply
  the moment this ships an image; neither has been engaged.
- **Observability** — [CLAUDE.md:28](../../CLAUDE.md#L28) defers CloudWatch/X-Ray/
  Sentry explicitly "to a later deploy PR." This is that PR. `observability-conventions`
  applies.
- **Secrets** — `ANTHROPIC_API_KEY` is read from the environment via the secrets
  facade; `secrets-management` prescribes Secrets Manager/SSM for a deployed app.

Items 1 and 2 are worth doing regardless — they are correctness and hardening
fixes that make the app better even locally. **Item 4 may well be larger than the
other three combined**, and should be scoped honestly rather than discovered
mid-run.

---

## Optional: wire the E2E lane into CI

Not a deploy precondition, but adjacent and cheap. `make e2e` exists and passes;
[README.md:120](../../README.md#L120) and [CLAUDE.md:34](../../CLAUDE.md#L34) both
record that it is deliberately not in the merge gate. If deploying, the browser
lane guarding the sign-in flow is worth having in CI first. See `ci-conventions`.
