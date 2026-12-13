"""MCP exposure of the ``github-connector`` plugin (arch. 13 §3).

The plugin never hosts an MCP server: it declares one MCP tool during
Initialize and the Core aggregates it behind the single ``orbit-mcp``
identity (MCP-002). The registration name ``tool.list-prs`` is the capability
name declared in the manifest (MANIFEST-001).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from orbit.sdk import PluginContext
from orbit.sdk.mcp import McpToolDefinition


def register(ctx: PluginContext, plugin: Any) -> None:
    """Register the MCP tool during Initialize only."""

    def list_prs(arguments: Mapping[str, Any]) -> dict[str, Any]:
        limit = arguments.get("limit")
        bounded = int(limit) if isinstance(limit, int) and not isinstance(limit, bool) else None
        return plugin.feed(bounded)

    ctx.mcp.register_tool(
        McpToolDefinition(
            name="list-prs",
            version="1.0.0",
            description="List the simulated pull requests of the connector.",
            input_schema={
                "type": "object",
                "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100}},
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
        ),
        list_prs,
    )
