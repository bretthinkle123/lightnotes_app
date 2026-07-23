"""FastAPI application entrypoint — ``app.main:app`` (the CI import target and
uvicorn target: ``uvicorn app.main:app --port 8000``).

Wires together the edge middleware stack (app/middleware.py), the error
envelope (app/errors.py), the routes (app/routes/health.py,
app/routes/analyze.py, app/routes/photos.py, app/routes/account.py), and
the static SPA (app/static/, served at ``/`` and mounted under
``/static``). FastAPI auto-serves ``/openapi.json`` from the registered
routes (AC31 — DAST-1 served-schema readiness; every new ``/api/*`` route
below appears there automatically because it's registered here, not
hand-maintained).
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.errors import register_error_handlers
from app.logging import get_logger
from app.middleware import register_middleware
from app.routes import account, analyze, health, photos

log = get_logger()

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="LightNotes")

register_middleware(app)
register_error_handlers(app)

app.include_router(health.router)
app.include_router(analyze.router)
app.include_router(photos.router)
app.include_router(account.router)

# Mounted after the API routes so /static/* asset requests never shadow
# them. Serves the real ported design (index.html, app.js, vendor/) — the
# "Try a sample photo" capability (and its bundled samples/ directory) was
# removed entirely in feature-3 (operator O1): a user gets feedback by
# uploading their own photo, so /static/samples/* now 404s, which is the
# intended, tested outcome (AC6).
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def serve_index() -> HTMLResponse:
    """Serve the SPA shell from disk. The placeholder app/static/index.html
    still serves until the frontend task replaces it with the real ported
    design — this route's behavior (read-and-return the file) does not
    change either way."""
    return HTMLResponse((STATIC_DIR / "index.html").read_text())
