"""Unit tests for the decode layer (app/services/decode.py).

Covers T2 / AC1 + AC6: JPEG/PNG decode via Pillow, RAW decode via rawpy,
downscale-to-1024, the read-time size cap, the pixel-bomb cap, corrupt-input
handling, and the filename sanitizer's anchored allowlist.
"""

import io

import numpy as np
import pytest
import rawpy

from app.services.decode import (
    ImageTooLargeError,
    UnsupportedImageError,
    decode_image,
    read_upload_within_cap,
    sanitize_filename,
)
from tests.conftest import FakeUploadFile


# ---------------------------------------------------------------------------
# Decode: JPEG / PNG (real Pillow path)
# ---------------------------------------------------------------------------


def test_decode_jpeg_returns_rgb_array(tiny_jpeg_bytes):
    """A real JPEG decodes to an (H, W, 3) uint8 RGB array."""
    result = decode_image(tiny_jpeg_bytes, "photo.jpg")

    assert result.rgb.ndim == 3
    assert result.rgb.shape[2] == 3
    assert result.rgb.dtype == np.uint8
    assert result.source_extension == "jpg"


def test_decode_png_returns_rgb_array(tiny_png_bytes):
    """A real PNG decodes to an (H, W, 3) uint8 RGB array."""
    result = decode_image(tiny_png_bytes, "photo.png")

    assert result.rgb.ndim == 3
    assert result.rgb.shape[2] == 3
    assert result.source_extension == "png"


def test_decode_downscales_to_target_long_edge(oversized_long_edge_png_bytes):
    """An image whose long edge exceeds 1024px is downscaled so no edge
    exceeds the target — metrics never run on full-resolution pixels."""
    result = decode_image(oversized_long_edge_png_bytes, "wide.png")

    height, width = result.rgb.shape[:2]
    assert max(height, width) <= 1024


def test_decode_leaves_small_image_untouched(tiny_png_bytes):
    """An image already under the target long edge is not upscaled."""
    result = decode_image(tiny_png_bytes, "small.png")

    assert result.rgb.shape[:2] == (48, 64)


# ---------------------------------------------------------------------------
# Decode: RAW (rawpy/LibRaw)
# ---------------------------------------------------------------------------


class _FakeRawSizes:
    """Stand-in for rawpy's ImageSizes, exposing just what decode.py reads."""

    def __init__(self, width: int, height: int):
        self.width = width
        self.height = height


class _FakeRawPy:
    """Stand-in for rawpy.RawPy — a context manager exposing .sizes and
    .postprocess(), matching the surface app/services/decode.py calls."""

    def __init__(self, width: int = 64, height: int = 48):
        self.sizes = _FakeRawSizes(width, height)
        self._width = width
        self._height = height

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def postprocess(self):
        return np.zeros((self._height, self._width, 3), dtype=np.uint8)


def test_decode_raw_returns_rgb_array(monkeypatch):
    """RAW decode dispatches to rawpy.imread + postprocess() for NEF/CR3/ARW/DNG.

    rawpy.imread is monkeypatched here because LibRaw needs a genuine RAW
    bitstream to decode successfully, and the smallest real-world RAW
    fixtures are multi-megabyte (see tests/conftest.py's RAW fixture note).
    The corrupt-RAW-input test below exercises the real rawpy call.
    """
    monkeypatch.setattr(
        "app.services.decode.rawpy.imread", lambda file_obj: _FakeRawPy(64, 48)
    )

    result = decode_image(b"pretend-raw-bytes", "DSC_0001.NEF")

    assert result.rgb.shape == (48, 64, 3)
    assert result.source_extension == "nef"


@pytest.mark.parametrize("extension", ["NEF", "CR3", "ARW", "DNG"])
def test_decode_raw_accepts_all_raw_extensions_case_insensitively(monkeypatch, extension):
    """All four RAW extensions route to the RAW decode path, any case."""
    monkeypatch.setattr(
        "app.services.decode.rawpy.imread", lambda file_obj: _FakeRawPy(32, 24)
    )

    result = decode_image(b"pretend-raw-bytes", f"photo.{extension}")

    assert result.source_extension == extension.lower()


def test_decode_raw_pixel_bomb_rejected_before_postprocess(monkeypatch):
    """A RAW file whose header reports dimensions over the pixel cap is
    rejected before postprocess() runs — the STRIDE Tampering enabling
    condition (cap applied before the expensive native decode step)."""
    postprocess_called = False

    class _HugeRawPy(_FakeRawPy):
        def postprocess(self):
            nonlocal postprocess_called
            postprocess_called = True
            return super().postprocess()

    monkeypatch.setattr(
        "app.services.decode.rawpy.imread", lambda file_obj: _HugeRawPy(20000, 20000)
    )

    with pytest.raises(ImageTooLargeError):
        decode_image(b"pretend-raw-bytes", "huge.dng")

    assert postprocess_called is False


def test_decode_raw_corrupt_bytes_raises_structured_error():
    """Genuinely malformed bytes handed to the real rawpy.imread call are
    rejected by LibRaw and mapped to our domain error — no raw exception
    leak, no crash. This is the real (unmocked) rawpy error path."""
    with pytest.raises(UnsupportedImageError):
        decode_image(b"not a raw file, just garbage bytes" * 20, "corrupt.nef")


# ---------------------------------------------------------------------------
# Corrupt / unsupported input (raster path)
# ---------------------------------------------------------------------------


def test_decode_corrupt_jpeg_bytes_raises_structured_error():
    """Corrupt bytes with a supported extension raise the domain error, not
    a raw PIL exception or an unhandled crash."""
    with pytest.raises(UnsupportedImageError):
        decode_image(b"this is not a real jpeg", "broken.jpg")


def test_decode_unsupported_extension_raises_structured_error(tiny_png_bytes):
    """A file extension outside the allowlisted RAW/raster sets is rejected
    even if the bytes happen to be a valid image."""
    with pytest.raises(UnsupportedImageError):
        decode_image(tiny_png_bytes, "document.pdf")


def test_decode_filename_with_no_extension_raises_structured_error(tiny_png_bytes):
    """A filename with no extension at all is rejected the same way as an
    unsupported extension, not treated as a special case."""
    with pytest.raises(UnsupportedImageError):
        decode_image(tiny_png_bytes, "IMG_NO_EXTENSION")


def test_decode_pixel_bomb_png_rejected(large_dimension_png_bytes):
    """A real, valid PNG whose pixel count exceeds the cap is rejected
    before the full pixel buffer is materialized."""
    with pytest.raises(ImageTooLargeError):
        decode_image(large_dimension_png_bytes, "bomb.png")


# ---------------------------------------------------------------------------
# Read-time size cap (streamed, not buffered-then-checked)
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_read_upload_within_cap_accepts_small_upload():
    """A small upload under the cap is read through in full."""
    upload = FakeUploadFile(b"x" * 100)

    data = await read_upload_within_cap(upload)

    assert data == b"x" * 100


@pytest.mark.anyio
async def test_read_upload_within_cap_rejects_oversized_upload(monkeypatch):
    """The read is aborted the moment the running total exceeds the cap —
    never buffers the whole oversized payload first. The cap is monkeypatched
    to a tiny value so the test stays fast without a real 50MB fixture."""
    monkeypatch.setattr("app.services.decode.MAX_UPLOAD_BYTES", 10)
    upload = FakeUploadFile(b"x" * 1000, chunk_size=4)

    with pytest.raises(ImageTooLargeError):
        await read_upload_within_cap(upload)


# ---------------------------------------------------------------------------
# Filename sanitizer — anchored allowlist
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw_filename",
    ["DSC_0001.NEF", "my photo 1.jpg", "sunset-shot_final.png"],
)
def test_sanitize_filename_allows_safe_names(raw_filename):
    """Filenames matching the anchored allowlist pass through unchanged."""
    assert sanitize_filename(raw_filename) == raw_filename


def test_sanitize_filename_strips_path_traversal():
    """Path traversal in the filename never survives sanitization."""
    result = sanitize_filename("../../etc/passwd")

    assert "/" not in result
    assert ".." not in result


def test_sanitize_filename_strips_crlf():
    """Carriage-return/line-feed characters (log-injection vector) never
    survive sanitization."""
    result = sanitize_filename("evil\r\nSet-Cookie: pwned")

    assert "\r" not in result
    assert "\n" not in result


def test_sanitize_filename_strips_script_tag():
    """An HTML/script fragment in the filename never survives sanitization
    (defense in depth alongside the frontend's auto-escaped text-node render)."""
    result = sanitize_filename("<script>alert(1)</script>.jpg")

    assert "<" not in result
    assert ">" not in result


def test_sanitize_filename_falls_back_to_default_for_empty_input():
    """A missing/empty filename gets a safe default rather than an empty string."""
    assert sanitize_filename("") != ""
    assert sanitize_filename(None) != ""
