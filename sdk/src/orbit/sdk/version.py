"""Version of the ``orbit.sdk`` package (SDK-005, DEC-P10, arch. 18 §1).

The SDK is versioned in SemVer 2.0.0 **independently of the Core**:
``MAJOR`` = breaking change, ``MINOR`` = backward-compatible addition,
``PATCH`` = fix. The Core's manifest compatibility control (MANIFEST-003)
compares ``sdk.min`` against this version. Keep in sync with the
``version`` field of ``sdk/pyproject.toml``.
"""

from __future__ import annotations

#: Current SemVer of the public ``orbit.sdk`` contract.
SDK_VERSION: str = "1.11.0"

__all__ = ["SDK_VERSION"]
