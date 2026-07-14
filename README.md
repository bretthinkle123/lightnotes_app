# LightNotes

LightNotes turns a photo into a friendly, Lightroom-ready editing recipe. Upload a
RAW (NEF/CR3/ARW/DNG) or JPEG/PNG photo, and the app computes four objective metrics
**locally** (exposure, contrast, white balance, sharpness), sends only those derived
numbers — never the image bytes — to Claude, and gets back a single structured
response containing **four "vibe" re-voicings** of the same analysis (Natural, High
contrast, Cinematic, Film · vintage), rendered as a letter from a patient photography
teacher. Picking a vibe tab just re-reads that one response — it never re-runs
metrics or re-calls the backend.

The single-page frontend is a build-free, vendored-React static bundle served
directly by the backend (no Node toolchain, no separate frontend deploy).

## Stack

- Language/runtime: Python 3.12
- Framework: FastAPI, served by uvicorn
- Frontend: build-free static bundle (`app/static/`) — plain `React.createElement`
  against vendored React/ReactDOM 18.3.1 UMD builds, no JSX/build step
- Image decode: Pillow (JPEG/PNG), rawpy/LibRaw (RAW)
- External integration: Anthropic Claude (`claude-opus-4-8`), one call per analysis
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

```bash
.venv/bin/python -m uvicorn app.main:app --port 8000
```

The app is served at `http://localhost:8000/` (the static UI) with the API at
`POST /analyze` and `GET /health`. `/health` is the smoke-check target and always
returns `200 {"status":"ok"}`, even with `ANTHROPIC_API_KEY` unset — only `/analyze`
needs the key (it fails closed with a `503` envelope if the key is missing).

Three synthetic sample photos are bundled at `app/static/samples/` (see
`app/static/README.md`) so the "Try a sample photo" flow works out of the box
without a real photo on hand.

## Test

```bash
.venv/bin/python -m pytest --cov=app
```

CI (`.github/workflows/pipeline-ci.yml`) runs the identical `import app.main` +
`pytest --cov=app --cov-fail-under=80` command that gates merges.

## Deploy

CI on merge — the post-merge workflows in `.github/workflows/` own the deploy path
(see the `ci-conventions` / `delivery-conventions` skills). There is no separate
build step for the frontend (it is static files served by the same FastAPI app) and
no infrastructure to provision for this feature (no `infra/`, no container image —
see `system_architecture.md` for what is and isn't in scope).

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
