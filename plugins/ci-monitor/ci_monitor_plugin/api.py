"""API route handlers of the ``ci-monitor`` plugin (arch. 10 §3).

Two read/refresh routes on the ``feed@1`` surface. The status route is the
observable projection of the degraded/active state used by the operator and
the end-to-end tests; neither route mutates any grant (SDK-004).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from orbit.sdk import ApiRequest, ApiResponse, PluginContext

if TYPE_CHECKING:
    from .plugin import CiMonitorPlugin

_STATUS_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["mode", "reason", "contract"],
    "properties": {
        "mode": {"type": "string"},
        "reason": {"type": "string"},
        "detail": {"type": "string"},
        "contract": {"type": "string"},
        "capability": {"type": ["string", "null"]},
        "request_id": {"type": ["string", "null"]},
        "items": {"type": "array", "items": {"type": "object"}},
        "item_count": {"type": "integer", "minimum": 0},
        "last_sync": {"type": ["string", "null"]},
        "last_trigger": {"type": "string"},
        "clock_source": {"type": "string"},
        "config": {"type": "object"},
    },
}

_SYNC_REQUEST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {},
    "additionalProperties": False,
}


def register(ctx: PluginContext, plugin: CiMonitorPlugin) -> None:
    """Register the routes of the ``feed@1`` surface (Initialize only)."""

    def status(request: ApiRequest) -> ApiResponse:
        del request
        return ApiResponse(status=200, body=plugin.status())

    async def sync(request: ApiRequest) -> ApiResponse:
        del request
        body = await plugin.refresh("api", attempt_when_unauthorized=True)
        return ApiResponse(status=200, body=body)

    ctx.api.register(
        "GET",
        "/status",
        status,
        name="feed",
        version="1.0.0",
        summary="Current feed consumption state (active or degraded).",
        response_schema=_STATUS_RESPONSE_SCHEMA,
    )
    ctx.api.register(
        "POST",
        "/sync",
        sync,
        name="feed",
        version="1.0.0",
        summary="Run one discovery/request/invocation cycle.",
        request_schema=_SYNC_REQUEST_SCHEMA,
        response_schema=_STATUS_RESPONSE_SCHEMA,
    )
