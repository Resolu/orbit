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

#: Version of the Orbit SDK contract shipped by the Core (``orbit.sdk``) —
#: SDK 1.13.0 since prompt 15-10 (1.1.0 capabilities 05-01, 1.2.0 access
#: requests 05-03, 1.3.0 tools 06-01, 1.4.0 api routes 07-01, 1.5.0 MCP
#: exposure 08-01, 1.6.0 MCP consumption + secrets 08-02, 1.7.0 notification
#: emission 09-01, 1.8.0 action requests 09-02, 1.9.0 SecretValue +
#: get_secret 11-01, 1.10.0 web view declaration 15-02, 1.11.0 view actions
#: 15-06, 1.12.0 view publication 15-07, 1.13.0 config write 15-10;
#: SemVer, DEC-P10/SDK-005); kept in
#: sync with ``sdk/pyproject.toml``. This default feeds MANIFEST-003, so a
#: stale value would reject legitimate ``sdk.min`` requirements.
ORBIT_SDK_VERSION: str = "1.13.0"

__all__ = [
    "ORBIT_CORE_VERSION",
    "ORBIT_SDK_VERSION",
]
