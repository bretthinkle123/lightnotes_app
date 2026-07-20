"""Shared pytest fixtures — one copy per the rule-of-two (test_decode.py and
later test_analyze.py both need small in-memory images).

RAW fixture note: rawpy/LibRaw needs a genuine RAW bitstream to decode — a
hand-crafted "fake NEF" would be rejected by LibRaw exactly like real corrupt
bytes would be, which is not the same thing as testing a successful RAW
decode. Rather than committing a multi-megabyte real RAW file (the smallest
real-world samples in rawpy's own test suite are several MB — checked against
github.com/letmaik/rawpy/contents/test), the RAW *happy-path* test
monkeypatches ``rawpy.imread`` (see ``tests/test_decode.py``). The RAW
*corrupt-input* path is tested for real: genuinely malformed bytes handed to
the real ``rawpy.imread`` call, which LibRaw genuinely rejects.
"""

import io
import os
import shutil
import socket
from pathlib import Path

import pytest
from PIL import Image

from app import db
from app.schemas import ChipSegment, RecipeResponse, Section, TextSegment, VibeContent, VibesBlock

# The repo's real var/ (the developer's live SQLite DB + photo blobs). No test
# may ever create or mutate it — see `_forbid_real_var_writes` below.
_REPO_ROOT = Path(__file__).resolve().parent.parent
_REPO_VAR_DIR = _REPO_ROOT / "var"


def _var_signature(var_dir: Path) -> dict[str, tuple[int, int]]:
    """A content signature of the repo var/ tree: relative path -> (size,
    mtime_ns) for every file. Empty dict when var/ is absent. Used by the
    guard fixture to detect ANY test-induced create/modify of the real var/,
    regardless of how an escape happens."""
    if not var_dir.exists():
        return {}
    signature: dict[str, tuple[int, int]] = {}
    for path in var_dir.rglob("*"):
        if path.is_file():
            stat = path.stat()
            signature[str(path.relative_to(var_dir))] = (stat.st_size, stat.st_mtime_ns)
    return signature


@pytest.fixture(autouse=True)
def _lightnotes_db_in_memory(monkeypatch):
    """Route every test at an isolated, freshly-bootstrapped in-memory
    database by default.

    `app.db` caches one connection per resolved `LIGHTNOTES_DB_PATH` (its
    module docstring explains why — the single-writer-process model, and
    keeping SQLite's `:memory:` usable across repeat calls). Without this
    reset, budget/photo state written by one test (e.g. a Claude-call
    budget reservation) would leak into every later test sharing the same
    default path — and, absent an explicit override, a test would silently
    create a real `var/lightnotes.db` file on disk (AC34: the suite runs
    on SQLite in-memory, no real file, no network). A test that needs a
    real on-disk file to prove durability across a simulated restart
    overrides `LIGHTNOTES_DB_PATH` itself (see tests/integration/test_daily_cap.py).

    Hardening (finding #6). Setting the env var is not enough on its own: the
    real-`var/` leak that seeded `uid-perf-measure2` rows came from a DB access
    that resolved the path at a moment the override was NOT active, so
    `_resolve_db_path()` returned the repo default `var/lightnotes.db` and
    `get_connection()` created the developer's real database. This also patches
    `db._resolve_db_path` so it can NEVER return that repo default during a
    test — it yields an explicit override (a tmp path, e.g. test_daily_cap) if
    one is set, else `:memory:`, but never `var/lightnotes.db`. Belt-and-braces
    with the `_forbid_real_var_writes` guard below.
    """
    monkeypatch.setenv("LIGHTNOTES_DB_PATH", ":memory:")

    # Delegate to (not replace) the real resolver, so its own body still runs
    # and stays covered — we only override the ONE unsafe outcome: an unset
    # env resolving to the repo default var/lightnotes.db.
    real_resolve_db_path = db._resolve_db_path

    def _test_safe_resolve_db_path() -> str:
        resolved = real_resolve_db_path()
        # Honor an explicit override (a tmp path, e.g. test_daily_cap); route
        # the unset case to :memory: — never the repo's real var/ default.
        return resolved if os.environ.get("LIGHTNOTES_DB_PATH") else ":memory:"

    monkeypatch.setattr(db, "_resolve_db_path", _test_safe_resolve_db_path)
    db.reset_for_tests()
    yield
    db.reset_for_tests()


@pytest.fixture(autouse=True)
def _forbid_real_var_writes():
    """Guard (finding #6): fail any test that creates or modifies the repo's
    real `var/` directory (the developer's live SQLite DB + photo blobs).

    Tests run entirely on `:memory:` + per-test tmp dirs; a write into repo
    `var/` means DB/blob isolation escaped (the class of bug that left real
    `uid-perf-measure2` rows behind). Snapshots the tree before the test and,
    after it, fails loudly if anything changed — removing a var/ this test
    newly created so the guard leaves no trace. A pre-existing developer var/
    is never deleted, only reported, so this is safe to run on a real machine.
    """
    existed_before = _REPO_VAR_DIR.exists()
    before = _var_signature(_REPO_VAR_DIR)
    yield
    after = _var_signature(_REPO_VAR_DIR)
    if before == after:
        return
    added_or_removed = sorted(set(before) ^ set(after))
    modified = sorted(key for key in before if key in after and before[key] != after[key])
    changed = added_or_removed + modified
    # Clean up a var/ this test NEWLY created so the guard leaves no trace; a
    # pre-existing developer var/ is left untouched (report only).
    if not existed_before and _REPO_VAR_DIR.exists():
        shutil.rmtree(_REPO_VAR_DIR, ignore_errors=True)
    pytest.fail(
        "a test wrote to the repo's real var/ — DB/blob isolation escaped "
        f"(changed paths: {changed}); every test must use :memory: or a tmp dir"
    )


@pytest.fixture(autouse=True)
def _lightnotes_blob_dir_isolated(tmp_path, monkeypatch):
    """Route every test's photo-blob writes into a per-test tmp directory by
    default.

    Mirrors `_lightnotes_db_in_memory` above, extended to the filesystem
    half of persistence now that `app/services/blobs.py` (T4) makes a real
    disk write a dependency of any test that reaches a successful
    `/analyze`. Without this, the suite would silently create real files
    under `<repo>/var/photos/` every time it runs — the same "no real file"
    posture AC34 already requires of the database.
    """
    monkeypatch.setenv("LIGHTNOTES_BLOB_DIR", str(tmp_path / "photos"))


def _encode(image: Image.Image, image_format: str) -> bytes:
    """Serialize a Pillow image to bytes in the given format."""
    buffer = io.BytesIO()
    image.save(buffer, format=image_format)
    return buffer.getvalue()


@pytest.fixture
def tiny_jpeg_bytes() -> bytes:
    """A small real JPEG (64x48, RGB gradient) — decodes via the real Pillow path."""
    image = Image.new("RGB", (64, 48))
    for x in range(64):
        for y in range(48):
            image.putpixel((x, y), (x * 4 % 256, y * 5 % 256, 128))
    return _encode(image, "JPEG")


@pytest.fixture
def tiny_png_bytes() -> bytes:
    """A small real PNG (64x48, solid mid-gray) — decodes via the real Pillow path."""
    image = Image.new("RGB", (64, 48), color=(128, 128, 128))
    return _encode(image, "PNG")


@pytest.fixture
def large_dimension_png_bytes() -> bytes:
    """A PNG whose pixel count exceeds the pixel-bomb cap while staying a
    tiny file — a solid color compresses to a few KB even at huge dimensions,
    which is exactly the decompression-bomb shape the cap defends against."""
    image = Image.new("RGB", (12000, 12000), color=(10, 10, 10))
    return _encode(image, "PNG")


@pytest.fixture
def oversized_long_edge_png_bytes() -> bytes:
    """A real, decodable PNG whose long edge is well above the 1024px
    downscale target but whose pixel count stays under the pixel-bomb cap —
    isolates the downscale behavior from the pixel-cap rejection behavior."""
    image = Image.new("RGB", (2048, 512), color=(200, 50, 50))
    return _encode(image, "PNG")


class FakeUploadFile:
    """A minimal async-read stand-in for FastAPI's UploadFile, so
    read_upload_within_cap can be tested without spinning up a real request."""

    def __init__(self, data: bytes, chunk_size: int = 1024):
        self._buffer = io.BytesIO(data)
        self._chunk_size = chunk_size

    async def read(self, size: int) -> bytes:
        """Read up to size bytes, mirroring UploadFile.read's async signature."""
        return self._buffer.read(min(size, self._chunk_size))


def _sample_vibe_content() -> VibeContent:
    """One fully-populated vibe: an intro plus exactly three sections, each
    mixing a text segment and a chip segment."""
    section = Section(
        label="Exposure",
        segs=[TextSegment(t="Try pulling"), ChipSegment(c="Shadows +15")],
    )
    return VibeContent(intro="A lovely soft morning shot.", sections=[section, section, section])


@pytest.fixture
def sample_recipe_response() -> RecipeResponse:
    """A minimal but schema-valid RecipeResponse — the shape
    app/services/anthropic_client.py returns from a (mocked) Claude call.
    Shared by test_anthropic_client.py and test_recipe.py (rule-of-two)."""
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


class NetworkEgressBlockedError(RuntimeError):
    """Raised in place of a real outbound socket connection during tests
    (AC34: the suite must pass with the emulator down and egress blocked).
    `TestClient`'s ASGI transport calls the app in-process — it never opens
    a real socket — and `verify_id_token` validates emulator-mode claims
    locally with no network call (plan.md's Test strategy), so a
    correctly-isolated test should never trip this."""


def _blocked_connect(self, address):
    """Stand-in for `socket.socket.connect`/`connect_ex` for the duration
    of every test — raises instead of ever reaching a real network."""
    raise NetworkEgressBlockedError(
        f"Test attempted a real network connection to {address!r}. AC34 requires the "
        "suite to pass with egress blocked; route this through TestClient (in-process, "
        "no socket) or a mock instead of a real connection."
    )


@pytest.fixture(autouse=True)
def _block_network_egress(monkeypatch):
    """Blocks every real outbound socket connection for the duration of
    each test (AC34). Patches at the `socket.socket` class level so it
    covers both `connect` and the non-raising `connect_ex` variant, and
    both AF_INET/AF_INET6 (both go through the same class methods)."""
    monkeypatch.setattr(socket.socket, "connect", _blocked_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked_connect)
    yield


def test_no_network_egress_in_suite():
    """AC34 — empirically proves the block above is live, not just
    declared: a real connection attempt during the suite must raise
    `NetworkEgressBlockedError`, never silently succeed (or hang) against
    a real network. Targets the loopback emulator port specifically, since
    that is the one live-looking address the codebase actually names
    (`app/auth/firebase.py`, `firebase.json`) — proving even a "local"
    address doesn't get a pass."""
    with pytest.raises(NetworkEgressBlockedError):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect(("127.0.0.1", 9099))
