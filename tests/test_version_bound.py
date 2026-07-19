"""Unit test for the 2-version eviction arithmetic
(app/services/photos.py::add_result_version_evicting_oldest) — the pure(ish)
DB logic behind AC18, isolated from the HTTP/Claude-call layers.
`tests/integration/test_rerun.py::test_eviction_is_transactional` covers the
same invariant through the real route.
"""

import pytest

from app import db
from app.services import photos


def _seed_first_result(photo_id: str, owner_uid: str, created_at: str) -> None:
    """Persist a photo with its first result version, via the same
    persist_analysis path /analyze uses."""
    photos.persist_analysis(
        owner_uid,
        photo_id=photo_id,
        display_filename="photo.jpg",
        extension="jpg",
        byte_size=15,
        created_at=created_at,
        result_id=f"result-{created_at}",
        focal="auto",
        light="auto",
        result_json="{}",
    )


def _result_ids_newest_first(photo_id: str) -> list[str]:
    rows = db.get_connection().execute(
        "SELECT id FROM results WHERE photo_id = ? ORDER BY created_at DESC, id DESC",
        (photo_id,),
    ).fetchall()
    return [row["id"] for row in rows]


def test_third_run_leaves_exactly_two():
    """After a photo's third analysis (one persist_analysis + two
    add_result_version_evicting_oldest calls), exactly 2 results remain —
    the newest two — and the oldest is gone (AC18)."""
    _seed_first_result("photo-1", "uid-version-bound", "2026-01-01T00:00:00+00:00")

    photos.add_result_version_evicting_oldest(
        "uid-version-bound",
        photo_id="photo-1",
        result_id="result-2026-01-02T00:00:00+00:00",
        created_at="2026-01-02T00:00:00+00:00",
        focal="auto",
        light="auto",
        result_json="{}",
    )
    assert _result_ids_newest_first("photo-1") == [
        "result-2026-01-02T00:00:00+00:00",
        "result-2026-01-01T00:00:00+00:00",
    ]

    photos.add_result_version_evicting_oldest(
        "uid-version-bound",
        photo_id="photo-1",
        result_id="result-2026-01-03T00:00:00+00:00",
        created_at="2026-01-03T00:00:00+00:00",
        focal="auto",
        light="auto",
        result_json="{}",
    )

    remaining = _result_ids_newest_first("photo-1")
    assert len(remaining) == 2, f"expected exactly 2 result versions, found {len(remaining)}"
    assert remaining == [
        "result-2026-01-03T00:00:00+00:00",
        "result-2026-01-02T00:00:00+00:00",
    ]
    assert "result-2026-01-01T00:00:00+00:00" not in remaining, "the oldest version must be evicted"


def test_eviction_is_a_no_op_below_the_bound():
    """A second version (not yet a third) leaves both — nothing is evicted
    before the bound is actually exceeded."""
    _seed_first_result("photo-2", "uid-version-bound-2", "2026-01-01T00:00:00+00:00")

    photos.add_result_version_evicting_oldest(
        "uid-version-bound-2",
        photo_id="photo-2",
        result_id="result-2-b",
        created_at="2026-01-02T00:00:00+00:00",
        focal="auto",
        light="auto",
        result_json="{}",
    )

    assert len(_result_ids_newest_first("photo-2")) == 2


def test_add_result_version_raises_when_owner_no_longer_matches():
    """A defense-in-depth check, not reachable through the normal route
    flow (the route already verifies ownership before ever calling this
    function) — but genuinely load-bearing: `owner_uid` must actually gate
    the write, not just be accepted as an unused parameter (AC15). Proven
    here by seeding a photo under one owner and calling with a different
    one."""
    _seed_first_result("photo-3", "uid-real-owner", "2026-01-01T00:00:00+00:00")

    with pytest.raises(photos.PhotoNotFoundForOwner):
        photos.add_result_version_evicting_oldest(
            "uid-someone-else",
            photo_id="photo-3",
            result_id="result-should-not-be-written",
            created_at="2026-01-02T00:00:00+00:00",
            focal="auto",
            light="auto",
            result_json="{}",
        )

    # And genuinely nothing was written for the mismatched attempt.
    assert _result_ids_newest_first("photo-3") == ["result-2026-01-01T00:00:00+00:00"]
