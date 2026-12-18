"""Tool handlers of the ``note-keeper`` plugin (14).

Two tools: a write tool (``notes.add``, ``effectful``) and a read tool
(``notes.list``, ``safe``). Their input schemas are mandatory (TOOL-001) and
match the manifest declarations (MANIFEST-001/004).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from orbit.sdk import PluginContext
from orbit.sdk.tools import ToolDefinition

_ADD_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"text": {"type": "string", "minLength": 1, "maxLength": 500}},
    "required": ["text"],
    "additionalProperties": False,
}

_LIST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 200}},
    "additionalProperties": False,
}


def register(ctx: PluginContext, plugin: Any) -> None:
    """Register the two tools during Initialize only."""

    async def add_note(args: Mapping[str, Any]) -> dict[str, Any]:
        return await plugin.add_note(ctx, str(args["text"]))

    def list_notes(args: Mapping[str, Any]) -> dict[str, Any]:
        limit = args.get("limit")
        bounded = int(limit) if isinstance(limit, int) and not isinstance(limit, bool) else None
        items = plugin.list_notes(bounded)
        return {"items": items, "total": len(items)}

    ctx.tools.register(
        ToolDefinition(
            name="notes.add",
            version="1.0.0",
            description="Add one short note to the local store.",
            input_schema=_ADD_SCHEMA,
            output_schema={"type": "object"},
            idempotent=False,
            risk="effectful",
        ),
        add_note,
    )
    ctx.tools.register(
        ToolDefinition(
            name="notes.list",
            version="1.0.0",
            description="List the stored notes.",
            input_schema=_LIST_SCHEMA,
            output_schema={"type": "object"},
            idempotent=True,
            risk="safe",
        ),
        list_notes,
    )
