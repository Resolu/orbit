"""McpGateway — Orbit as an MCP server (prompt 08-01, arch. 13 §1-§3).

The gateway is an **adapter** between MCP and the capability system
(DEC-V14, DEC-V15): an MCP-exposed object is first an Orbit capability, and
the gateway applies the same grants through the same
:class:`~orbit.core.permissions.manager.PermissionManager` (MCP-001). The
single MCP identity is ``orbit-mcp`` (MCP-002): a plugin never hosts its own
MCP server.

Package layout:

- :mod:`orbit.core.mcp.models` — the in-memory entry model (one MCP tool,
  resource or prompt registered by a plugin);
- :mod:`orbit.core.mcp.errors` — the MCP ↔ Orbit error mapping (arch. 13 §7);
- :mod:`orbit.core.mcp.gateway` — the :class:`McpGateway` service: filtered
  discovery, routed invocation, audit and manifest reconciliation;
- :mod:`orbit.core.mcp.server` — the official MCP SDK server adapter (stdio
  transport v1; the Streamable HTTP transport is a documented post-v1
  frontier).
"""

from orbit.core.mcp.gateway import McpGateway
from orbit.core.mcp.models import McpEntry, McpEntryKind

__all__ = ["McpEntry", "McpEntryKind", "McpGateway"]
