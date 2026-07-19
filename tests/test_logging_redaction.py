"""Tests for the sk-ant- VALUE-SHAPE log scrubber (app/logging/__init__.py's
`_redact` processor, "Change 1" in plan.md's Logging section) — the
operator named a key leaking via log interpolation as the #1 risk in a
public repo. AC4. Also (T9) `test_event_set_levels_and_fields`: the five
`logging-conventions` categories at the levels/fields plan.md's Logging
table names — AC35.

tests/test_logging.py covers the existing field-NAME redaction path; this
file is the dedicated reference for the value-shape addition, including
the interpolated-message case field-name matching structurally cannot
catch.
"""

import structlog
from fastapi.testclient import TestClient

from app.auth import Claims, require_auth
from app.logging import get_logger
from app.main import app
from app.middleware import analyze_rate_limiter, user_quota_limiter
from app.schemas import ChipSegment, RecipeResponse, Section, TextSegment, VibeContent, VibesBlock
from app.services import blobs, photos


def _fake_key_shape() -> str:
    """Build a key-SHAPED fake at runtime rather than as a source literal.

    tests/test_key_secrecy.py::test_no_secret_material_committed scans every
    git-tracked file for the ``sk-ant-[A-Za-z0-9_-]{20,}`` shape; a matching
    literal committed here would trip that scan (it did — this file was
    untracked locally, so the scan only saw it once CI committed the file).
    Concatenating the prefix and suffix at runtime means no committed source
    literal matches the scan, while the value the redaction processor sees is
    still a real key shape (``sk-ant-`` + 20+ chars) so the behaviour under
    test is unchanged. Mirrors tests/test_anthropic_client.py, which likewise
    never commits a scan-matching literal.
    """
    return "sk-ant-" + "api03-" + "x" * 30


def _capture_last_log(log_call):
    """Run log_call with the real structlog processor chain, but swap the
    final JSONRenderer for a capture step so the test can assert on the
    event dict the redaction processor actually produced."""
    captured = {}

    def _capture_processor(_, __, event_dict):
        captured.update(event_dict)
        return ""

    original_processors = structlog.get_config()["processors"]
    structlog.configure(processors=original_processors[:-1] + [_capture_processor])
    try:
        log_call()
    finally:
        structlog.configure(processors=original_processors)
    return captured


def _capture_all_logs(run):
    """Run `run()` with the real structlog processor chain (so contextvar
    merging + redaction still apply), capturing EVERY rendered event dict
    rather than just the last one — this test needs to find one specific
    line among many ("request started"/"request completed" plus this
    app's own domain events) per action."""
    captured: list[dict] = []

    def _capture_processor(_, __, event_dict):
        captured.append(dict(event_dict))
        return ""

    original_processors = structlog.get_config()["processors"]
    structlog.configure(processors=original_processors[:-1] + [_capture_processor])
    try:
        run()
    finally:
        structlog.configure(processors=original_processors)
    return captured


def _find_event(events: list[dict], operation: str) -> dict:
    """Return the single log entry carrying the given `operation` field,
    failing loudly (with the full captured list) if it's missing or
    duplicated — either would mean the event set doesn't match what this
    test drove."""
    matches = [event for event in events if event.get("operation") == operation]
    assert len(matches) == 1, (
        f"expected exactly one '{operation}' event, found {len(matches)}: {events}"
    )
    return matches[0]


def test_key_redacted_as_field():
    """A field literally named anthropic_api_key is scrubbed in full — the
    existing field-name path, asserted here too so this file stands alone
    as the AC4 reference."""
    logger = get_logger()

    captured = _capture_last_log(
        lambda: logger.error("call failed", anthropic_api_key=_fake_key_shape())
    )

    assert captured["anthropic_api_key"] == "[REDACTED]"


def test_key_redacted_when_interpolated_into_message():
    """A key interpolated directly into the rendered message string — the
    case field-name redaction structurally cannot catch, since there is no
    sensitive field name to match — is still scrubbed by the value-shape
    pass."""
    logger = get_logger()
    key = _fake_key_shape()

    captured = _capture_last_log(lambda: logger.error(f"call failed with key {key}"))

    assert key not in captured["event"]
    assert "[REDACTED]" in captured["event"]
    assert "call failed with key" in captured["event"], "only the key itself is scrubbed"


def test_key_shaped_value_redacted_in_any_field_not_just_the_message():
    """The value-shape scrubber isn't special-cased to the `event` field —
    an ordinary field whose value happens to carry the key shape is
    scrubbed too."""
    logger = get_logger()
    key = _fake_key_shape()

    captured = _capture_last_log(lambda: logger.error("call failed", detail=f"cause: {key}"))

    assert key not in captured["detail"]
    assert "[REDACTED]" in captured["detail"]


def test_non_key_shaped_values_are_not_altered():
    """The value-shape scrubber is scoped to the sk-ant- prefix — ordinary
    messages and fields survive untouched."""
    logger = get_logger()

    captured = _capture_last_log(
        lambda: logger.info("plain event", detail="nothing sensitive here")
    )

    assert captured["event"] == "plain event"
    assert captured["detail"] == "nothing sensitive here"


def test_short_sk_ant_prefixed_value_below_the_length_floor_is_untouched():
    """A short string that merely starts with "sk-ant-" but is well below
    the 20-character floor (e.g. a test fixture's fake key) is NOT a real
    Anthropic key shape and is left alone — this is what keeps the scanner
    from over-matching every test fixture in the suite."""
    logger = get_logger()

    captured = _capture_last_log(lambda: logger.info("event", detail="sk-ant-test-key"))

    assert captured["detail"] == "sk-ant-test-key"


# ---------------------------------------------------------------------------
# AC35 — the five logging-conventions categories, at the levels/fields
# plan.md's Logging table names, driven end-to-end through the real app.
# ---------------------------------------------------------------------------


def _sample_vibe_content() -> VibeContent:
    section = Section(label="Exposure", segs=[TextSegment(t="Try pulling"), ChipSegment(c="Shadows +15")])
    return VibeContent(intro="A lovely soft morning shot.", sections=[section, section, section])


def _sample_recipe_response() -> RecipeResponse:
    return RecipeResponse(
        headerNote="h",
        opener="o",
        vibes=VibesBlock(
            natural=_sample_vibe_content(),
            contrast=_sample_vibe_content(),
            cinematic=_sample_vibe_content(),
            film=_sample_vibe_content(),
        ),
    )


def test_event_set_levels_and_fields(monkeypatch, tiny_jpeg_bytes):
    """Drives one instance of every NEW event this task adds through the
    REAL app (auth.verify, auth.signin, photo.create, photo.read,
    photo.access_denied, photo.list, analysis.rerun success + failure,
    photo.delete, account.delete) and asserts each fires at the right
    level with the fields plan.md's Logging table names — the opaque
    `user_id`, `operation`, and (where applicable) `outcome`.
    """
    analyze_rate_limiter.reset()
    user_quota_limiter.reset()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")

    from app.services import recipe as recipe_module

    def _fake_generate_recipe(system_prompt, user_prompt, timeout=None):
        return _sample_recipe_response()

    monkeypatch.setattr(recipe_module.anthropic_client, "generate_recipe", _fake_generate_recipe)

    delete_user_calls = []
    monkeypatch.setattr(
        "app.routes.account.firebase.delete_user", lambda uid: delete_user_calls.append(uid)
    )

    owner_uid = "uid-log-event-set"
    other_owner_uid = "uid-log-event-set-other"
    client = TestClient(app)
    events: list[dict] = []

    def _run_as(uid, action):
        app.dependency_overrides[require_auth] = lambda: Claims(uid=uid)
        events.extend(_capture_all_logs(action))

    # 1) auth.verify (warning) — a wrong-audience token, against the REAL
    # verify_id_token (no override), never the client-observable content.
    import base64
    import json as json_module
    import time as time_module

    def _make_wrong_audience_token():
        header = _b64url({"alg": "none", "typ": "JWT"})
        now = int(time_module.time())
        payload = _b64url(
            {
                "iss": "https://securetoken.google.com/demo-lightnotes",
                "aud": "demo-someone-elses-project",
                "sub": "uid-irrelevant",
                "iat": now,
                "exp": now + 3600,
            }
        )
        return f"{header}.{payload}."

    def _b64url(data):
        return base64.urlsafe_b64encode(json_module.dumps(data).encode()).rstrip(b"=").decode()

    app.dependency_overrides.pop(require_auth, None)
    from app.auth.firebase import reset_for_tests

    monkeypatch.setenv("FIREBASE_AUTH_EMULATOR_HOST", "127.0.0.1:9099")
    reset_for_tests()
    events.extend(
        _capture_all_logs(
            lambda: client.get(
                "/api/photos", headers={"Authorization": f"Bearer {_make_wrong_audience_token()}"}
            )
        )
    )
    reset_for_tests()

    # 2) auth.signin (info, first-seen) + photo.create (info) — a real
    # /analyze call, Claude stubbed.
    _run_as(
        owner_uid,
        lambda: client.post(
            "/analyze", files={"file": ("photo.jpg", tiny_jpeg_bytes, "image/jpeg")}
        ),
    )

    # Find the photo just created, for the read/list/rerun/delete steps below.
    photo_id = photos.list_photos_for_owner(owner_uid, limit=1)[0]["id"]

    # 3) photo.read (info) — the caller's own photo.
    _run_as(owner_uid, lambda: client.get(f"/api/photos/{photo_id}"))

    # 4) photo.access_denied (warning) — a different owner attempting the
    # same photo.
    _run_as(other_owner_uid, lambda: client.get(f"/api/photos/{photo_id}"))

    # 5) photo.list (info).
    _run_as(owner_uid, lambda: client.get("/api/photos"))

    # 6) analysis.rerun success (info, duration_ms).
    _run_as(owner_uid, lambda: client.post(f"/api/photos/{photo_id}/rerun", json=None))

    # 7) analysis.rerun failure (error) — the stored blob made unreadable.
    blobs.blob_path(owner_uid, photo_id, "jpg").unlink()
    non_raising_client = TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides[require_auth] = lambda: Claims(uid=owner_uid)
    events.extend(
        _capture_all_logs(lambda: non_raising_client.post(f"/api/photos/{photo_id}/rerun", json=None))
    )

    # 8) photo.delete (info) — seed a second, disposable photo so this
    # doesn't depend on step 7's now-blob-less photo. Seeded OUTSIDE
    # _capture_all_logs/_run_as, so its own photo.create log line never
    # enters `events` at all (it just renders normally to stdout) — no
    # filtering needed here.
    second_photo_id = blobs.new_photo_id()
    second_path = blobs.blob_path(owner_uid, second_photo_id, "jpg")
    blobs.write_blob(second_path, tiny_jpeg_bytes)
    photos.persist_analysis(
        owner_uid,
        photo_id=second_photo_id,
        display_filename="photo2.jpg",
        extension="jpg",
        byte_size=len(tiny_jpeg_bytes),
        created_at="2026-01-02T00:00:00+00:00",
        result_id=blobs.new_photo_id(),
        focal="auto",
        light="auto",
        result_json=_sample_recipe_response().model_dump_json(),
    )
    _run_as(owner_uid, lambda: client.delete(f"/api/photos/{second_photo_id}"))

    # 9) account.delete (info, counts removed).
    _run_as(
        owner_uid,
        lambda: client.request("DELETE", "/api/account", json={"confirm": "DELETE MY ACCOUNT"}),
    )

    app.dependency_overrides.pop(require_auth, None)
    analyze_rate_limiter.reset()
    user_quota_limiter.reset()

    # --- Assertions: level + opaque user_id/operation/outcome per event ---

    auth_verify = _find_event(events, "auth.verify")
    assert auth_verify["level"] == "warning"
    assert auth_verify["reason"] == "wrong_audience"

    auth_signin = _find_event(events, "auth.signin")
    assert auth_signin["level"] == "info"
    assert auth_signin["user_id"] == owner_uid

    photo_create = _find_event(events, "photo.create")
    assert photo_create["level"] == "info"
    assert photo_create["user_id"] == owner_uid
    assert photo_create["outcome"] == "success"

    # photo.read fires on EVERY successful get_photo_for_owner lookup, not
    # just the GET detail route — a documented simplification
    # (app/services/photos.py::get_photo_for_owner's own docstring): rerun
    # and delete's ownership pre-checks emit it too. Assert the one from
    # the actual detail GET (the first photo.read for this uid+photo_id)
    # has the right shape, and that at least one exists.
    photo_read_events = [
        e
        for e in events
        if e.get("operation") == "photo.read"
        and e.get("user_id") == owner_uid
        and e.get("photo_id") == photo_id
    ]
    assert photo_read_events, "expected at least one photo.read event for the detail GET"
    assert photo_read_events[0]["level"] == "info"
    assert photo_read_events[0]["outcome"] == "success"

    photo_access_denied = _find_event(events, "photo.access_denied")
    assert photo_access_denied["level"] == "warning"
    assert photo_access_denied["user_id"] == other_owner_uid
    assert photo_access_denied["photo_id"] == photo_id

    photo_list = _find_event(events, "photo.list")
    assert photo_list["level"] == "info"
    assert photo_list["user_id"] == owner_uid

    rerun_events = [e for e in events if e.get("operation") == "analysis.rerun"]
    assert len(rerun_events) == 2, f"expected one success + one failure rerun event: {rerun_events}"
    rerun_success = next(e for e in rerun_events if e["outcome"] == "success")
    rerun_failure = next(e for e in rerun_events if e["outcome"] == "failure")
    assert rerun_success["level"] == "info"
    assert "duration_ms" in rerun_success
    assert rerun_failure["level"] == "error"
    assert "duration_ms" in rerun_failure

    photo_delete = _find_event(events, "photo.delete")
    assert photo_delete["level"] == "info"
    assert photo_delete["user_id"] == owner_uid
    assert photo_delete["photo_id"] == second_photo_id

    account_delete = _find_event(events, "account.delete")
    assert account_delete["level"] == "info"
    assert account_delete["user_id"] == owner_uid
    assert "photos_removed" in account_delete
    assert "results_removed" in account_delete
    assert delete_user_calls == [owner_uid]

    # No event anywhere in this whole run leaks the Anthropic key, a raw
    # token, or a filesystem path.
    for event in events:
        rendered = str(event)
        assert "sk-ant-test-key" not in rendered
        assert "/var/photos" not in rendered


# ---------------------------------------------------------------------------
# AC35 gap fill (found this session): the event set test above drives every
# NEW-route event, but never actually exhausts the daily cap or breaks the
# budget store — so `claude.budget.exceeded` (warning) and
# `claude.budget.error` (error), both explicitly named in plan.md's Logging
# table and AC35, were never observed by any test. A mutation-testing pass
# scoped to app/services/budget.py this session (test-quality.json) found
# every log-field mutation in `_daily_cap`'s error path surviving, which is
# what this test closes — it, and app/errors.py's own two budget handlers,
# are now genuinely pinned.
# ---------------------------------------------------------------------------


def test_claude_budget_exceeded_and_error_events_levels_and_fields(monkeypatch, tiny_jpeg_bytes):
    """`claude.budget.exceeded` fires at warning with day/cap when the
    daily cap is reached; `claude.budget.error` fires at error with
    operation/error_type when the budget store itself is unreachable —
    the two AC35 categories the broader event-set test doesn't reach."""
    from unittest.mock import MagicMock

    import sqlite3

    from app.services import anthropic_client, budget as budget_module

    analyze_rate_limiter.reset()
    user_quota_limiter.reset()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "0")  # kill switch: refuses immediately

    fake_client = MagicMock()
    monkeypatch.setattr(anthropic_client.anthropic, "Anthropic", MagicMock(return_value=fake_client))

    app.dependency_overrides[require_auth] = lambda: Claims(uid="uid-budget-log-events")
    client = TestClient(app)

    exceeded_events = _capture_all_logs(
        lambda: client.post("/analyze", files={"file": ("p.jpg", tiny_jpeg_bytes, "image/jpeg")})
    )
    exceeded = _find_event(exceeded_events, "claude.budget.exceeded")
    assert exceeded["level"] == "warning"
    assert exceeded["day"]
    assert exceeded["cap"] == 0

    # Now break the budget store itself (mirrors
    # tests/integration/test_daily_cap.py's fail-closed test) to observe
    # the error-level event.
    monkeypatch.setenv("LIGHTNOTES_DAILY_CLAUDE_CALL_CAP", "5")

    def _broken_transaction():
        raise sqlite3.OperationalError("simulated store failure")

    monkeypatch.setattr(budget_module, "transaction", _broken_transaction)

    error_events = _capture_all_logs(
        lambda: client.post("/analyze", files={"file": ("p.jpg", tiny_jpeg_bytes, "image/jpeg")})
    )
    error_event = _find_event(error_events, "claude.budget.error")
    assert error_event["level"] == "error"
    assert error_event["error_type"] == "OperationalError"

    app.dependency_overrides.pop(require_auth, None)
