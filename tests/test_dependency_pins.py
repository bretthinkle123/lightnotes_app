"""Dependency pin-guard regression tests.

These lock in security-driven dependency floors so a regression (a lockfile
revert or an accidental downgrade) fails a test instead of silently
reintroducing a known-vulnerable version.

Pillow floor — CVE remediation (U-19/D2, debugging remediation role):
Pillow 12.2.0 carried five CVEs, four of them CVSS 7.5 HIGH availability-DoS
in the font/GD decoders (PYSEC-2026-2253 / -2254 / -2255 / -2256; plus the LOW
PYSEC-2026-2257). All five are fixed in 12.3.0, which trips the deploy gate's
>= 7.0 OSV CVSS floor back below the line. This guard asserts the *installed*
Pillow is at or above that CVE-clearing floor; it fails on the old 12.2.0 pin
and passes once the manifest + lockfile are bumped to 12.3.0.

cryptography floor — CVE remediation (U-19/D2, debugging remediation role):
cryptography 49.0.0 carried CVE-2026-69247 / PYSEC-2026-3552 /
GHSA-g6cj-pr64-35w5 at CVSS 8.2 HIGH — a Bleichenbacher oracle in PKCS#7
`EnvelopedData` decryption (`pkcs7_decrypt_der` / `_pem` / `_smime` reported
distinguishable errors and timings). Introduced in 44.0.0, fixed in 50.0.0.
This app calls none of those APIs — cryptography is transitive
(firebase-admin -> pyjwt[crypto] -> cryptography) and is used only for JWT
signature verification — but unreachable-today is not a durable defence on a
JWT-verification path, and the finding trips the deploy gate's >= 7.0 OSV CVSS
floor with no recorded waiver. The remediation is a lockfile-only bump (uv.lock
pins the transitive exactly, with hashes; cryptography is deliberately NOT
promoted into pyproject.toml's direct dependencies, because the app does not
import it). This guard asserts the *installed* cryptography is at or above the
CVE-clearing floor; it fails on the old 49.0.0 pin and passes once uv.lock is
bumped to 50.0.0 and synced.
"""

from importlib.metadata import version

from packaging.version import Version

# Lowest Pillow release that clears PYSEC-2026-2253/-2254/-2255/-2256/-2257.
PILLOW_CVE_CLEARING_FLOOR = Version("12.3.0")

# Lowest cryptography release that clears CVE-2026-69247 / PYSEC-2026-3552.
CRYPTOGRAPHY_CVE_CLEARING_FLOOR = Version("50.0.0")


def test_pillow_at_or_above_cve_clearing_floor():
    """The installed Pillow must be >= the version that closes the four HIGH
    (CVSS 7.5) font/GD-decoder CVEs, so the deploy gate's OSV CVSS floor stays
    green. Fails on 12.2.0 (the vulnerable pin), passes on 12.3.0+."""
    installed = Version(version("pillow"))

    assert installed >= PILLOW_CVE_CLEARING_FLOOR, (
        f"Pillow {installed} is below the CVE-clearing floor "
        f"{PILLOW_CVE_CLEARING_FLOOR} (PYSEC-2026-2253/-2254/-2255/-2256 are "
        f"CVSS 7.5 HIGH and trip the deploy gate's >= 7.0 OSV floor)."
    )


def test_cryptography_at_or_above_cve_clearing_floor():
    """The installed cryptography must be >= the version that closes the PKCS#7
    `EnvelopedData` Bleichenbacher oracle (CVSS 8.2 HIGH), so the deploy gate's
    OSV CVSS floor stays green. cryptography is transitive
    (firebase-admin -> pyjwt[crypto]), so this guard is the thing that catches a
    silent lockfile downgrade: nothing in pyproject.toml names the package.
    Fails on 49.0.0 (the vulnerable pin), passes on 50.0.0+."""
    installed = Version(version("cryptography"))

    assert installed >= CRYPTOGRAPHY_CVE_CLEARING_FLOOR, (
        f"cryptography {installed} is below the CVE-clearing floor "
        f"{CRYPTOGRAPHY_CVE_CLEARING_FLOOR} (CVE-2026-69247 / PYSEC-2026-3552 / "
        f"GHSA-g6cj-pr64-35w5 is CVSS 8.2 HIGH and trips the deploy gate's "
        f">= 7.0 OSV floor). Transitive via firebase-admin -> pyjwt[crypto]; "
        f"bump uv.lock, not pyproject.toml."
    )
