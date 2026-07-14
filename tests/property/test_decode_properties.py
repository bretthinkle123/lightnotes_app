"""Property-based tests for the boundary-input functions in
app/services/decode.py (AC6's validation-contract input, decode.py's
docstring: "the only module that hands untrusted upload bytes to a native
image decoder").

`sanitize_filename` is exactly the kind of pure function with a non-trivial
input domain test-conventions calls out for fuzzing: it takes an arbitrary
attacker-controlled string and must uphold an invariant regardless of what
that string contains — not just on the hand-picked examples in
tests/test_decode.py (path traversal, CRLF, a script tag). Hypothesis
generates thousands of adversarial strings (control characters, unicode,
empty, very long, mixed) to check the invariant holds universally, not just
on the examples someone thought to write.
"""

import string

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.decode import (
    _DEFAULT_SAFE_FILENAME,
    _SAFE_FILENAME_PATTERN,
    extension_of,
    sanitize_filename,
)

# ---------------------------------------------------------------------------
# sanitize_filename — the core safety invariant
# ---------------------------------------------------------------------------


@given(st.text(max_size=500))
@settings(max_examples=500)
def test_sanitize_filename_output_always_safe_or_the_default(raw_filename):
    """For ANY input string (arbitrary unicode, control chars, empty,
    adversarial), the output either matches the anchored safe-filename
    allowlist exactly or falls back to the fixed default — never something
    in between (no partial sanitization, no unsanitized passthrough)."""
    result = sanitize_filename(raw_filename)

    assert result == _DEFAULT_SAFE_FILENAME or _SAFE_FILENAME_PATTERN.match(result)


@given(st.text(max_size=500))
@settings(max_examples=500)
def test_sanitize_filename_never_contains_path_separators_or_control_chars(raw_filename):
    """Regardless of input, the sanitized output can never carry a path
    separator, a NUL byte, or a CR/LF (log-injection / traversal / injection
    sink invariant) — a stronger, universally-quantified form of the
    hand-picked traversal/CRLF/script-tag examples in test_decode.py."""
    result = sanitize_filename(raw_filename)

    assert "/" not in result
    assert "\\" not in result
    assert "\r" not in result
    assert "\n" not in result
    assert "\x00" not in result


@given(st.text(alphabet=string.printable, max_size=200))
@settings(max_examples=300)
def test_sanitize_filename_is_idempotent(raw_filename):
    """Sanitizing an already-sanitized filename is a no-op — re-running the
    sanitizer on its own output never changes or further-degrades it (a
    stability invariant a display/logging call site can rely on)."""
    once = sanitize_filename(raw_filename)
    twice = sanitize_filename(once)

    assert once == twice


# ---------------------------------------------------------------------------
# extension_of — a total function over arbitrary strings
# ---------------------------------------------------------------------------


@given(st.text(max_size=200))
@settings(max_examples=300)
def test_extension_of_never_raises_and_is_always_lowercase(filename):
    """extension_of must be total over any string (it runs on untrusted
    upload filenames before any format check) and its result, when
    non-empty, is always lowercase — decode_image's RAW/RASTER_EXTENSIONS
    membership checks assume this."""
    extension = extension_of(filename)

    assert extension == extension.lower()
