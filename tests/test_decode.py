"""Unit tests for the decode layer (app/services/decode.py).

Covers T2 / AC1 + AC6: JPEG/PNG decode via Pillow, RAW decode via rawpy,
downscale-to-1024, the read-time size cap, the pixel-bomb cap, corrupt-input
handling, and the filename sanitizer's anchored allowlist.
"""

import io

import numpy as np
import pytest
import rawpy
from PIL import Image

from app.services.decode import (
    ImageTooLargeError,
    UnsupportedImageError,
    decode_image,
    read_upload_within_cap,
    sanitize_filename,
)
from app.services.exif import ExifData
from app.services.metrics import FullResMetrics, compute_metrics
from app.services.recipe import _build_user_prompt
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


# ---------------------------------------------------------------------------
# Part 3 (T4): full-resolution metrics are computed BEFORE the downscale and
# carried on DecodedImage.full_res (plan.md Decision — carry on DecodedImage
# rather than change compute_metrics' required signature)
# ---------------------------------------------------------------------------


def _fine_checkerboard_png_bytes(size: int = 2048, cell: int = 1) -> bytes:
    """A single-pixel-period checkerboard at exactly 2x TARGET_LONG_EDGE_PX
    (2048 -> 1024, an exact halving) — the signal an exact-2x downscale
    destroys completely (every 2x2 source block averages to a uniform
    mid-gray, since it always contains 2 black + 2 white pixels) and a
    full-resolution tile pass preserves in full."""
    row_indices, col_indices = np.indices((size, size))
    pattern = (((row_indices // cell) + (col_indices // cell)) % 2) * 255
    gray = pattern.astype(np.uint8)
    rgb = np.stack([gray, gray, gray], axis=-1)
    buffer = io.BytesIO()
    Image.fromarray(rgb).save(buffer, format="PNG")
    return buffer.getvalue()


def _speckled_highlight_png_bytes(
    size: int = 2048, stride: int = 16, base_gray: int = 118
) -> tuple[bytes, int, int]:
    """A `size`x`size` mid-gray PNG at exactly a 2x TARGET_LONG_EDGE_PX
    (2048 -> 1024, an exact halving) with isolated single-pixel highlights
    (L=255) on a stride grid — small enough that the downscale's lowpass
    blending pulls each one back below the highlight-clip threshold, while an
    exact full-resolution census still counts them individually. Returns
    (png_bytes, placed_pixel_count, total_pixel_count).
    """
    array = np.full((size, size, 3), base_gray, dtype=np.uint8)
    array[::stride, ::stride] = 255
    placed_pixel_count = int(np.count_nonzero(array[::stride, ::stride, 0] == 255))
    buffer = io.BytesIO()
    Image.fromarray(array).save(buffer, format="PNG")
    return buffer.getvalue(), placed_pixel_count, size * size


def test_decode_image_populates_full_res_metrics(tiny_png_bytes):
    """DecodedImage carries a full_res field — a FullResMetrics instance with
    finite values — computed as part of every decode_image call."""
    result = decode_image(tiny_png_bytes, "photo.png")

    assert isinstance(result.full_res, FullResMetrics)
    assert np.isfinite(result.full_res.lap_var)
    assert np.isfinite(result.full_res.clipped_highlights_pct)
    assert np.isfinite(result.full_res.clipped_shadows_pct)


def test_full_res_lap_var_far_exceeds_the_downscaled_measurement():
    """AC21 — the regression test for the whole change: a fine checkerboard's
    lap_var measured on full-resolution pixels (decoded.full_res.lap_var) is
    MATERIALLY higher than the same value measured on the downscaled array
    (compute_metrics(decoded.rgb).lap_var, the pre-Part-3 measurement path
    via compute_metrics' full_res=None fallback). Fails on pre-Part-3 code:
    DecodedImage had no full_res field at all."""
    checkerboard_bytes = _fine_checkerboard_png_bytes()

    decoded = decode_image(checkerboard_bytes, "checkerboard.png")
    full_res_lap_var = decoded.full_res.lap_var
    downscaled_lap_var = compute_metrics(decoded.rgb).lap_var

    # The exact-2x downscale averages every 2x2 source block (always 2 black
    # + 2 white pixels for a 1px-period checkerboard) to a uniform mid-gray —
    # the downscaled measurement should be at (or extremely near) zero, while
    # the full-res measurement stays large. Asserted directly rather than
    # only as a ratio, since a near-zero denominator makes a bare ratio
    # explode regardless of how "materially higher" the numerator really is.
    assert downscaled_lap_var < 1.0, (
        f"expected the downscaled measurement to collapse toward zero, got {downscaled_lap_var}"
    )
    assert full_res_lap_var > 1000.0, (
        f"expected the full-res measurement to stay large, got {full_res_lap_var}"
    )
    ratio = full_res_lap_var / max(downscaled_lap_var, 1e-9)
    assert ratio > 5.0, (
        f"expected full-res lap_var ({full_res_lap_var}) to far exceed the "
        f"downscaled measurement ({downscaled_lap_var}), got ratio {ratio}"
    )


def test_small_speculars_survive_the_full_res_clipping_census():
    """AC22 — the regression test for clipping: scattered single-pixel
    highlights (~0.3-0.7% of pixels) are counted exactly on full-resolution
    pixels, but the SAME image's downscaled measurement rounds to 0.0 at the
    prompt's %.1f precision — downscaling systematically undercounts small
    blown speculars. Fails on pre-Part-3 code: no full_res field at all."""
    speckled_bytes, placed_pixel_count, total_pixel_count = _speckled_highlight_png_bytes()
    expected_full_res_pct = 100.0 * placed_pixel_count / total_pixel_count

    decoded = decode_image(speckled_bytes, "speckled.png")
    full_res_pct = decoded.full_res.clipped_highlights_pct
    downscaled_metrics = compute_metrics(decoded.rgb)
    downscaled_pct = downscaled_metrics.clipped_highlights_pct

    assert full_res_pct == pytest.approx(expected_full_res_pct, rel=0.05)
    assert full_res_pct >= 0.05, "the full-res figure must clear the %.1f precision floor"
    assert downscaled_pct < 0.05, (
        "the downscaled measurement should have rounded away the scattered speculars"
    )

    # The figure must actually survive into the rendered prompt line, not
    # just exist as a Python float (plan.md AC22 — the %.1f precision floor).
    metrics_with_full_res = compute_metrics(decoded.rgb, full_res=decoded.full_res)
    prompt = _build_user_prompt(metrics_with_full_res, "auto", "auto", "auto")
    assert f"clipped_highlights={full_res_pct:.1f}%" in prompt
    assert "clipped_highlights=0.0%" not in prompt


# ---------------------------------------------------------------------------
# feature-5 T2 — DecodedImage.exif, populated on both decode paths (AC12/AC13)
# ---------------------------------------------------------------------------


def test_decode_populates_exif_on_the_raster_path(full_exif_jpeg_bytes):
    """AC8 (wiring half): decode_image carries a fully-populated ExifData on
    DecodedImage.exif for a JPEG upload, extracted via the same bytes/
    extension decode_image already has in hand — no second read of the
    upload, no second dispatch."""
    result = decode_image(full_exif_jpeg_bytes, "photo.jpg")

    assert result.exif.iso == 400
    assert result.exif.metering_mode == "center-weighted"
    assert result.exif.flash_fired is True


def test_decode_populates_exif_on_the_raw_path(monkeypatch, raw_shaped_tiff_bytes):
    """AC9 (wiring half): decode_image carries a fully-populated ExifData on
    the RAW dispatch path too. Pixel decode is monkeypatched (rawpy needs a
    genuine RAW bitstream — see this file's RAW fixture note), but the
    EXIF extraction runs for real against `raw_shaped_tiff_bytes` — the
    same TIFF-shaped bytes app/services/exif.py's fallback rung is tested
    against directly in tests/test_exif.py."""
    monkeypatch.setattr(
        "app.services.decode.rawpy.imread", lambda file_obj: _FakeRawPy(64, 48)
    )

    result = decode_image(raw_shaped_tiff_bytes, "photo.nef")

    assert result.source_extension == "nef"
    assert result.exif.iso == 400
    assert result.exif.f_number == pytest.approx(2.8)
    assert result.exif.metering_mode == "center-weighted"


def test_decode_with_no_exif_yields_all_none(tiny_jpeg_bytes):
    """AC12: absent EXIF is the normal case — decode_image still returns a
    fully-populated DecodedImage, just with an empty exif record."""
    result = decode_image(tiny_jpeg_bytes, "photo.jpg")

    assert result.exif == ExifData()
    assert result.rgb.ndim == 3


def test_decode_unaffected_when_exif_extraction_raises_internally(monkeypatch, tiny_jpeg_bytes):
    """AC13: a failure deep inside EXIF extraction degrades to an empty
    ExifData (app/services/exif.py's own degrade-never-fail contract) and
    leaves decode_image's other work — the decoded pixels and the full-res
    sharpness/clipping pass — completely unaffected. Patches
    app.services.exif._read_exif_sub_ifd (not decode.py's own call site) so
    this proves the INTEGRATION of exif.py's existing guarantee through
    decode.py, rather than adding a second, redundant safety net here."""
    import app.services.exif as exif_module

    baseline = decode_image(tiny_jpeg_bytes, "photo.jpg")

    def _raise(*_args, **_kwargs):
        raise RuntimeError("simulated hostile IFD parse failure")

    monkeypatch.setattr(exif_module, "_read_exif_sub_ifd", _raise)

    result = decode_image(tiny_jpeg_bytes, "photo.jpg")

    assert result.exif == ExifData()
    assert result.rgb.shape == baseline.rgb.shape
    assert np.array_equal(result.rgb, baseline.rgb)
    assert isinstance(result.full_res, FullResMetrics)
    assert np.isfinite(result.full_res.lap_var)
