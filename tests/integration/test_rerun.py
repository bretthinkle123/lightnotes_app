"""Integration tests for `POST /api/photos/{id}/rerun` — synchronous
re-analysis of an already-stored photo.

Covers AC18 (2-version bound, transactional eviction), AC19 (preserve prior
result on failure, safe envelope, retryable), AC20 (30s hard timeout, below
the SDK's 60s default), and AC21 (app-owned work — blob read, decode,
metrics, persist — stays under a 5s p95 with Claude stubbed). AC9's "re-run
counts against the same cap as /analyze" lives in
tests/integration/test_daily_cap.py, alongside the rest of that cluster.
"""

import io
import time
from dataclasses import dataclass
from unittest.mock import MagicMock

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import db
from app.auth import Claims, require_auth
from app.main import app
from app.schemas import (
    AnalysisResult,
    ChipSegment,
    RecipeResponse,
    Section,
    TextSegment,
    VibeContent,
    VibesBlock,
)
from app.services import anthropic_client, blobs, photos

client = TestClient(app)


@pytest.fixture(autouse=True)
def anthropic_key_set(monkeypatch):
    """Every test here needs a configured key to reach the re-run pipeline
    at all."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")


def _authenticate_as(owner_uid: str) -> None:
    app.dependency_overrides[require_auth] = lambda: Claims(uid=owner_uid)


def _sample_vibe_content() -> VibeContent:
    section = Section(label="Exposure", segs=[TextSegment(t="Try pulling"), ChipSegment(c="Shadows +15")])
    return VibeContent(intro="A lovely soft morning shot.", sections=[section, section, section])


def _sample_recipe_response() -> RecipeResponse:
    return RecipeResponse(
        headerNote="Portrait, soft window light",
        opener="What a lovely, quiet frame.",
        vibes=VibesBlock(
            natural=_sample_vibe_content(),
            contrast=_sample_vibe_content(),
            cinematic=_sample_vibe_content(),
            film=_sample_vibe_content(),
        ),
    )


def _sample_result_json() -> str:
    result = AnalysisResult(
        headerNote="h", opener="o", file="photo.jpg", date="1 Jan 2026",
        vibes=VibesBlock(
            natural=_sample_vibe_content(), contrast=_sample_vibe_content(),
            cinematic=_sample_vibe_content(), film=_sample_vibe_content(),
        ),
    )
    return result.model_dump_json()


def _seed_photo_with_results(owner_uid: str, result_created_ats: list[str]) -> str:
    """Persist one photo with N pre-existing result versions (in
    chronological order) directly through the service layer — bypassing
    HTTP so a test can seed a specific starting state before exercising the
    real rerun route."""
    photo_id = blobs.new_photo_id()
    path = blobs.blob_path(owner_uid, photo_id, "jpg")
    # A real (tiny) JPEG, not placeholder bytes — the rerun path genuinely
    # re-decodes this blob.
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), color=(120, 130, 140)).save(buffer, format="JPEG")
    blobs.write_blob(path, buffer.getvalue())

    photos.persist_analysis(
        owner_uid,
        photo_id=photo_id,
        display_filename="photo.jpg",
        extension="jpg",
        byte_size=len(buffer.getvalue()),
        created_at=result_created_ats[0],
        result_id=f"result-{result_created_ats[0]}",
        focal="auto",
        light="auto",
        result_json=_sample_result_json(),
    )
    for created_at in result_created_ats[1:]:
        photos.add_result_version_evicting_oldest(
            owner_uid,
            photo_id=photo_id,
            result_id=f"result-{created_at}",
            created_at=created_at,
            focal="auto",
            light="auto",
            result_json=_sample_result_json(),
        )
    return photo_id


def _seed_photo_with_speckled_png_blob(owner_uid: str) -> str:
    """Persist one photo whose STORED blob is a real, lossless PNG (2048px,
    well above TARGET_LONG_EDGE_PX) with isolated single-pixel highlights —
    small enough that a downscale blends them away, large enough that a
    full-resolution census counts them exactly. Used to prove (T4/AC24) that
    a re-run's full-res numbers, not the post-downscale ones, reach the
    prompt — duplicated (not imported) from tests/test_decode.py's own
    fixture builder, matching this file's existing dedup-by-duplication
    convention for RAW/Pillow fixtures."""
    photo_id = blobs.new_photo_id()
    path = blobs.blob_path(owner_uid, photo_id, "png")

    array = np.full((2048, 2048, 3), 118, dtype=np.uint8)
    array[::16, ::16] = 255
    buffer = io.BytesIO()
    Image.fromarray(array).save(buffer, format="PNG")
    blobs.write_blob(path, buffer.getvalue())

    photos.persist_analysis(
        owner_uid,
        photo_id=photo_id,
        display_filename="speckled.png",
        extension="png",
        byte_size=buffer.tell(),
        created_at="2026-01-01T00:00:00+00:00",
        result_id="result-2026-01-01T00:00:00+00:00",
        focal="auto",
        light="auto",
        result_json=_sample_result_json(),
    )
    return photo_id


@dataclass
class _FakeParsedResponse:
    parsed_output: RecipeResponse


def _install_fake_sdk(monkeypatch, side_effect=None) -> MagicMock:
    """Patch the raw `anthropic.Anthropic` constructor — the SAME seam
    tests/integration/test_daily_cap.py uses — so the budget reservation
    AND the `timeout` kwarg genuinely flow through the real
    `generate_recipe` facade, not a shortcut."""
    fake_client = MagicMock()
    if side_effect is not None:
        fake_client.messages.parse.side_effect = side_effect
    else:
        fake_client.messages.parse.return_value = _FakeParsedResponse(
            parsed_output=_sample_recipe_response()
        )
    monkeypatch.setattr(anthropic_client.anthropic, "Anthropic", MagicMock(return_value=fake_client))
    return fake_client


def _result_rows_for(photo_id: str) -> list:
    return db.get_connection().execute(
        "SELECT id, created_at FROM results WHERE photo_id = ? ORDER BY created_at",
        (photo_id,),
    ).fetchall()


def _rerun(photo_id: str, **body):
    return client.post(f"/api/photos/{photo_id}/rerun", json=body or None)


# ---------------------------------------------------------------------------
# AC18 — the insert + eviction is transactional, through the real route
# ---------------------------------------------------------------------------


def test_eviction_is_transactional(monkeypatch):
    """A photo with 2 existing result versions, re-run successfully, ends
    with exactly 2 versions: the newest of the two priors, plus the
    brand-new one — the oldest is evicted in the same transaction as the
    insert."""
    _authenticate_as("uid-rerun-eviction")
    photo_id = _seed_photo_with_results(
        "uid-rerun-eviction",
        ["2026-01-01T00:00:00+00:00", "2026-01-02T00:00:00+00:00"],
    )
    _install_fake_sdk(monkeypatch)

    response = _rerun(photo_id)

    assert response.status_code == 200
    remaining = _result_rows_for(photo_id)
    assert len(remaining) == 2
    remaining_created_ats = {row["created_at"] for row in remaining}
    assert "2026-01-01T00:00:00+00:00" not in remaining_created_ats, "the oldest must be evicted"
    assert "2026-01-02T00:00:00+00:00" in remaining_created_ats


# ---------------------------------------------------------------------------
# AC19 — a failed re-run preserves the prior result and allows retry
# ---------------------------------------------------------------------------


def test_failure_preserves_prior_result_and_allows_retry(monkeypatch):
    """A Claude call that raises during re-run leaves the prior result
    UNTOUCHED (nothing partial persisted), returns a safe error envelope,
    and an immediate retry succeeds."""
    _authenticate_as("uid-rerun-failure")
    photo_id = _seed_photo_with_results("uid-rerun-failure", ["2026-01-01T00:00:00+00:00"])
    _install_fake_sdk(monkeypatch, side_effect=RuntimeError("simulated Claude failure"))

    non_raising_client = TestClient(app, raise_server_exceptions=False)
    failed_response = non_raising_client.post(f"/api/photos/{photo_id}/rerun", json=None)

    assert failed_response.status_code >= 400
    body = failed_response.json()
    assert "error" in body
    assert "Traceback" not in failed_response.text

    preserved = _result_rows_for(photo_id)
    assert len(preserved) == 1
    assert preserved[0]["created_at"] == "2026-01-01T00:00:00+00:00"

    # Immediate retry, now with a succeeding SDK — must succeed and add a
    # second version.
    _install_fake_sdk(monkeypatch)
    retry_response = _rerun(photo_id)

    assert retry_response.status_code == 200
    assert len(_result_rows_for(photo_id)) == 2


# ---------------------------------------------------------------------------
# AC20 — the re-run Claude call is bounded at 30s, below the 60s default
# ---------------------------------------------------------------------------


def test_timeout_bounded_at_30s(monkeypatch):
    """The re-run path's Claude call is bounded at 30s — captured from the
    ACTUAL kwarg the raw SDK receives, proving the bound is genuinely
    threaded through generate_analysis -> generate_recipe -> the SDK call,
    not merely documented."""
    _authenticate_as("uid-rerun-timeout")
    photo_id = _seed_photo_with_results("uid-rerun-timeout", ["2026-01-01T00:00:00+00:00"])
    fake_client = _install_fake_sdk(monkeypatch)

    response = _rerun(photo_id)

    assert response.status_code == 200
    _args, kwargs = fake_client.messages.parse.call_args
    assert kwargs["timeout"] == 30.0


# ---------------------------------------------------------------------------
# AC21 — app-owned work (blob read, decode, metrics, persist) stays under a
# 5s p95 with Claude stubbed
# ---------------------------------------------------------------------------


@pytest.mark.perf
def test_app_owned_rerun_p95_under_5s(monkeypatch):
    """With the Claude call stubbed to return instantly, the real app-owned
    work — blob read, decode, metrics, DB persist — completes well under
    the 5s app-owned budget (plan.md O6: end-to-end latency is dominated by
    Anthropic and is bounded separately by AC20's 30s timeout)."""
    _authenticate_as("uid-rerun-perf")
    photo_id = _seed_photo_with_results("uid-rerun-perf", ["2026-01-01T00:00:00+00:00"])
    _install_fake_sdk(monkeypatch)

    durations_seconds = []
    for _ in range(5):
        start = time.monotonic()
        response = _rerun(photo_id)
        durations_seconds.append(time.monotonic() - start)
        assert response.status_code == 200

    durations_seconds.sort()
    p95_index = max(0, round(0.95 * len(durations_seconds)) - 1)
    assert durations_seconds[p95_index] < 5.0, (
        f"app-owned rerun p95 {durations_seconds[p95_index]:.3f}s exceeded the 5s budget"
    )


# ---------------------------------------------------------------------------
# Part 3 (T4/AC24) — the full-res numbers reach the prompt on the re-run
# path too, not just /analyze; the re-decode is what makes this automatic.
# ---------------------------------------------------------------------------


def test_rerun_full_res_clipping_reaches_the_prompt(monkeypatch):
    """AC24 (end-to-end half, re-run path): rerun_analysis re-decodes the
    stored blob, so its full-resolution clipping figure — not the
    post-downscale one that would round to 0.0% — is what reaches the
    Claude prompt, with no special-casing needed for a re-run."""
    _authenticate_as("uid-rerun-full-res")
    photo_id = _seed_photo_with_speckled_png_blob("uid-rerun-full-res")
    fake_client = _install_fake_sdk(monkeypatch)

    response = _rerun(photo_id)

    assert response.status_code == 200
    _args, kwargs = fake_client.messages.parse.call_args
    user_prompt = kwargs["messages"][0]["content"]
    assert "clipped_highlights=0.0%" not in user_prompt


# ---------------------------------------------------------------------------
# Bonus coverage — the rerun route requires auth (free regression given
# this route file's own test target; not a named AC9/18/19/20/21 case)
# ---------------------------------------------------------------------------


def test_rerun_without_auth_returns_401(monkeypatch):
    """The real rerun route rejects an unauthenticated caller with 401."""
    from app.auth import require_auth as require_auth_dependency

    photo_id = _seed_photo_with_results("uid-rerun-noauth", ["2026-01-01T00:00:00+00:00"])
    app.dependency_overrides.pop(require_auth_dependency, None)

    response = _rerun(photo_id)

    assert response.status_code == 401


def test_rerun_nonexistent_photo_returns_404():
    """A well-formed but nonexistent photo id returns 404, never a crash —
    the SAME `get_photo_for_owner` ownership check detail/image already use."""
    import uuid

    _authenticate_as("uid-rerun-404")

    response = _rerun(str(uuid.uuid4()))

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# feature-5 T7 — photo_type reaches the prompt (the positional-drop
# regression, AC21), the NO-PARAMS query contract (AC22), and Tier-1
# coverage (AC32).
# ---------------------------------------------------------------------------


def test_rerun_photo_type_reaches_the_prompt(monkeypatch):
    """AC21 — the regression test for the positional-argument bug (plan.md
    D9): `generate_analysis`'s `photo_type` keyword silently defaulted to
    "auto" on every re-run because `rerun.py` called it positionally
    through `filename` and then jumped straight to `timeout=` — a
    keyword-default parameter added after an existing positional call site,
    invisible to both type checkers and a test that only checks the
    parameter is ACCEPTED. This asserts the genre phrase actually reaches
    the real Claude call, not merely that `photo_type` is threaded as far
    as a function signature."""
    _authenticate_as("uid-rerun-photo-type")
    photo_id = _seed_photo_with_results("uid-rerun-photo-type", ["2026-01-01T00:00:00+00:00"])
    fake_client = _install_fake_sdk(monkeypatch)

    response = _rerun(photo_id, photo_type="portrait")

    assert response.status_code == 200
    _args, kwargs = fake_client.messages.parse.call_args
    user_prompt = kwargs["messages"][0]["content"]
    assert "photo type: portrait" in user_prompt


def test_rerun_omitted_photo_type_still_defaults_to_auto(monkeypatch):
    """The companion case: omitting `photo_type` entirely (the pre-feature
    request shape, and the ONLY shape the UI can currently send per D9's
    accepted asymmetry) still behaves exactly like an explicit "auto" — no
    genre phrase, no error."""
    _authenticate_as("uid-rerun-photo-type-omitted")
    photo_id = _seed_photo_with_results(
        "uid-rerun-photo-type-omitted", ["2026-01-01T00:00:00+00:00"]
    )
    fake_client = _install_fake_sdk(monkeypatch)

    response = _rerun(photo_id)

    assert response.status_code == 200
    _args, kwargs = fake_client.messages.parse.call_args
    user_prompt = kwargs["messages"][0]["content"]
    assert "photo type:" not in user_prompt


def test_rerun_unknown_query_param_returns_422():
    """AC22: the NO-PARAMS query contract (plan.md D9) — an undeclared
    query param on the re-run route is rejected 422 rather than silently
    ignored, matching every other param-less GET/DELETE in this codebase
    (`app/schemas.py::NoQueryParams`)."""
    _authenticate_as("uid-rerun-query-param")
    photo_id = _seed_photo_with_results(
        "uid-rerun-query-param", ["2026-01-01T00:00:00+00:00"]
    )

    response = client.post(f"/api/photos/{photo_id}/rerun?owner_uid=someone-else", json=None)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


def test_rerun_path_is_covered_by_the_tier_1_ip_throttle():
    """AC32: the re-run route still matches Tier-1's IP-keyed throttle
    shape (`app/middleware.py::_is_throttled_path`'s regex, added in
    feature-2 specifically for this parameterized path) — driving
    `ANALYZE_RATE_LIMIT + 1` requests at it from one TestClient ("IP")
    trips 429 on the request past the limit, before ownership/any app-owned
    work even runs on that final request. No new input source is exposed
    by this feature, so no new limiter is needed and none was added — this
    is a regression check on the EXISTING one."""
    import uuid

    from app.middleware import ANALYZE_RATE_LIMIT, analyze_rate_limiter

    analyze_rate_limiter.reset()
    _authenticate_as("uid-rerun-tier1")
    nonexistent_photo_id = str(uuid.uuid4())

    responses = [_rerun(nonexistent_photo_id) for _ in range(ANALYZE_RATE_LIMIT + 1)]

    assert all(response.status_code == 404 for response in responses[:ANALYZE_RATE_LIMIT]), (
        "every request up to the limit must reach the real ownership check (404), "
        "not be throttled early"
    )
    assert responses[-1].status_code == 429
    analyze_rate_limiter.reset()


def test_rerun_with_unreadable_blob_returns_a_safe_envelope(monkeypatch):
    """A row that exists but whose blob file is missing/unreadable on disk
    (e.g. external tampering with var/photos/) fails closed with a safe
    envelope — never a raw OSError leaking to the client — and, since this
    fails BEFORE the Claude call, nothing partial is persisted.

    502 `rerun_failed` (T8, AC29) — RerunFailed is now centrally mapped in
    app/errors.py rather than falling through to the generic 500 handler."""
    _authenticate_as("uid-rerun-unreadable-blob")
    photo_id = _seed_photo_with_results(
        "uid-rerun-unreadable-blob", ["2026-01-01T00:00:00+00:00"]
    )
    blobs.blob_path("uid-rerun-unreadable-blob", photo_id, "jpg").unlink()

    non_raising_client = TestClient(app, raise_server_exceptions=False)
    response = non_raising_client.post(f"/api/photos/{photo_id}/rerun", json=None)

    assert response.status_code == 502
    body = response.json()
    assert body["error"]["code"] == "rerun_failed"
    assert "Traceback" not in response.text
    assert len(_result_rows_for(photo_id)) == 1, "the prior result must be untouched"
