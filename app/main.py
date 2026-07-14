"""FastAPI application entrypoint — ``app.main:app`` (the CI import target and
uvicorn target: ``uvicorn app.main:app --port 8000``).

Wires together the edge middleware stack (app/middleware.py), the error
envelope (app/errors.py), the two routes (app/routes/health.py,
app/routes/analyze.py), and the static SPA (app/static/, served at ``/``
and mounted under ``/static``). FastAPI auto-serves ``/openapi.json`` from
the registered routes (AC14 — DAST-1 served-schema readiness).
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.errors import register_error_handlers
from app.logging import get_logger
from app.middleware import register_middleware
from app.routes import analyze, health

log = get_logger()

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="LightNotes")

register_middleware(app)
register_error_handlers(app)

app.include_router(health.router)
app.include_router(analyze.router)

# Mounted after the API routes so /static/* asset requests never shadow
# them; T7 populates this directory with the real ported frontend
# (index.html, app.js, vendor/, samples/).
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def serve_index() -> HTMLResponse:
    """Serve the SPA shell from disk. T5 ships a placeholder
    app/static/index.html; T7 replaces it with the real ported design —
    this route's behavior (read-and-return the file) does not change."""
    return HTMLResponse((STATIC_DIR / "index.html").read_text())
