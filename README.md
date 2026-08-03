# LightNotes

LightNotes turns a photo into a friendly, Lightroom-ready editing recipe. Upload a
RAW (NEF/CR3/ARW/DNG) or JPEG/PNG photo, and the app computes four objective metrics
**locally** (exposure, contrast, white balance, sharpness), sends only those derived
numbers — plus your optional shot-detail hints (focal length, lighting direction,
and photo type) — never the image bytes — to Claude, and gets back a single
structured response containing **four "vibe" re-voicings** of the same analysis
(Natural, High contrast, Cinematic, Film · vintage), rendered as a letter from a
patient photography teacher. Picking a vibe tab just re-reads that one response — it
never re-runs metrics or re-calls the backend.

Before you upload, three optional pre-upload hints sit above the drop zone —
`[Type ▾] [Focal ▾] [Light ▾]`. `[Type ▾]` (portrait / scenic / landscape / auto)
tells Claude the genre of the shot; picking one only sets that hint locally and
closes the menu — it never starts an analysis or spends anything on its own. All
three hints are sent along with your actual upload once you drop or pick a file.

The single-page frontend is a build-free, vendored-React static bundle served
directly by the backend (no Node toolchain, no separate frontend deploy).

## Stack

- Language/runtime: Python 3.12
- Framework: FastAPI, served by uvicorn
- Frontend: build-free static bundle (`app/static/`) — plain `React.createElement`
  against vendored React/ReactDOM 18.3.1 UMD builds, no JSX/build step
- Image decode: Pillow (JPEG/PNG), rawpy/LibRaw (RAW)
- External integration: Anthropic Claude (`claude-sonnet-5`), one call per analysis
- No database, no auth, no cloud infrastructure — analysis is stateless (see
  `system_architecture.md`)

## Setup

Requires Python 3.12 (pinned — `rawpy`/`pillow`/`numpy` wheels target 3.12; see
`pyproject.toml`'s `requires-python`).

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Set the Anthropic API key (only `/analyze` needs it — `/health` works without it):

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

## Run locally

The whole clone-and-run path is **one extra step** beyond the app itself — starting the
local Firebase Auth emulator so sign-in and every protected route work:

```bash
# Terminal 1 — the local auth emulator (accounts + photos stay local, zero cost)
make auth

# Terminal 2 — the app
export FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099   # required: the backend only trusts emulator-issued tokens when this is set — without it every signed-in request 401s
.venv/bin/python -m uvicorn app.main:app --port 8000
```

(`make auth` pins an exact `firebase-tools` version — see `Makefile` — so this stays
reproducible for a stranger cloning the repo months from now, not whatever `npx` happens
to resolve on the day they run it.)

**Not *entirely* offline — one exception.** Your accounts and photos stay local (the
emulator holds accounts; photos and history live in `var/`, never uploaded anywhere). The
one thing that reaches the internet is the **sign-in popup**: `signInWithPopup` loads a
single Google helper script (`gapi`, from `https://apis.google.com`) to drive the popup, so
**sign-in itself needs an internet connection**. Nothing about your photos or analysis
leaves your device — only that one sign-in helper is fetched.

The app is served at `http://localhost:8000/` (the static UI) with the API at
`POST /analyze`, `GET/POST/DELETE /api/photos*`, `DELETE /api/account`, and `GET /health`.
`/health` is the smoke-check target and always returns `200 {"status":"ok"}` with
**nothing configured** — no `ANTHROPIC_API_KEY`, no emulator running, no `var/` directory
— only `/analyze` and the `/api/*` routes have real dependencies (a signed-in user via the
emulator, and `/analyze`/re-run additionally need the Claude key).

There is no bundled sample photo to try — drop or pick your own RAW/JPEG/PNG file to
see a real analysis (the "Try a sample photo" chooser from an earlier iteration was
removed; see *Scope & design decisions* below).

**Resetting your local data:** delete the `var/` directory (`rm -rf var/`) to wipe every
stored photo, result, and the daily-call counter — the app recreates it on next use. There
is no other reset mechanism (no migration tool; see *Scope & design decisions* below).

## Test

```bash
.venv/bin/python -m pytest --cov=app
```

CI (`.github/workflows/pipeline-ci.yml`) runs the identical `import app.main` +
`pytest --cov=app --cov-fail-under=80` command that gates merges.

### End-to-end (browser) tests

A real-browser (Playwright) lane covers the one class of defect the pytest suite
structurally cannot — a runtime handoff under real browser timing/animation load, not
just the shape of the code that's supposed to handle it. It stubs only the two things
outside this app's own control (the Firebase Auth SDK and the `/analyze` network call)
and drives the real, unmodified frontend against a real `uvicorn` process; it needs
neither the auth emulator nor a paid Claude key.

One-time setup:

```bash
npm install                        # installs the pinned @playwright/test 1.61.1
npx playwright install chromium    # downloads the Chromium browser binary
```

Then, any time:

```bash
make e2e
```

This lane is not yet wired into the CI merge gate (a deliberate, deferred follow-up —
running a real browser in CI needs Node + browser binaries in the runner); run it
locally before merging a frontend change that touches the analyze flow.

## Deploy

CI on merge — the post-merge workflows in `.github/workflows/` own the deploy path
(see the `ci-conventions` / `delivery-conventions` skills). There is no separate
build step for the frontend (it is static files served by the same FastAPI app) and
no infrastructure to provision for this feature (no `infra/`, no container image —
see `system_architecture.md` for what is and isn't in scope).

## Scope & design decisions (Feature 2 — accounts + photo history)

Feature 2 adds user accounts and per-user photo history **as a local simulation**. This is
a personal showcase project — it is **not shipped**, has no real users, and runs entirely
on localhost. Decisions recorded here so future revisits are cheap.

- **No cloud infrastructure, by design.** No AWS, no managed database, no object store, no
  IaC — **nothing here costs money to run.** The only paid dependency is the Anthropic
  Claude API call that produces the editing letter.
- **Datastore:** a simple local SQLite database (`var/lightnotes.db`) — disposable,
  gitignored, reset by deleting the file. In-memory mode is used for tests. **History is
  stored locally and unencrypted** — this is a personal, single-user local tool, not a
  service holding anyone else's data; no field-level encryption or at-rest KMS scheme is
  applied to photos or results.
- **Photo storage:** local filesystem (gitignored working directory, `var/photos/`), also
  unencrypted, reset the same way (delete `var/`).
- **Auth:** Firebase Auth **emulator**, run locally as part of the simulation — free, no
  billed Firebase project. Accounts (and their per-user isolation) are simulated locally,
  not operated as a real identity service. *One caveat on "offline":* the emulator itself
  and all account data are local, but the browser sign-in popup loads one Google helper
  script (`gapi` from `https://apis.google.com`), so the sign-in step needs internet — see
  *Run locally* above. The backend also requires `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099`
  to trust emulator-issued tokens.
- **Claude API key:** never committed, logged, or exposed to the browser — read only from
  the environment via `app/config/secrets.py`. **Clone this repo? Bring your own key.**
- **Cost controls:** Claude calls are rate limited per IP and per user, plus a hard
  configurable **daily cap** that fails closed — so the bill cannot run away. **A failed
  Claude call still consumes its share of the daily cap** (the reservation happens before
  the call is made, at the one SDK chokepoint, so a string of failures can't be used to
  bypass the limit by retrying past it).
- **Upload cap:** 50 MB, unchanged from Feature 1 — real RAW files routinely exceed 10 MB
  (a 45 MP NEF is ~50 MB), and the per-user photo cap already bounds local disk use (plan
  decision O3, 2026-07-16).
- **Not implemented, deliberately:** GDPR/CCPA compliance machinery, consent gating, audit
  retention policies, and scheduled data purges. Those exist to serve real data subjects;
  this simulation has none. _Future:_ they'd become real requirements only if this were
  ever shipped.

## Scope & design decisions (Feature 3 — photo-type hint + sample removal)

- **Deviation from the original design source (operator-directed).** The Claude Design
  export under `design/` originally had the sample-photo dropdown *trigger an analysis*
  on row-select. The operator directed two changes instead: (1) the pre-upload
  `[Type ▾]` hint is a separate pill next to `[Focal ▾] [Light ▾]` — picking a row only
  sets local state and never starts an analysis; (2) the "Try a sample photo" capability
  (the dropdown, the bundled sample assets, and the code that drove it) is **removed
  entirely** — a user gets feedback by uploading their own photo. See
  `CLAUDE.md`'s "Frontend design source" for the same note where the design source is
  cited, and `app/static/README.md` for the pill's implementation details.
- **`photo_type` is request-scoped, never stored.** The hint flows client → `/analyze` →
  the Claude prompt and is discarded — there is no new database column, and a re-run of
  a stored photo (which has no `photo_type` to recover) always uses `auto`.
- **Local upload/run path is unchanged.** This feature's scope is limited to the sample
  path and the completion handoff — dropping or picking your own RAW/JPEG/PNG file works
  exactly as it did before this feature (only the "try a sample" shortcut is gone).

## Contributing

- Keep the facade rule: `app/config/secrets.py::get_secret()` is the only reader of
  `ANTHROPIC_API_KEY`; `app/logging/__init__.py::get_logger()` is the only structlog
  configuration point; `app/errors.py` is the only place a response error envelope is
  built. New code should call through these, not route around them.
- Tests live under `tests/` (`tests/*.py` unit, `tests/integration/*.py` integration,
  `tests/property/*.py` Hypothesis property tests) — see `tests/README.md`.
- Design record (plan, acceptance criteria, security report, and — when present —
  the design spec) for each feature branch is retained under
  `docs/decisions/<branch>/` after the branch's security + testing gates go green.
