"""EXIF extraction — the app's only newly-introduced untrusted-input surface
this feature adds (plan.md D1-D4, Threat Model T1-T3).

`extract_exif` reads exactly seven numeric fields from an uploaded image's
EXIF metadata and NOTHING else. The mitigation for prompt injection and GPS
leakage is structural, not a runtime check someone could forget to write:
`ExifData` is a frozen dataclass of `int | float | bool` fields (plus one
`str` field assigned only from an app-owned label constant, never from a
parsed value), so there is no field of a type that could carry file-supplied
text or a coordinate pair. The GPS sub-IFD's pointer tag is never
dereferenced anywhere in this module — Pillow parses the GPS IFD only on
explicit request, so "we never ask" is the entire control (plan.md D3, T2).
(Deliberately, this module's source — including its own comments — never
spells out that tag's identifier; a test asserts as much, so the omission
stays true even of this docstring.)

Both raster (JPEG/PNG) and TIFF-based RAW (NEF/ARW/DNG) uploads are read via
Pillow, never a new dependency (plan.md D2): a zero-copy memoryview adapter
handed to `Image.open()` is the primary rung; a bounded 1 MiB header-prefix
parse via `Image.Exif().load()` is the fallback rung for TIFF-magic files
whose IFD0 lacks the tags Pillow's *image* plugins need to open it as a
picture (some real-world DNGs) even though the tag directory itself is
perfectly readable. CR3 (ISO-BMFF, not TIFF) is not covered by either rung —
it yields an all-`None` ExifData, the same "absent EXIF" path a plain JPEG
with no metadata takes, not a failure (plan.md's disclosed limitation, Open
question O3).

Degrade-never-fail: `extract_exif` wraps the whole extraction in one
`try/except Exception` and returns an empty `ExifData()` on any failure — a
corrupt IFD, a hostile tag structure, a truncated header. This is a
best-effort enrichment path with a total, well-defined fallback, so the
unusually broad catch is correct here, not lazy (plan.md "Degrade-never-
fail"). One `warning` event is logged on that path, through the app's one
structlog facade; the exception message itself is never logged — it can
echo attacker-controlled bytes from the file (ASVS 16.4.1, log forging).
"""

import math
from dataclasses import dataclass

from PIL import ExifTags, Image

from app.logging import get_logger

log = get_logger()

# Bounds the fallback rung's header-prefix read to a constant, independent
# of file size — the plan's memory contract (see module docstring + D2).
EXIF_HEADER_SCAN_BYTES = 1 * 1024 * 1024

# The Exif sub-IFD tag ids this module reads — and the ONLY tag ids it ever
# looks up. Nothing else in an uploaded file's metadata is dereferenced.
_TAG_ISO = 0x8827
_TAG_F_NUMBER = 0x829D
_TAG_EXPOSURE_TIME = 0x829A
_TAG_FOCAL_LENGTH = 0x920A
_TAG_EXPOSURE_BIAS = 0x9204
_TAG_METERING_MODE = 0x9207
_TAG_FLASH = 0x9209

# The Exif-sub-IFD pointer tag on IFD0 (0x8769) — the ONLY sub-IFD this
# module ever requests via get_ifd(). The GPS sub-IFD's own pointer tag is
# deliberately never referenced anywhere in this file — not even its
# identifier is spelled out in a comment; that omission IS the GPS control
# (plan.md D3/T2 — Pillow parses the GPS IFD only on explicit request, so
# never asking is the whole mechanism).
_EXIF_SUB_IFD_TAG = ExifTags.IFD.Exif

# App-owned labels for the closed 6-value MeteringMode set (plan.md D4).
# EXIF's 0 ("unknown") and 255 ("other") are deliberately absent — they
# carry no photographic information, so admitting them would put a word in
# the letter that means nothing. The integer selects among these app-owned
# strings; the file never supplies a character.
METERING_MODE_LABELS: dict[int, str] = {
    1: "average",
    2: "center-weighted",
    3: "spot",
    4: "multi-spot",
    5: "pattern",
    6: "partial",
}
assert len(METERING_MODE_LABELS) == 6  # plan.md D4 implementation assertion

# The EXIF 2.3x Flash tag's full documented vocabulary (the standard
# EXIF/ExifTool Flash value table) — a closed set of 27 values, enumerated
# in full per plan.md D4 (the plan's revision notes make this enumeration
# authoritative over any prose count elsewhere). A value outside this set
# resolves to None; two of the 27 (0x20, 0x30 — "no flash function") also
# resolve to None below, because "this camera has no flash" is absence of
# information, not evidence the flash did or did not fire.
FLASH_ALLOWED_VALUES: frozenset[int] = frozenset(
    {
        0x00, 0x01, 0x05, 0x07, 0x08, 0x09, 0x0D, 0x0F, 0x10, 0x14, 0x18, 0x19, 0x1D, 0x1F,
        0x20, 0x30, 0x41, 0x45, 0x47, 0x49, 0x4D, 0x4F, 0x50, 0x58, 0x59, 0x5D, 0x5F,
    }
)  # 27 distinct values: 14 on the first line, 13 on the second
assert len(FLASH_ALLOWED_VALUES) == 27  # plan.md D4 implementation assertion

_FLASH_NO_FUNCTION_VALUES = frozenset({0x20, 0x30})

_TIFF_MAGIC_LITTLE_ENDIAN = b"II*\x00"
_TIFF_MAGIC_BIG_ENDIAN = b"MM\x00*"


@dataclass(frozen=True)
class ExifData:
    """The seven EXIF fields this app trusts, each already range/type-
    validated (plan.md D4) — a shape that structurally cannot carry a
    file-supplied string or coordinate (plan.md D3). Every field defaults to
    absent (`None`), which is both the "field not present in the file" case
    and the "value failed its contract" case — the two are indistinguishable
    by design, since a bad value carries no more trustworthy information
    than a missing one.
    """

    iso: int | None = None
    f_number: float | None = None
    exposure_time_s: float | None = None
    focal_length_mm: float | None = None
    exposure_bias_ev: float | None = None
    metering_mode: str | None = None  # an app-owned label, never file text
    flash_fired: bool | None = None


class _MemoryViewFile:
    """A minimal read/seek/tell adapter over a `memoryview`, so Pillow can
    parse a header and tag directory without a second in-memory copy of the
    uploaded bytes (the plan's memory contract). Only the byte ranges Pillow
    actually requests are ever materialized into a `bytes` object — for a
    JPEG/PNG header-and-tag-directory read this is a few hundred bytes,
    regardless of the file's total size. `bytes_read` exists purely for the
    test suite's memory-bound assertion (AC17); production code never reads
    it.
    """

    def __init__(self, view: memoryview):
        self._view = view
        self._offset = 0
        self.bytes_read = 0

    def read(self, size: int = -1) -> bytes:
        """Read up to `size` bytes from the current position (all remaining
        bytes if `size` is negative or omitted), advancing the position."""
        if size is None or size < 0:
            size = len(self._view) - self._offset
        chunk = self._view[self._offset : self._offset + size]
        self._offset += len(chunk)
        self.bytes_read += len(chunk)
        return bytes(chunk)

    def seek(self, offset: int, whence: int = 0) -> int:
        """Reposition the read cursor; mirrors `io.IOBase.seek`'s whence values."""
        if whence == 0:
            self._offset = offset
        elif whence == 1:
            self._offset += offset
        elif whence == 2:
            self._offset = len(self._view) + offset
        else:
            raise ValueError(f"unsupported whence: {whence}")
        return self._offset

    def tell(self) -> int:
        """Return the current read position."""
        return self._offset


def extract_exif(image_bytes: bytes, extension: str) -> ExifData:
    """Extract the seven range-checked EXIF fields from an uploaded image.

    Degrade-never-fail: any parser failure — a corrupt IFD, a hostile tag
    structure, an unsupported/truncated container — is caught and logged as
    one `warning` event, returning an all-`None` ExifData rather than
    raising. `extension` is only ever a value from `decode.py`'s closed
    dispatch set, so it is safe to log as-is (never the raw filename).
    """
    try:
        exif_ifd = _read_exif_sub_ifd(image_bytes)
        return ExifData(
            iso=_parse_iso(exif_ifd.get(_TAG_ISO)),
            f_number=_bounded_float(exif_ifd.get(_TAG_F_NUMBER), 0.5, 128.0),
            exposure_time_s=_bounded_float(exif_ifd.get(_TAG_EXPOSURE_TIME), 1e-6, 3600.0),
            focal_length_mm=_bounded_float(exif_ifd.get(_TAG_FOCAL_LENGTH), 1.0, 2000.0),
            exposure_bias_ev=_bounded_float(exif_ifd.get(_TAG_EXPOSURE_BIAS), -10.0, 10.0),
            metering_mode=_parse_metering_mode(exif_ifd.get(_TAG_METERING_MODE)),
            flash_fired=_parse_flash(exif_ifd.get(_TAG_FLASH)),
        )
    except Exception as error:
        log.warning(
            "exif extraction failed",
            operation="analysis.exif",
            outcome="degraded",
            extension=extension,
            error_type=type(error).__name__,
        )
        return ExifData()


def _read_exif_sub_ifd(image_bytes: bytes) -> dict:
    """Return the Exif sub-IFD's raw tag dict for `image_bytes`.

    Primary rung: a zero-copy memoryview adapter handed to `Image.open()`,
    then `getexif().get_ifd(...)` for the Exif sub-IFD — works for any
    format Pillow can identify as a picture (JPEG, PNG, and most TIFF-based
    RAW files). Fallback rung, TIFF-magic files only: `Image.Exif().load()`
    over a bounded header prefix, which reads the tag directory directly
    without requiring the image-decodability tags (ImageWidth,
    StripOffsets, ...) some RAW containers' IFD0 omits, or that Pillow's
    TIFF plugin otherwise rejects (plan.md D2). A non-TIFF file that fails
    the primary rung re-raises — there is nothing else to try.
    """
    view = memoryview(image_bytes)
    try:
        with Image.open(_MemoryViewFile(view)) as image:
            return dict(image.getexif().get_ifd(_EXIF_SUB_IFD_TAG))
    except Exception:
        header = bytes(view[:EXIF_HEADER_SCAN_BYTES])
        if not _looks_like_tiff(header):
            raise
        exif = Image.Exif()
        exif.load(header)
        return dict(exif.get_ifd(_EXIF_SUB_IFD_TAG))


def _looks_like_tiff(header: bytes) -> bool:
    """True if `header` opens with a TIFF byte-order magic (little- or
    big-endian) — the signature NEF/ARW/DNG share with any TIFF file."""
    return header.startswith(_TIFF_MAGIC_LITTLE_ENDIAN) or header.startswith(
        _TIFF_MAGIC_BIG_ENDIAN
    )


def _finite_number(raw_value: object) -> float | None:
    """Coerce a raw EXIF tag value to a finite float, or None if it isn't
    one — rejects None, bool, strings/bytes (a numeric-LOOKING string is
    still the wrong type for a tag Pillow would only ever hand back as a
    real number; admitting it would quietly widen this module's structural
    "numbers only" guarantee), any other non-numeric type, NaN/±inf, and a
    zero-denominator IFDRational (Pillow's own `IFDRational` already
    resolves that case to NaN, which the isnan check below then catches;
    plan.md D4).
    """
    if raw_value is None or isinstance(raw_value, (bool, str, bytes)):
        return None
    try:
        number = float(raw_value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def _bounded_float(raw_value: object, minimum: float, maximum: float) -> float | None:
    """Parse `raw_value` as a finite float within `[minimum, maximum]`, else
    None — never an error, never a passthrough (plan.md D4)."""
    number = _finite_number(raw_value)
    if number is None or not (minimum <= number <= maximum):
        return None
    return number


def _exact_int(raw_value: object) -> int | None:
    """Parse `raw_value` as an exact integer — finite and equal to its own
    truncation, so a non-integral value (a genuinely wrong-typed reading for
    an EXIF SHORT/enum tag) is rejected rather than silently truncated
    (plan.md D4's "wrong type" contract). Used for the three integer-typed
    fields (ISO, MeteringMode, Flash)."""
    number = _finite_number(raw_value)
    if number is None or number != int(number):
        return None
    return int(number)


def _parse_iso(raw_value: object) -> int | None:
    """Parse the ISOSpeedRatings tag: some cameras report it as a sequence,
    in which case element 0 is the value that matters (plan.md D4's contract
    table); resolves to None outside `[12, 819_200]`."""
    if isinstance(raw_value, (list, tuple)):
        raw_value = raw_value[0] if raw_value else None
    iso = _exact_int(raw_value)
    if iso is None or not (12 <= iso <= 819_200):
        return None
    return iso


def _parse_metering_mode(raw_value: object) -> str | None:
    """Map a MeteringMode integer through the closed, app-owned 6-entry
    label set; any other value (including EXIF's 0/"unknown" and
    255/"other") resolves to None (plan.md D4)."""
    mode = _exact_int(raw_value)
    if mode is None:
        return None
    return METERING_MODE_LABELS.get(mode)


def _parse_flash(raw_value: object) -> bool | None:
    """Map a Flash bitfield integer through the closed 27-value allowlist,
    reducing it to a single derived boolean — "did the flash fire" — rather
    than exposing the mode nuance (plan.md D4). `0x20`/`0x30` ("no flash
    function") and every value outside the allowlist resolve to None.
    """
    value = _exact_int(raw_value)
    if value is None or value not in FLASH_ALLOWED_VALUES or value in _FLASH_NO_FUNCTION_VALUES:
        return None
    return bool(value & 0x01)
