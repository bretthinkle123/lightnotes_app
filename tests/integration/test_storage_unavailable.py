"""Integration test for the DB-unavailable -> 503 mapping.

`app/db/__init__.py::DatabaseUnavailableError`'s own contract says callers
map it to a safe 503, but `app/errors.py` registered no handler for it (only
`app/services/budget.py` wrapped it into `BudgetUnavailable`). So a
DB-dependent route reached on an unwritable/unopenable `var/` fell through to
the catch-all and returned 500 'internal' instead of the documented 503.

This forces `get_connection()` to raise `DatabaseUnavailableError` on
`GET /api/photos` (through the same in-process seam the service imports it
by) and asserts the uniform 503 `storage_unavailable` envelope, over HTTP,
through the REAL middleware + error-handler stack.
"""

from fastapi.testclient import TestClient

from app.db import DatabaseUnavailableError
from app.main import app
from app.services import photos

client = TestClient(app)


def test_photos_list_returns_503_when_db_unavailable(monkeypatch):
    """A DB-dependent route whose `get_connection()` raises
    `DatabaseUnavailableError` returns the 503 `storage_unavailable`
    envelope, not a 500 — fail-closed with a safe, client-facing shape and
    no filesystem path leaked."""

    def _raise_db_unavailable(*args, **kwargs):
        raise DatabaseUnavailableError(
            "could not open the local database at 'var/lightnotes.db'"
        )

    # list_photos_for_owner calls get_connection() (imported into the photos
    # service namespace); patch it there so the route's own read path raises.
    monkeypatch.setattr(photos, "get_connection", _raise_db_unavailable)

    response = client.get("/api/photos")

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "storage_unavailable"
    assert "var/lightnotes.db" not in body["error"]["message"]
    assert body["error"]["requestId"]
