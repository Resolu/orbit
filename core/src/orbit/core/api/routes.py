"""Routes of the Core admin API under ``/api/core/*`` (prompt 04-04).

Endpoints (arch. 10 §4 — the ``/api/plugins/…`` namespace is **not** touched:
the plugin ApiGateway arrives in phase 07):

| Route | Rôle |
|---|---|
| ``GET /api/core/health`` | Global health (components, plugin census, uptime) |
| ``GET /api/core/plugins`` | Paginated plugin list with registry states (06 §1) |
| ``GET /api/core/plugins/{id}`` | Detail: diagnostics (02-06), views (03-02), data sizes |
| ``POST /api/core/plugins/{id}/activate`` | Async activation (202 + handle) |
| ``POST /api/core/plugins/{id}/deactivate`` | Async deactivation (202 + handle) |
| ``POST /api/core/plugins/{id}/stop`` | Async stop back to ``Installed`` (202 + handle) |
| ``POST /api/core/plugins/{id}/uninstall`` | Async uninstall; purge needs ``confirmed`` (LC-008) |
| ``GET /api/core/plugins/{id}/health`` | Plugin health + bounded history (16 §7) |
| ``WS /api/core/events`` | Single multiplexed event channel (DEC-T05) |

Every route authenticates the loopback token first (API-AUTH-001) and every
error is emitted in the common format of arch. 10 §9 by the exception
handlers installed in :mod:`orbit.core.http.app`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request, WebSocket

from orbit.core.api.models import (
    ActionAcceptedResponse,
    ComponentHealthModel,
    GlobalHealthResponse,
    PluginDetailResponse,
    PluginHealthResponse,
    PluginListResponse,
    UninstallRequest,
)
from orbit.core.api.service import CoreAdminApi
from orbit.core.errors import ErrorCode, OrbitError

#: The admin router; every route requires the loopback token.
admin_router = APIRouter(prefix="/api/core")


def _admin(request: Request) -> CoreAdminApi:
    """Resolve the admin component at request time.

    Orbit is responsive before its components are wired (GLOB-004): until
    the bootstrap registered :class:`CoreAdminApi`, the admin routes answer
    ``CAPABILITY_UNAVAILABLE`` instead of failing.
    """
    admin = cast("CoreAdminApi | None", getattr(request.app.state, "core_admin_api", None))
    if admin is None:
        msg = "The Core administration API is not wired yet."
        raise OrbitError(msg, code=ErrorCode.CAPABILITY_UNAVAILABLE)
    return admin


def _authorized(request: Request, admin: Annotated[CoreAdminApi, Depends(_admin)]) -> None:
    """Loopback-token guard of every HTTP route (API-AUTH-001)."""
    admin.authenticate_request(request)


AdminDep = Annotated[CoreAdminApi, Depends(_admin)]
Authorized = Depends(_authorized)


# ------------------------------------------------------------------- health ---


@admin_router.get("/health", dependencies=[Authorized])
async def global_health(admin: AdminDep, request: Request) -> GlobalHealthResponse:
    """Extended global health: app state, components, plugin census, uptime."""
    snapshot = request.app.state.core_snapshot
    now = datetime.now(UTC)
    state = snapshot.current_state()
    if state in ("stopped", "failed"):
        msg = f"Orbit core is not running (state: {state})."
        raise OrbitError(
            msg,
            code=ErrorCode.CAPABILITY_UNAVAILABLE,
            details={"state": state},
        )
    uptime = max((now - admin.started_at).total_seconds(), 0.0)
    by_state = admin.plugins_by_state()
    return GlobalHealthResponse(
        status=state,
        components=[
            ComponentHealthModel(name=name, state=component_state)
            for name, component_state in sorted(snapshot.component_states().items())
        ],
        plugins_by_state=by_state,
        plugin_total=sum(by_state.values()),
        uptime_seconds=round(uptime, 3),
        timestamp=now.isoformat(),
    )


# ----------------------------------------------------------------- plugins ---


@admin_router.get("/plugins", dependencies=[Authorized])
async def list_plugins(
    admin: AdminDep,
    limit: Annotated[int | None, Query(ge=1, description="Page size (default 50, max 200)")] = None,
    cursor: Annotated[str | None, Query(description="Opaque pagination cursor")] = None,
) -> PluginListResponse:
    """Paginated list of the registered plugins with their registry states."""
    return admin.list_plugins(limit=limit, cursor=cursor)


@admin_router.get("/plugins/{plugin_id}", dependencies=[Authorized])
async def plugin_detail(plugin_id: str, admin: AdminDep) -> PluginDetailResponse:
    """Detail of one plugin: diagnostics, registered views, data summary."""
    return admin.plugin_detail(plugin_id)


@admin_router.get("/plugins/{plugin_id}/health", dependencies=[Authorized])
async def plugin_health(plugin_id: str, admin: AdminDep) -> PluginHealthResponse:
    """Health of one plugin + bounded history (arch. 16 §7)."""
    return admin.plugin_health(plugin_id)


@admin_router.post(
    "/plugins/{plugin_id}/{operation}",
    status_code=202,
    dependencies=[Authorized],
)
async def plugin_action(
    plugin_id: str,
    operation: str,
    admin: AdminDep,
    request: Request,
    body: UninstallRequest | None = None,
) -> ActionAcceptedResponse:
    """Asynchronous lifecycle action (``202`` + operation handle).

    The HTTP request never blocks on the transition (arch. 06 §4): the
    outcome is observed through the WebSocket events (LC-004) and the GET
    reconciliation. ``uninstall`` carries the optional
    ``{"purge_data": bool, "confirmed": bool}`` body. An unknown operation
    answers ``404 NOT_FOUND``.
    """
    if operation not in ("activate", "deactivate", "stop", "uninstall"):
        msg = f"Unknown administration operation {operation!r}."
        raise OrbitError(msg, code=ErrorCode.NOT_FOUND, plugin_id=plugin_id)
    return admin.request_action(plugin_id, operation, body=body, request_id=_request_id(request))


def _request_id(request: Request) -> str:
    """The correlation id stamped by the middleware (best-effort)."""
    return str(request.state.request_id) if hasattr(request.state, "request_id") else ""


# --------------------------------------------------------------- websocket ---


@admin_router.websocket("/events")
async def core_events(websocket: WebSocket) -> None:
    """The single administration WebSocket (DEC-T05, UI-OQ-05 option a).

    Authenticated by the loopback token (header or ``?token=``); multiplexes
    the EventBus events filtered Core-side; envelopes ``{seq, type, ts,
    payload}`` (DEC-T15); heartbeat ~30 s; a slow client is disconnected and
    reconciles by GET (DEC-T13).
    """
    admin = getattr(websocket.app.state, "core_admin_api", None)
    if admin is None:
        await websocket.close(code=1013)
        return
    try:
        admin.authenticate_websocket(websocket)
    except OrbitError:
        await websocket.close(code=4401)
        return
    await websocket.accept()
    await admin.serve_events(websocket)
