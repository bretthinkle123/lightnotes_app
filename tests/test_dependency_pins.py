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
"""

from importlib.metadata import version

from packaging.version import Version

# Lowest Pillow release that clears PYSEC-2026-2253/-2254/-2255/-2256/-2257.
PILLOW_CVE_CLEARING_FLOOR = Version("12.3.0")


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
