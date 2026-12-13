"""API route handlers of the ``github-connector`` plugin (arch. 10 §3).

All routes are registered during ``on_initialize`` on the ``pulls@1``
surface; the Core owns the ``/api/plugins/github-connector/pulls/v1`` prefix
and validates the declared schemas before the handler runs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from orbit.sdk import ApiRequest, ApiResponse, PluginContext

if TYPE_CHECKING:
    from .plugin import GithubConnectorPlugin

_LIST_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["items", "total", "revision"],
    "properties": {
        "items": {"type": "array", "items": {"type": "object"}},
        "total": {"type": "integer", "minimum": 0},
        "revision": {"type": "integer", "minimum": 0},
        "request_id": {"type": "string"},
    },
}

_SYNC_REQUEST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"reason": {"type": "string", "maxLength": 200}},
    "additionalProperties": False,
}

_SYNC_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["revision", "event_id"],
    "properties": {
        "revision": {"type": "integer", "minimum": 0},
        "synced_at": {"type": ["string", "null"]},
        "event_id": {"type": "string"},
        "event_type": {"type": "string"},
        "items": {"type": "integer", "minimum": 0},
        "clock_source": {"type": "string"},
        "request_id": {"type": "string"},
    },
}


def register(ctx: PluginContext, plugin: GithubConnectorPlugin) -> None:
    """Register the two routes of the ``pulls@1`` surface (Initialize only)."""

    def list_pulls(request: ApiRequest) -> ApiResponse:
        items = plugin.items()
        return ApiResponse(
            status=200,
            body={
                "items": items,
                "total": len(items),
                "revision": plugin.revision,
                "request_id": request.request_id,
            },
        )

    async def sync_pulls(request: ApiRequest) -> ApiResponse:
        body = request.body if isinstance(request.body, dict) else {}
        reason = str(body.get("reason") or "api")
        outcome = await plugin.sync_once(ctx, reason=reason)
        return ApiResponse(
            status=200,
            body={**outcome, "request_id": request.request_id},
        )

    ctx.api.register(
        "GET",
        "/pulls",
        list_pulls,
        name="pulls",
        version="1.0.0",
        summary="List the simulated pull requests.",
        response_schema=_LIST_RESPONSE_SCHEMA,
    )
    ctx.api.register(
        "POST",
        "/sync",
        sync_pulls,
        name="pulls",
        version="1.0.0",
        summary="Force one synchronisation and publish its event.",
        request_schema=_SYNC_REQUEST_SCHEMA,
        response_schema=_SYNC_RESPONSE_SCHEMA,
    )
