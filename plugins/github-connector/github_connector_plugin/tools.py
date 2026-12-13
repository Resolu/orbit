"""Tool handlers of the ``github-connector`` plugin (arch. 14).

Two tools are exposed on the ``github`` namespace: a read tool and a
synchronisation tool. Their input schemas are mandatory (TOOL-001) and match
the manifest declarations (MANIFEST-001/004).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from orbit.sdk import PluginContext
from orbit.sdk.tools import ToolDefinition

_LIMIT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100}},
    "additionalProperties": False,
}

_EMPTY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {},
    "additionalProperties": False,
}


def register(ctx: PluginContext, plugin: Any) -> None:
    """Register the two tools during Initialize only."""

    def list_prs(args: Mapping[str, Any]) -> dict[str, Any]:
        limit = args.get("limit")
        bounded = int(limit) if isinstance(limit, int) and not isinstance(limit, bool) else None
        items = plugin.items(bounded)
        return {"items": items, "total": len(items)}

    async def sync_prs(args: Mapping[str, Any]) -> dict[str, Any]:
        del args
        return await plugin.sync_once(ctx, reason="tool")

    ctx.tools.register(
        ToolDefinition(
            name="github.list-prs",
            version="1.0.0",
            description="List the simulated pull requests of the connector.",
            input_schema=_LIMIT_SCHEMA,
            output_schema={"type": "object"},
            idempotent=True,
            risk="safe",
        ),
        list_prs,
    )
    ctx.tools.register(
        ToolDefinition(
            name="github.sync",
            version="1.0.0",
            description="Force one synchronisation of the simulated pull requests.",
            input_schema=_EMPTY_SCHEMA,
            output_schema={"type": "object"},
            idempotent=False,
            risk="effectful",
        ),
        sync_prs,
    )
