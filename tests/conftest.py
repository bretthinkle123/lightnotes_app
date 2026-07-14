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

import pytest
from PIL import Image

from app.schemas import ChipSegment, RecipeResponse, Section, TextSegment, VibeContent, VibesBlock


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
