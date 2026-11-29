"""Version constants of the Orbit Core and SDK (arch. 18 §1, DEC-P10).

SemVer 2.0.0 applies to four version families: the Core, the SDK, plugins
and capability contracts. The Core declares here the two versions it ships
with; they feed the compatibility control of the manifest validation
(prompt 02-01, control 3, MANIFEST-003) and will feed the discovery API in
later prompts.

Keep these constants in sync with the ``version`` fields of
``core/pyproject.toml`` and ``sdk/pyproject.toml``.
"""

from __future__ import annotations

#: Version of the Orbit Core (the product itself).
ORBIT_CORE_VERSION: str = "0.1.0"

#: Version of the Orbit SDK contract shipped by the Core (``orbit.sdk``).
ORBIT_SDK_VERSION: str = "0.1.0"

__all__ = [
    "ORBIT_CORE_VERSION",
    "ORBIT_SDK_VERSION",
]
