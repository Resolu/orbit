"""Routes of the Core admin API under ``/api/core/*`` (prompt 04-04).

Endpoints (arch. 10 §4 — the ``/api/plugins/…`` namespace is **not** touched:
the plugin ApiGateway arrives in phase 07):

| Route | Rôle |
|---|---|
| ``GET /api/core/health`` | Global health (components, plugin census, uptime) |
| ``GET /api/core/plugins`` | Paginated plugin list with registry states (06 §1) |
| ``GET /api/core/plugins/{id}`` | Detail: diagnostics, views, data sizes, manifest metadata |
| ``POST /api/core/plugins/{id}/activate`` | Async activation (202 + handle) |
| ``POST /api/core/plugins/{id}/deactivate`` | Async deactivation (202 + handle) |
| ``POST /api/core/plugins/{id}/stop`` | Async stop back to ``Installed`` (202 + handle) |
| ``POST /api/core/plugins/{id}/resume`` | Async resume of a paused plugin (202 + handle) |
| ``POST /api/core/plugins/{id}/uninstall`` | Async uninstall; purge needs ``confirmed`` (LC-008) |
| ``POST /api/core/plugins/{id}/purge-data`` | Async purge of the data space, needs ``confirmed`` |
| ``POST /api/core/plugins/install/preflight`` | SEC-005 report before acceptance (CUI-505) |
| ``POST /api/core/plugins/install`` | Archive installation (DEC-V21, folder-drop pipeline) |
| ``GET /api/core/plugins/{id}/health`` | Plugin health + bounded history (16 §7) |
| ``GET /api/core/permissions/requests`` | Access requests (05-03, ui 08 §2) |
| ``POST /api/core/permissions/requests/{id}/grant`` | Grant a pending request (CUI-804) |
| ``POST /api/core/permissions/requests/{id}/reject`` | Reject a pending request (CUI-804) |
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
    AccessRequestDecisionResponse,
    AccessRequestListResponse,
    ActionAcceptedResponse,
    ComponentHealthModel,
    GlobalHealthResponse,
    InstallPreflightResponse,
    InstallResponse,
    NavigationSnapshotResponse,
    PluginDetailResponse,
    PluginHealthResponse,
    PluginListResponse,
    PurgeDataRequest,
    UninstallRequest,
)
from orbit.core.api.service import CoreAdminApi
from orbit.core.errors import ErrorCode, OrbitError
from orbit.core.plugins.installation.archive import MAX_ARCHIVE_BYTES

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


@admin_router.get("/navigation", dependencies=[Authorized])
async def navigation_snapshot(admin: AdminDep) -> NavigationSnapshotResponse:
    """Read-only navigation snapshot of the UiBridge (03-02) + plugin states.

    Reconciliation endpoint (DEC-T13): a UI client that (re)connects
    rebuilds its navigation registry by GET, then applies the live
    ``ui.navigation.changed`` events (CUI-308). Deliberately declared
    before ``/plugins/...`` — the path is disjoint, the order only keeps
    the read-only queries grouped.
    """
    return admin.navigation_snapshot()


# ---------------------------------------------------------------- install ----
#
# Declared BEFORE the generic ``/plugins/{id}/{operation}`` route so that
# ``/plugins/install/…`` is never captured by the ``{plugin_id}`` path
# parameter. The archive is uploaded as a raw ``application/zip`` body
# (loopback-only surface): no multipart dependency is needed.


def _archive_body(data: bytes) -> bytes:
    """Enforce the documented size cap on the uploaded archive (SEC-005:
    hard cap, loopback-only surface)."""
    if len(data) > MAX_ARCHIVE_BYTES:
        msg = f"The archive exceeds the {MAX_ARCHIVE_BYTES} byte cap (SEC-005)."
        raise OrbitError(msg, code=ErrorCode.VALIDATION_FAILED)
    return data


@admin_router.post("/plugins/install/preflight", dependencies=[Authorized])
async def install_preflight(request: Request, admin: AdminDep) -> InstallPreflightResponse:
    """SEC-005 report of an archive installation **before** acceptance
    (UI 05 §2.3, CUI-505): pure inspection — nothing is registered. The
    response carries the manifest identity, the declared pip packages, the
    recommended permissions (suggestions, DEC-V11/CUI-506), the tools and
    the RT-005 dependency report (``blocking=True`` + ``blocked_reason``
    when the installation must be refused)."""
    return admin.install_preflight(_archive_body(await request.body()))


@admin_router.post("/plugins/install", dependencies=[Authorized])
async def install_archive(request: Request, admin: AdminDep) -> InstallResponse:
    """Install a plugin from an uploaded archive (DEC-V21: raw folder +
    zip import v1) through the same pipeline as a folder drop: same
    validation, same RT-005 blocking report (409 with the explicit report —
    never a partial installation), same auto-activation policy (arch. 06 §7).
    """
    return await admin.install_archive(_archive_body(await request.body()))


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
    body: UninstallRequest | PurgeDataRequest | None = None,
) -> ActionAcceptedResponse:
    """Asynchronous lifecycle action (``202`` + operation handle).

    The HTTP request never blocks on the transition (arch. 06 §4): the
    outcome is observed through the WebSocket events (LC-004) and the GET
    reconciliation. ``uninstall`` carries the optional
    ``{"purge_data": bool, "confirmed": bool}`` body; ``purge-data``
    (prompt 04-06) carries ``{"confirmed": bool}``. An unknown operation
    answers ``404 NOT_FOUND``.
    """
    if operation not in ("activate", "deactivate", "stop", "resume", "uninstall", "purge-data"):
        msg = f"Unknown administration operation {operation!r}."
        raise OrbitError(msg, code=ErrorCode.NOT_FOUND, plugin_id=plugin_id)
    return admin.request_action(plugin_id, operation, body=body, request_id=_request_id(request))


def _request_id(request: Request) -> str:
    """The correlation id stamped by the middleware (best-effort)."""
    return str(request.state.request_id) if hasattr(request.state, "request_id") else ""


# ------------------------------------------------------ permissions (05-03) ---
#
# Administration surface of the access requests (prompt 05-03 task 3,
# arch. 11 §4 / arch. 12 §6): list the requests, grant or reject — the
# human decision points consumed by the UI of prompt 05-04 (ui 08 §2/§4,
# CUI-803/CUI-804). Declared before nothing conflicts: the path namespace
# ``/permissions`` is disjoint from ``/plugins``.


@admin_router.get("/permissions/requests", dependencies=[Authorized])
async def list_access_requests(
    admin: AdminDep,
    state: Annotated[
        str | None,
        Query(description="Filter by state: pending | granted | rejected"),
    ] = None,
    consumer: Annotated[
        str | None,
        Query(description="Filter by consumer principal (plugin:<id>)"),
    ] = None,
) -> AccessRequestListResponse:
    """List the access requests (read-only projection; the pending ones
    feed the "Demandes en attente" tab of the permissions page)."""
    return admin.list_access_requests(state=state, consumer=consumer)


@admin_router.post("/permissions/requests/{request_id}/grant", dependencies=[Authorized])
async def grant_access_request(request_id: str, admin: AdminDep) -> AccessRequestDecisionResponse:
    """Grant a pending access request (CUI-804): creates an ``active``
    grant naming ``granted_by`` and the request reason; audited and
    published (``core.grant.changed`` + ``core.access.request.decided``).
    A double decision answers ``409`` (the decision is final)."""
    return admin.decide_access_request(request_id, granted=True)


@admin_router.post("/permissions/requests/{request_id}/reject", dependencies=[Authorized])
async def reject_access_request(request_id: str, admin: AdminDep) -> AccessRequestDecisionResponse:
    """Reject a pending access request (CUI-804): the request stays
    consultable in state ``rejected`` (never removed); audited and
    published. A double decision answers ``409``."""
    return admin.decide_access_request(request_id, granted=False)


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
