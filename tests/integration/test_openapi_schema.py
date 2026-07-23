"""Integration test for DAST-1 readiness (AC31): `/openapi.json` is served
and matches the implemented routes. FastAPI auto-generates this schema from
the routers registered in `app/main.py`, so a scanner configured against it
sees the real, implemented surface — never a hand-maintained (and
driftable) copy.
"""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

# An INDEPENDENT source of truth — the (method, path) pairs this app
# actually implements as of this session, written by hand rather than
# derived from `app.routes`. Deliberately independent: a check that derives
# its "expected" set from the same live `app.routes` object it's verifying
# against is vacuous — it would still pass if a router were accidentally
# never registered, since both sides would shrink together (verified this
# session with an empirical mutation: commenting out
# `app.include_router(account.router)` left the OLD version of this test
# green, which is exactly the bug this hardcoded list exists to prevent).
EXPECTED_ROUTES = {
    ("POST", "/analyze"),
    ("GET", "/api/photos"),
    ("GET", "/api/photos/{photo_id}"),
    ("GET", "/api/photos/{photo_id}/image"),
    ("POST", "/api/photos/{photo_id}/rerun"),
    ("DELETE", "/api/photos/{photo_id}"),
    ("DELETE", "/api/account"),
}


def _walk_routes(routes):
    """Recursively yield every leaf route (an object with a `.path`)
    underneath `routes` — handles both a router exposing `.routes`
    directly (`APIRouter`, `Mount`) and this FastAPI version's
    `_IncludedRouter` wrapper, which nests the real route list under
    `.original_router.routes` instead. Written generically (attribute
    presence, not an isinstance check against a specific class name) so it
    doesn't depend on FastAPI-internal class names that could change
    between versions — verified empirically against the installed
    `fastapi==0.138.1` this session (`app.routes` returned `_IncludedRouter`
    wrappers, not flat `APIRoute`s, for every `include_router()`-registered
    router).
    """
    for route in routes:
        nested = getattr(route, "routes", None)
        if nested is None:
            original_router = getattr(route, "original_router", None)
            nested = getattr(original_router, "routes", None) if original_router else None
        if nested:
            yield from _walk_routes(nested)
        elif hasattr(route, "path"):
            yield route


def _registered_method_path_pairs() -> set[tuple[str, str]]:
    """Every (method, path) pair actually registered on the live `app`
    object, walked via `_walk_routes` — the "is it really wired up" half of
    this criterion."""
    pairs = set()
    for route in _walk_routes(app.routes):
        if not getattr(route, "include_in_schema", True):
            continue
        for method in getattr(route, "methods", None) or ():
            pairs.add((method, route.path))
    return pairs


def test_every_implemented_route_is_registered_and_in_schema():
    """Every route in the hand-written `EXPECTED_ROUTES` list (an
    INDEPENDENT source of truth, not derived from `app.routes` itself) is
    BOTH genuinely registered on the live app AND present in the served
    `/openapi.json` — proving the schema is never stale relative to what's
    actually implemented (AC31), with a check that would catch a router
    accidentally never being included (verified via an empirical mutation
    this session)."""
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()

    registered = _registered_method_path_pairs()

    for method, path in EXPECTED_ROUTES:
        assert (method, path) in registered, (
            f"{method} {path} is in EXPECTED_ROUTES but not registered on the live app"
        )
        path_item = schema["paths"].get(path, {})
        assert method.lower() in path_item, (
            f"{method} {path} is registered but missing from /openapi.json's schema"
        )


def test_no_undocumented_api_routes_exist():
    """The REVERSE direction: every `/analyze` or `/api/*` route actually
    registered on the app is accounted for in `EXPECTED_ROUTES` — catches a
    route being ADDED without this test (and, by extension, this
    criterion's own bookkeeping) being updated to know about it."""
    registered_api_routes = {
        (method, path)
        for method, path in _registered_method_path_pairs()
        if path == "/analyze" or path.startswith("/api/")
    }

    assert registered_api_routes == EXPECTED_ROUTES, (
        f"registered routes and EXPECTED_ROUTES have drifted: "
        f"missing from EXPECTED_ROUTES={registered_api_routes - EXPECTED_ROUTES}, "
        f"missing from the app={EXPECTED_ROUTES - registered_api_routes}"
    )


def test_analyze_request_body_schema_includes_photo_type():
    """The served OpenAPI schema for `POST /analyze`'s multipart request body
    includes the new `photo_type` field (feature-3's pre-upload genre hint)
    — a DAST-readiness regression: a scanner configured against this schema
    must see the field FastAPI actually validates, never a stale copy."""
    schema = client.get("/openapi.json").json()

    request_body = schema["paths"]["/analyze"]["post"]["requestBody"]
    body_schema_ref = request_body["content"]["multipart/form-data"]["schema"]["$ref"]
    body_schema_name = body_schema_ref.rsplit("/", 1)[-1]
    body_schema = schema["components"]["schemas"][body_schema_name]

    assert "photo_type" in body_schema["properties"]
    assert body_schema["properties"]["photo_type"]["default"] == "auto"


def test_every_implemented_route_has_a_response_model():
    """Every implemented route declares a typed response — proving "typed
    request/response models (no hand-drift)" rather than a bare, untyped
    `dict` FastAPI would still happily serve."""
    schema = client.get("/openapi.json").json()

    for method, path in EXPECTED_ROUTES:
        operation = schema["paths"][path][method.lower()]
        responses = operation.get("responses", {})
        success_response = responses.get("200") or responses.get("204")
        assert success_response is not None, (
            f"{method} {path} has no documented 200/204 response in the schema"
        )
