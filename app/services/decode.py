"""Image decode + upload-validation layer — the only module that hands
untrusted upload bytes to a native image decoder (Pillow, rawpy/LibRaw).

Two guards are enforced BEFORE bytes reach a native decoder — the STRIDE
Tampering mitigation's enabling condition (plan.md Threat Model): a
read-time byte-size cap (``read_upload_within_cap``) and a header-based
pixel-count cap (checked from the decoder's own size metadata before the
expensive decode/demosaic step runs). This bounds the native-parser attack
surface (decompression bombs, memory exhaustion) at the boundary, not after
the decoder has already done unbounded work.
"""

import io
import re
import warnings
from dataclasses import dataclass

import numpy as np
import rawpy
from PIL import Image, UnidentifiedImageError

from app.services.exif import ExifData, extract_exif
from app.services.metrics import FullResMetrics, compute_full_res_metrics

# 50 MB, enforced while streaming the read — never buffer more than this
# before rejecting an oversized upload.
MAX_UPLOAD_BYTES = 50 * 1024 * 1024

# Pixel-count cap shared by both decode paths (checked from header/size
# metadata before the full pixel buffer is materialized).
MAX_IMAGE_PIXELS = 100_000_000

# The AGGREGATE metrics (exposure, contrast, white balance) run on a
# downscaled array — bounds CPU/RAM for that pass regardless of the source
# image's size. Sharpness and clipping are the two exceptions (plan.md Part
# 3): they run on full-resolution pixels instead, under their OWN separate,
# constant memory bound (tiles + chunked row bands — see
# app/services/metrics.py::compute_full_res_metrics), not this downscale.
TARGET_LONG_EDGE_PX = 1024

RAW_EXTENSIONS = {"nef", "cr3", "arw", "dng"}
RASTER_EXTENSIONS = {"jpg", "jpeg", "png"}

# Anchored allowlist over the smallest viable charset for a display-safe
# filename — matches the plan's Threat Model validation contract exactly.
_SAFE_FILENAME_PATTERN = re.compile(r"^[A-Za-z0-9._ \-]{1,120}$")
_DEFAULT_SAFE_FILENAME = "upload"

# Defense in depth alongside the explicit _reject_if_over_pixel_cap check
# below — also caps Pillow's own internal decompression-bomb guard globally.
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


class UnsupportedImageError(ValueError):
    """Corrupt, truncated, or unrecognized-format upload bytes.

    Maps to a 415/422 error envelope at the route layer — the underlying
    decoder exception is never forwarded to the client, only logged
    server-side.
    """


class ImageTooLargeError(ValueError):
    """The upload exceeded the byte-size cap or the decoded pixel-count cap.

    Maps to a 413/422 error envelope at the route layer.
    """


@dataclass(frozen=True)
class DecodedImage:
    """A decoded, downscaled RGB pixel array ready for the metrics pass, plus
    the full-resolution sharpness/clipping figures measured before the
    downscale ran (plan.md Part 3) — carried here rather than changing
    `compute_metrics`'s required signature (2 app/ call sites vs. 19 test
    call sites that legitimately mean "compute everything from this array").

    `exif` (feature-5, plan.md D1) is the same pattern applied a second
    time: a derived record carried alongside the pixels rather than a
    second call both `/analyze` and the re-run path would otherwise have to
    make. `extract_exif` never raises (its own degrade-never-fail contract,
    app/services/exif.py), so this field is always present, even when every
    one of its inner values is `None`.
    """

    rgb: np.ndarray
    source_extension: str
    full_res: FullResMetrics
    exif: ExifData


def sanitize_filename(raw_filename: str | None) -> str:
    """Reduce an untrusted upload filename to a safe basename for display/logging.

    Strips any directory component and non-printable characters, then checks
    the remainder against an anchored allowlist. Anything that fails — path
    traversal (``../../etc``), CRLF (log-injection), an HTML/script fragment —
    falls back to a fixed default instead of being echoed to the UI or a log
    line. This filename is never sent to Claude (kept out of the prompt
    entirely per the plan).
    """
    if not raw_filename:
        return _DEFAULT_SAFE_FILENAME
    basename = raw_filename.replace("\\", "/").rsplit("/", 1)[-1]
    basename = "".join(character for character in basename if character.isprintable())
    if _SAFE_FILENAME_PATTERN.match(basename):
        return basename
    return _DEFAULT_SAFE_FILENAME


def extension_of(filename: str) -> str:
    """Return the lowercase extension (no leading dot), or "" if there is none."""
    if "." not in filename:
        return ""
    return filename.rsplit(".", 1)[-1].lower()


async def read_upload_within_cap(upload_file) -> bytes:
    """Stream an upload's bytes, aborting the read the moment the running
    total would exceed MAX_UPLOAD_BYTES.

    Reading in bounded chunks and checking the running total is the
    read-time enforcement the plan requires — an oversized file is rejected
    without ever being fully buffered in memory.
    """
    chunks: list[bytes] = []
    total_bytes_read = 0
    chunk_size = 1024 * 1024
    while True:
        chunk = await upload_file.read(chunk_size)
        if not chunk:
            break
        total_bytes_read += len(chunk)
        if total_bytes_read > MAX_UPLOAD_BYTES:
            raise ImageTooLargeError(
                f"Upload exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit."
            )
        chunks.append(chunk)
    return b"".join(chunks)


def decode_image(image_bytes: bytes, filename: str) -> DecodedImage:
    """Decode upload bytes into a downscaled RGB array, plus the
    full-resolution sharpness/clipping figures measured before the downscale.

    Dispatches by file extension: RAW formats (NEF/CR3/ARW/DNG) via
    rawpy/LibRaw, JPEG/PNG via Pillow. Any decode failure — corrupt bytes, an
    unsupported extension, or a pixel-bomb — raises one of this module's
    domain errors instead of letting the native decoder's exception (or a
    crash) reach the caller.

    `compute_full_res_metrics` runs on the full-resolution `rgb` array BEFORE
    `_downscale` — sharpness (high-frequency detail) and clipping (small
    blown speculars) are exactly the signal a downscale destroys (plan.md
    Part 3). It runs under its own constant, source-size-independent memory
    bound (tiles + chunked row bands — see app/services/metrics.py), so this
    does not reopen the memory guard `_downscale` exists for. The full-res
    `rgb` local goes out of scope once this function returns: compute, keep
    the numbers, drop the pixels.

    `extract_exif` (feature-5, plan.md D1) runs once here too, against the
    SAME `image_bytes`/`extension` this function already has in hand — no
    second read of the upload, no second extension dispatch. It is called
    unconditionally and never wrapped in a try/except here: its own
    degrade-never-fail contract (app/services/exif.py) already guarantees
    it cannot raise, so a second safety net at this call site would be dead
    defensiveness, not a real guard.
    """
    extension = extension_of(filename)
    if extension in RAW_EXTENSIONS:
        rgb = _decode_raw(image_bytes)
    elif extension in RASTER_EXTENSIONS:
        rgb = _decode_raster(image_bytes)
    else:
        raise UnsupportedImageError(f"Unsupported file type: '{extension or 'unknown'}'.")
    full_res = compute_full_res_metrics(rgb)
    exif = extract_exif(image_bytes, extension)
    return DecodedImage(
        rgb=_downscale(rgb), source_extension=extension, full_res=full_res, exif=exif
    )


def _reject_if_over_pixel_cap(width: int, height: int) -> None:
    """Raise ImageTooLargeError if width*height exceeds MAX_IMAGE_PIXELS.

    Called from header/size metadata BEFORE the expensive decode/demosaic
    step, so a pixel-bomb never reaches full pixel-buffer materialization.
    """
    if width * height > MAX_IMAGE_PIXELS:
        raise ImageTooLargeError(
            f"Image exceeds the {MAX_IMAGE_PIXELS:,} pixel cap ({width}x{height})."
        )


def _decode_raw(image_bytes: bytes) -> np.ndarray:
    """Decode RAW bytes (NEF/CR3/ARW/DNG) via rawpy/LibRaw into an RGB array."""
    try:
        with rawpy.imread(io.BytesIO(image_bytes)) as raw:
            _reject_if_over_pixel_cap(raw.sizes.width, raw.sizes.height)
            return raw.postprocess()
    except rawpy.LibRawError as error:
        raise UnsupportedImageError(f"Could not decode RAW image: {error}") from error


def _decode_raster(image_bytes: bytes) -> np.ndarray:
    """Decode JPEG/PNG bytes via Pillow into an RGB array."""
    try:
        # Pillow's own MAX_IMAGE_PIXELS guard (set at module import) would
        # otherwise emit a DecompressionBombWarning here even though
        # _reject_if_over_pixel_cap below already enforces the same cap
        # deterministically — suppress the redundant warning, not the guard.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(image_bytes)) as image:
                width, height = image.size
                _reject_if_over_pixel_cap(width, height)
                return np.array(image.convert("RGB"))
    except ImageTooLargeError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
        raise UnsupportedImageError(f"Could not decode image: {error}") from error


def _downscale(rgb: np.ndarray, target_long_edge_px: int = TARGET_LONG_EDGE_PX) -> np.ndarray:
    """Downscale an RGB array so neither edge exceeds target_long_edge_px.

    Bounds CPU/RAM for the AGGREGATE metric pass (exposure, contrast, white
    balance) regardless of the source image's native resolution. Sharpness
    and clipping no longer run on this downscaled array (plan.md Part 3) —
    they are measured on full-resolution pixels by `compute_full_res_metrics`
    before this function is ever called.
    """
    height, width = rgb.shape[:2]
    long_edge = max(height, width)
    if long_edge <= target_long_edge_px:
        return rgb
    scale = target_long_edge_px / long_edge
    new_width, new_height = max(1, round(width * scale)), max(1, round(height * scale))
    resized = Image.fromarray(rgb).resize((new_width, new_height), Image.LANCZOS)
    return np.array(resized)
