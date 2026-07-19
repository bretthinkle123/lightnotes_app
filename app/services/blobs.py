"""Local blob storage for uploaded photos — the only module that builds or
writes a filesystem path for a stored photo.

**Path construction is the path-traversal mitigation, by construction**
(plan.md "Blob storage"): `blob_path()` builds every path component from
server-controlled values only — a verified `owner_uid`, a server-generated
UUID4 `photo_id`, and an extension drawn from `app/services/decode.py`'s own
allowlist. The user's original filename is never a parameter here and never
becomes a path component — it lives only as display metadata
(`photos.display_filename`, `app/services/photos.py`). A filename of
``../../../../etc/passwd`` cannot influence this path because this module
never reads it at all (AC27).
"""

import os
import re
import shutil
import uuid
from pathlib import Path

from app.services.decode import RASTER_EXTENSIONS, RAW_EXTENSIONS

# Mirrors decode.py's own allowlist rather than maintaining a second,
# independently-drifting copy — the only extensions a successfully decoded
# image can ever carry, so this is the same set decode.py already enforces
# before a blob is ever considered for storage.
ALLOWED_EXTENSIONS = RAW_EXTENSIONS | RASTER_EXTENSIONS

_BLOB_DIR_ENV_VAR = "LIGHTNOTES_BLOB_DIR"
_DEFAULT_BLOB_DIR = "var/photos"

# A verified Firebase `uid` is checked for `exp`/`aud`/`iss`/`sub` shape by
# `app/auth/firebase.py`, but NOT for character content — `sub` has no
# charset restriction in firebase-admin's own validation (confirmed by
# reading `_JWTVerifier.verify`: only non-empty and <=128 chars are
# enforced). Since emulator tokens are unsigned (plan.md's accepted risk:
# anyone reaching the emulator can mint a token for any uid), a locally
# forged token could carry a path-traversal-shaped `sub`
# (e.g. "../../../etc"). This anchored allowlist is the belt-and-suspenders
# fix: `owner_uid` must look like a plausible identifier BEFORE it becomes a
# directory name, closing a gap plan.md's "owner_uid is server-controlled"
# framing did not explicitly address in relation to the loopback-attacker
# extension of its own accepted risk.
_SAFE_OWNER_UID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class InvalidExtensionError(ValueError):
    """Raised when an extension outside `ALLOWED_EXTENSIONS` is passed to
    `blob_path()` — defense in depth; `decode.py` should never hand this
    module anything else."""


class InvalidOwnerUidError(ValueError):
    """Raised when `owner_uid` is not a plausible identifier shape — see
    this module's `_SAFE_OWNER_UID_PATTERN` note for why this check exists
    even though `owner_uid` is nominally "verified"."""


def _blob_root() -> Path:
    """Resolve the configured blob storage root, defaulting to
    `var/photos`. Ordinary filesystem config, not a credential, so it is
    read directly from the environment (mirrors `LIGHTNOTES_DB_PATH`'s
    precedent in `app/db/__init__.py`)."""
    return Path(os.environ.get(_BLOB_DIR_ENV_VAR, _DEFAULT_BLOB_DIR))


def new_photo_id() -> str:
    """Generate a server-controlled photo id — UUID4, never client-supplied."""
    return str(uuid.uuid4())


def blob_path(owner_uid: str, photo_id: str, extension: str) -> Path:
    """Build the on-disk path for a photo blob from server-controlled
    components ONLY.

    Args:
        owner_uid: The verified caller's Firebase uid (`Claims.uid`).
        photo_id: A server-generated UUID4 — never client-supplied.
        extension: The extension `app/services/decode.py` actually used to
            decode this upload (`DecodedImage.source_extension`) — always a
            member of `ALLOWED_EXTENSIONS` for a successfully decoded image.

    Returns:
        `<blob root>/<owner_uid>/<photo_id>.<extension>`.

    Raises:
        InvalidOwnerUidError: `owner_uid` is not an identifier-shaped string.
        InvalidExtensionError: `extension` is outside the decoder's allowlist.
    """
    if not _SAFE_OWNER_UID_PATTERN.match(owner_uid):
        raise InvalidOwnerUidError(f"'{owner_uid}' is not a valid owner uid shape")
    if extension not in ALLOWED_EXTENSIONS:
        raise InvalidExtensionError(f"'{extension}' is not an allowed photo extension")
    return _blob_root() / owner_uid / f"{photo_id}.{extension}"


def write_blob(path: Path, data: bytes) -> None:
    """Atomically write `data` to `path`.

    Writes to a sibling temp file first, then `os.replace`s it into place —
    a reader can never observe a partially-written file, and a crash
    mid-write never leaves a truncated blob at the final path (plan.md
    "Backend — POST /analyze": "the blob is written first (temp file →
    os.replace, atomic)").
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.tmp-{uuid.uuid4().hex}")
    try:
        temp_path.write_bytes(data)
        os.replace(temp_path, path)
    except OSError:
        temp_path.unlink(missing_ok=True)
        raise


def delete_blob(path: Path) -> None:
    """Remove a blob file if it exists.

    Used by the fail-closed rollback path (a `photos`/`results` row-commit
    failure unlinks the just-written blob) and by delete-photo
    (`app/routes/photos.py`). Idempotent: a missing file is not an error,
    so a retried delete after a partial failure never raises.
    """
    path.unlink(missing_ok=True)


def owner_blob_directory(owner_uid: str) -> Path:
    """Return the directory holding ALL of `owner_uid`'s blobs —
    `<blob root>/<owner_uid>/`. Used only by delete-account's cascade
    (`app/routes/account.py`); applies the SAME owner-uid-shape validation
    `blob_path()` does, since this also becomes a directory name.

    Raises:
        InvalidOwnerUidError: `owner_uid` is not an identifier-shaped string.
    """
    if not _SAFE_OWNER_UID_PATTERN.match(owner_uid):
        raise InvalidOwnerUidError(f"'{owner_uid}' is not a valid owner uid shape")
    return _blob_root() / owner_uid


def delete_owner_directory(owner_uid: str) -> None:
    """Remove an owner's entire blob directory, if it exists — the
    delete-account cascade's blob step (plan.md "Deletion cascade": blob
    files are "not covered by any FK — which is why it is listed").

    Idempotent for the "already gone" case (a retried delete-account after
    a successful-but-unacknowledged first attempt): a missing directory is
    not an error. Any OTHER failure (e.g. a permission error) is deliberately
    NOT swallowed here — it propagates so the caller can log it and return a
    safe 500, matching plan.md's "a rmtree ... failure after the commit
    logs at error and returns 500; the retry is idempotent."
    """
    try:
        shutil.rmtree(owner_blob_directory(owner_uid))
    except FileNotFoundError:
        pass
