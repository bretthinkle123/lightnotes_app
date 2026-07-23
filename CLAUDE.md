<!--
  TEMPLATE — copy this file to the ROOT of each test/real project as `CLAUDE.md`,
  then fill in every <placeholder>. Every pipeline agent reads CLAUDE.md first;
  without it they infer conventions (and the smoke check has nothing to probe).
  For a brand-new (greenfield) project, write a PROJECT.md spec instead/as well —
  planning reads PROJECT.md as the source of requirements when there's no code yet
  (bootstrap-project.sh writes a PROJECT.md stub, incl. a Design source line).

  FRONT-END FROM A DESIGN? If you have a Claude Design export, a Figma export, or
  reference screenshots, drop them in a `design/` folder at the repo root and add a
  `Design source:` line under ## Frontend design source below (or in PROJECT.md).
  That triggers the design-spec stage, which normalizes the design into a
  human-approved `.pipeline/design-spec.md` and makes planning REPLICATE it (as
  close to 1:1 as the platform allows) instead of designing the UI from scratch.
  No `design/` and no `Design source:` line ⇒ the stage is skipped entirely.
-->

# LightNotes

## Stack
- Cloud environment: none — direct process, no cloud infra in Feature 1 (see plan.md Infrastructure).
- Language/runtime: Python 3.12 backend / static JavaScript frontend (no Node build — vendored React UMD, see plan.md Frontend).
- Framework(s): FastAPI (backend); React 18.3.1 via vendored production UMD, authored in `React.createElement` (no JSX/build step) (frontend).
- Data stores: SQLite (stdlib `sqlite3`) — local file `var/lightnotes.db`, gitignored; `:memory:` in tests (Feature 2, see plan.md Data / migrations).
- Migration tool: none — idempotent `app/db/schema.sql` + `PRAGMA user_version` bootstrap on first use; no data store change reversibility is needed for a disposable, gitignored, single-user local file (see plan.md Stack notes).
- Cloud / IaC: none — app only (unchanged by Feature 2; provisions nothing).
- Auth provider: Firebase Auth via the local emulator (`auth-patterns` facade, `firebase-admin`); no billed project (`demo-lightnotes`) — see plan.md Auth.
- Observability: structlog → stdout only in Feature 1; CloudWatch/X-Ray/Sentry deferred to a later deploy PR.
- Packaging / runtime: direct process (`uvicorn app.main:app`) — no container; justified in plan.md Stack notes (single native dep `rawpy` ships manylinux wheels).

## How to run / build / test
- Start: `.venv/bin/python -m uvicorn app.main:app --port 8000` (smoke check expects HTTP 200 at `http://localhost:8000/health`)
- Test:  `.venv/bin/python -m pytest --cov=app`
- E2E (browser):  `npm install && npx playwright install chromium` (one-time), then `make e2e` — a Playwright lane (`@playwright/test`, exact-pinned `1.61.1`) that stubs only the Firebase Auth SDK + `/analyze` and drives the real frontend against a real `uvicorn` process; needs neither the auth emulator nor a paid Claude key. Not yet wired into the CI merge gate (deferred, opt-in follow-up).
- Migrate: none — idempotent `app/db/schema.sql` bootstrap runs on first use; delete `var/` to reset (see Stack: Migration tool).
- Deploy: CI on merge — post-merge workflows in `.github/workflows/`; see the ci-conventions + delivery-conventions skills.

## Frontend design source
- Design source: see `design/` (Claude Design export) — `design/README.md` + `design/Lightnotes App.dc.html` are the authoritative build spec/geometry; normalized into `.pipeline/design-spec.md` (approved).
- Target: web.
- Notes: the frontend replicates the design 1:1 (SCREEN-1/2/3, CMP-1…CMP-15, the non-regressable generative aperture-lens background); gaps the design leaves open (error/disabled/focus/reduced-motion states, real file-input wiring) are designed in plan.md Frontend "Open items". **feature-3 deviation (operator-directed, `.pipeline/interventions.md`):** the design's original sample-photo dropdown "triggers analysis on row-select" behavior is replaced by a separate, non-triggering `[Type ▾]` shot-detail pill, and the "Try a sample photo" capability (dropdown, code, bundled assets) is removed entirely — see the root `README.md`'s "Scope & design decisions (Feature 3...)" section.

## Conventions
- Backend package is `app/`; single-responsibility modules under `app/services/` (decode, metrics, recipe, anthropic_client), `app/routes/`, `app/config/` (secrets facade), `app/logging/` (structlog facade). Cross-cutting concerns (secrets, logging, errors) always go through their facade — never inline `os.environ` or ad-hoc loggers.
- Frontend is a build-free static bundle served from `app/static/` (`index.html` + `app.js`), no TypeScript/Node build.
- Test locations: `tests/` as `test_*.py` (unit) and `tests/integration/` as `test_*.py` (integration) — pytest, per `test-conventions`.

## What "done" means
- Smoke check passes, security report clean, tests pass at >= 80% coverage,
  docs updated for touched directories, PR description written.

<!--
  REMEMBER per project: the smoke-check.sh hook reads Start/health values above.
  Set them here, or export SMOKE_START_CMD / SMOKE_HEALTH_URL, or (frontend-only)
  swap in the build-check variant of smoke-check.sh from the spec.
-->
