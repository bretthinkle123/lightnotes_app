"""GET /health — the liveness probe / smoke-check target.

Key-independent by design: no secrets facade call, no Claude call, no
dependency on any other service — so it always answers 200, matching the
smoke-check contract even when ANTHROPIC_API_KEY is unset.
"""

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health() -> dict:
    """Always 200 — http://localhost:8000/health is the smoke-check target."""
    return {"status": "ok"}
