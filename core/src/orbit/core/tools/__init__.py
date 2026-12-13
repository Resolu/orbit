"""Tool system of the Core (prompt 06-01, arch. 14).

A tool is a capability of ``kind: tool`` in the three-registry model
(arch. 11): the :class:`~orbit.core.permissions.capabilities.CapabilityRegistry`
keeps the declared contract and the availability (one truth for one
lifecycle), while the components here add the tool-specific halves:

- :class:`~orbit.core.tools.registry.ToolRegistry` — the persistent
  inventory of the tool-specific contract fields (risk, forced audit,
  default timeout), keyed by the canonical reference
  ``tool:<provider>:<name>@<major>``;
- :class:`~orbit.core.tools.manager.ToolManager` — the access engine:
  registration on behalf of the **verified** provider (PERM-004),
  discovery with the caller's authorization state (ARCH-004), the
  CORE-006 invocation sequence (delegated to the PermissionManager and
  the shared capability pipeline — never re-implemented here) and the
  ``recommends.tools`` suggestions (a suggestion creates no right,
  PERM-002).
"""

from __future__ import annotations

from orbit.core.tools.manager import ToolManager
from orbit.core.tools.models import (
    ToolMetadata,
    ToolRecord,
    ToolRegistryError,
    ToolRisk,
)
from orbit.core.tools.registry import ToolRegistry

__all__ = [
    "ToolManager",
    "ToolMetadata",
    "ToolRecord",
    "ToolRegistry",
    "ToolRegistryError",
    "ToolRisk",
]
