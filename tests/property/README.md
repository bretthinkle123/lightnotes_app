# tests/property/

Hypothesis property-based tests for the boundary-input functions in
`app/services/decode.py`.

## Modules

| File / module | Responsibility |
|---|---|
| `__init__.py` | Package marker. |
| `test_decode_properties.py` | Fuzzes `sanitize_filename` and `extension_of` (`app/services/decode.py`) with generated adversarial strings (control characters, unicode, empty, very long, mixed) — asserting the safety invariant (output either matches the anchored safe-filename allowlist or falls back to the fixed default; never a path separator, NUL byte, or CR/LF in the output) holds over the input domain, not just the hand-picked examples in `tests/test_decode.py`. |

## Relationships

Complements `tests/test_decode.py`'s example-based tests on the same functions:
`test_decode.py` proves specific known-adversarial cases (path traversal, CRLF, a
script tag) are handled; this directory proves the invariant holds universally via
generated inputs (500 examples per property, per `.pipeline/test-quality.json`'s
falsifiability record).
