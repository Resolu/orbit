"""Routes of the Core admin API under ``/api/core/*`` (prompt 04-04).

Endpoints (arch. 10 §4 — the ``/api/plugins/…`` namespace is **not** touched:
the plugin ApiGateway arrives in phase 07):

| Route | Rôle |
|---|---|
| ``GET /api/core/health`` | Global health (components, plugin census, uptime) |
| ``GET /api/core/version`` | Core/SDK versions and supported manifest apiVersions |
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
| ``GET /api/core/permissions/grants`` | Grants in every state (05-04, CUI-801) |
| ``POST /api/core/permissions/grants`` | Create a grant from the modal (CUI-803) |
| ``POST /api/core/permissions/grants/{id}/revoke`` | Immediate revocation (CUI-802, PERM-005) |
| ``GET /api/core/permissions/capabilities`` | Active inventory of the modal select (CAP-001) |
| ``GET /api/core/permissions/check`` | No-cache permission consultation (CUI-317) |
| ``GET /api/core/permissions/audit`` | Read-only authorization audit (CUI-805) |
| ``GET /api/core/api-keys`` | Named external keys, metadata only (07-02, ui 09 §6) |
| ``POST /api/core/api-keys`` | Create a named key, secret revealed once (CUI-905) |
| ``POST /api/core/api-keys/{id}/revoke`` | Immediate revocation of a named key |
| ``GET /api/core/tools`` | Tools catalogue with risk/availability (06-03, CUI-601/602) |
| ``GET /api/core/tools/{ref}`` | Tool detail + consumer access list (06-03, CUI-603) |
| ``GET /api/core/tools/recommendations`` | Manifest ``recommends.tools`` (06-01, CUI-506) |
| ``WS /api/core/events`` | Single multiplexed event channel (DEC-T05) |

Every route authenticates the loopback token first (API-AUTH-001) and every
error is emitted in the common format of arch. 10 §9 by the exception
handlers installed in :mod:`orbit.core.http.app`.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request, WebSocket

from orbit.core.api.models import (
    AccessRequestDecisionResponse,
    AccessRequestListResponse,
    ActionAcceptedResponse,
    ActionRequestListResponse,
    ActionRequestModel,
    ActionRequestRespondBody,
    ActionRequestResponse,
    AdminCapabilityCatalogResponse,
    AdminCapabilityListResponse,
    ApiKeyCreatedResponse,
    ApiKeyCreateRequest,
    ApiKeyListResponse,
    ApiKeyModel,
    AuditListResponse,
    CapabilityDetailModel,
    ComponentHealthModel,
    ConfigurationSnapshotResponse,
    ConfigurationUpdateRequest,
    ConfigurationUpdateResponse,
    CoreVersionResponse,
    GlobalHealthResponse,
    GrantCreateRequest,
    GrantDecisionRequest,
    GrantListResponse,
    GrantMutationResponse,
    HealthIncidentListResponse,
    InstallPreflightResponse,
    InstallResponse,
    LogListResponse,
    LogSourcesResponse,
    McpClientRevokeResponse,
    McpExposureDetailModel,
    McpOverviewResponse,
    McpSessionActionResponse,
    NavigationSnapshotResponse,
    NotificationBulkReadResponse,
    NotificationCountersResponse,
    NotificationListResponse,
    NotificationModel,
    NotificationReadResponse,
    PermissionCheckResponse,
    PluginConfigSnapshotResponse,
    PluginConfigUpdateRequest,
    PluginConfigUpdateResponse,
    PluginDetailResponse,
    PluginHealthOverviewListResponse,
    PluginHealthResponse,
    PluginListResponse,
    PurgeDataRequest,
    RestartResponse,
    SystemActionRequest,
    SystemInfoResponse,
    ToolCatalogResponse,
    ToolDetailModel,
    ToolRecommendationsResponse,
    UninstallRequest,
    UpdateCheckResponse,
)
from orbit.core.api.service import CoreAdminApi
from orbit.core.errors import ErrorCode, OrbitError
from orbit.core.manifest.validation import SUPPORTED_API_VERSIONS
from orbit.core.plugins.installation.archive import MAX_ARCHIVE_BYTES
from orbit.core.version import ORBIT_CORE_VERSION, ORBIT_SDK_VERSION

logger = logging.getLogger("orbit.core.api.routes")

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
        health=admin.health_summary(),
        core_version=ORBIT_CORE_VERSION,
        sdk_version=ORBIT_SDK_VERSION,
    )


@admin_router.get("/version", dependencies=[Authorized])
async def core_version() -> CoreVersionResponse:
    """Versions shipped by this Core (prompt 12-04, arch. 18 §1).

    Discovery surface of the SemVer families owned by the Core: the Core
    version, the SDK contract version plugins see in their context, and the
    manifest ``apiVersion`` values still read (COMPAT-005, two-version
    retention policy).
    """
    return CoreVersionResponse(
        core_version=ORBIT_CORE_VERSION,
        sdk_version=ORBIT_SDK_VERSION,
        api_versions=sorted(SUPPORTED_API_VERSIONS),
    )


@admin_router.get("/health/incidents", dependencies=[Authorized])
async def health_incidents(
    admin: AdminDep,
    plugin_id: Annotated[str | None, Query(description="Restrict to one plugin")] = None,
    severity: Annotated[
        str | None, Query(description="Incident severity (degraded/failure)")
    ] = None,
    since: Annotated[str | None, Query(description="Lower bound timestamp (ISO 8601 UTC)")] = None,
    limit: Annotated[int, Query(ge=1, le=1000, description="Page size (default 200)")] = 200,
) -> HealthIncidentListResponse:
    """Newest-first incidents across plugins (prompt 10-02, arch. 16 §8)."""
    return admin.health_incidents(plugin_id=plugin_id, severity=severity, since=since, limit=limit)


@admin_router.get("/health/plugins", dependencies=[Authorized])
async def health_plugins(admin: AdminDep) -> PluginHealthOverviewListResponse:
    """Health of every registered plugin in one read (prompt 10-02)."""
    return admin.health_plugins()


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


@admin_router.get("/plugins/{plugin_id}/config", dependencies=[Authorized])
async def plugin_config(
    plugin_id: str,
    admin: AdminDep,
    keys: Annotated[list[str] | None, Query(description="Dotted paths to project")] = None,
) -> PluginConfigSnapshotResponse:
    """Effective plugin configuration (secrets masked) + revision + schema.

    Prompt 15-10: administration surface under ``/api/core``, never in the
    plugin namespace. ``keys`` is optional (≤ 32 dotted paths).
    """
    return admin.get_plugin_config(plugin_id, keys=keys)


@admin_router.put("/plugins/{plugin_id}/config", dependencies=[Authorized])
async def update_plugin_config(
    plugin_id: str,
    body: PluginConfigUpdateRequest,
    request: Request,
    admin: AdminDep,
) -> PluginConfigUpdateResponse:
    """Validate, atomically write and hot-reload a plugin configuration patch.

    Prompt 15-10: ``if_revision`` is mandatory (optimistic concurrency, 409 on
    conflict); an invalid result is 422 and never touches the file.
    """
    return admin.update_plugin_config(plugin_id, body, request_id=_request_id(request))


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
async def grant_access_request(
    request_id: str,
    admin: AdminDep,
    body: GrantDecisionRequest | None = None,
) -> AccessRequestDecisionResponse:
    """Grant a pending access request (CUI-804): creates an ``active``
    grant naming ``granted_by`` and the request reason; audited and
    published (``core.grant.changed`` + ``core.access.request.decided``).
    A double decision answers ``409`` (the decision is final). The
    optional body carries the server-checked ``dangerous`` confirmation
    (prompt 06-03, CUI-604): a request targeting a ``dangerous`` tool is
    refused — and journalised — without ``dangerous_confirmed=true``."""
    return admin.decide_access_request(
        request_id,
        granted=True,
        dangerous_confirmed=bool(body is not None and body.dangerous_confirmed),
    )


@admin_router.post("/permissions/requests/{request_id}/reject", dependencies=[Authorized])
async def reject_access_request(request_id: str, admin: AdminDep) -> AccessRequestDecisionResponse:
    """Reject a pending access request (CUI-804): the request stays
    consultable in state ``rejected`` (never removed); audited and
    published. A double decision answers ``409``."""
    return admin.decide_access_request(request_id, granted=False)


# ------------------------------------------------- permissions page (05-04) ---
#
# Administration surface consumed by the `/permissions` page (prompt 05-04,
# ui 08 §2..§6, arch. 12 §6/§7): the grants in every state (CUI-801), the
# modal grant (CUI-803), the immediate revocation (CUI-802/PERM-005), the
# active capability inventory of the modal select (CAP-001), the read-only
# authorization-domain audit (CUI-805/PERM-007) and the no-cache permission
# consultation used by the navigation permission evaluation (CUI-317,
# UI-EVOL-03). Every effect is applied and journalised Core-side — the UI
# never applies a permission effect itself (CUI-806/CUI-1701).


@admin_router.get("/permissions/grants", dependencies=[Authorized])
async def list_grants(
    admin: AdminDep,
    state: Annotated[
        str | None,
        Query(description="Filter by state: active | suspended | revoked"),
    ] = None,
    consumer: Annotated[
        str | None,
        Query(description="Filter by consumer principal (plugin:<id>)"),
    ] = None,
    provider: Annotated[
        str | None,
        Query(description="Filter by provider plugin id"),
    ] = None,
    capability: Annotated[
        str | None,
        Query(description="Filter by canonical capability reference"),
    ] = None,
) -> GrantListResponse:
    """List the grants in **every** state (CUI-801: a suspended or revoked
    grant is never removed from the projection)."""
    return admin.list_grants(
        state=state, consumer=consumer, provider=provider, capability=capability
    )


@admin_router.post("/permissions/grants", dependencies=[Authorized])
async def create_grant(
    body: GrantCreateRequest, admin: AdminDep, request: Request
) -> GrantMutationResponse:
    """Create a grant from the **human** decision of the modal (CUI-803):
    the registry applies it, names ``granted_by`` and journals the change.
    A duplicate pair answers ``409`` (revoke it first, arch. 12 §6)."""
    return admin.create_grant(body, request_id=_request_id(request))


@admin_router.post("/permissions/grants/{grant_id}/revoke", dependencies=[Authorized])
async def revoke_grant(grant_id: str, admin: AdminDep, request: Request) -> GrantMutationResponse:
    """Revoke one grant — **immediate** (CUI-802, PERM-005): the very next
    invocation is denied because every check re-reads the grants. Unknown
    id answers ``404``, an already-revoked grant answers ``409``."""
    return admin.revoke_grant(grant_id, request_id=_request_id(request))


# ------------------------------------------------ api keys (07-02) ---
# The named external keys are the second half of OQ-05/DEC-V23 (the local
# loopback token is the first). This administration surface is reserved to
# the local UI (loopback token): a named key is only a **credential** for the
# plugin gateway, and creating one never creates a grant (API-AUTH-001). The
# secret is revealed exactly once, at creation; the listing never selects it.


@admin_router.get("/api-keys", dependencies=[Authorized])
async def list_api_keys(admin: AdminDep) -> ApiKeyListResponse:
    """Every named external key in every state, metadata only (ui 09 §6)."""
    return admin.list_api_keys()


@admin_router.post("/api-keys", dependencies=[Authorized])
async def create_api_key(
    body: ApiKeyCreateRequest, admin: AdminDep, request: Request
) -> ApiKeyCreatedResponse:
    """Create one named key and reveal its secret **once** (CUI-905).

    A confirmed, auditable write: the creation is journalised (who, when,
    which key) and the secret never appears again in any response.
    """
    return admin.create_api_key(body, request_id=_request_id(request))


@admin_router.post("/api-keys/{key_id}/revoke", dependencies=[Authorized])
async def revoke_api_key(key_id: str, admin: AdminDep, request: Request) -> ApiKeyModel:
    """Revoke one named key — **immediate**: its next request is 401.

    Revocation is a state, never a deletion: the row and its audit history
    stay consultable (prompt 07-02 §12).
    """
    return admin.revoke_api_key(key_id, request_id=_request_id(request))


@admin_router.get("/permissions/capabilities", dependencies=[Authorized])
async def list_permission_capabilities(admin: AdminDep) -> AdminCapabilityListResponse:
    """The **active** capability inventory feeding the modal select (CAP-001:
    discovery is never an authorization)."""
    return admin.list_admin_capabilities()


@admin_router.get("/permissions/check", dependencies=[Authorized])
async def check_permission(
    admin: AdminDep,
    consumer: Annotated[str, Query(description="The principal to evaluate")],
    capability: Annotated[str, Query(description="The capability or permission reference")],
) -> PermissionCheckResponse:
    """No-cache consultation of the PermissionManager (CUI-317, UI-EVOL-03):
    the UI masks an unsatisfied view permission, the Core revalidates at
    every navigation. A consultation is never audited."""
    return admin.check_permission(consumer=consumer, capability=capability)


@admin_router.get("/permissions/audit", dependencies=[Authorized])
async def query_permissions_audit(
    admin: AdminDep,
    action: Annotated[
        str | None,
        Query(description="Filter by authorization-domain action (grant.*, access.*, …)"),
    ] = None,
    principal: Annotated[
        str | None,
        Query(description="Filter by audited principal"),
    ] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=2000, description="Maximum entries returned (default 500)"),
    ] = 500,
) -> AuditListResponse:
    """The authorization-domain entries of the AuditLog — **read-only**
    (CUI-805/PERM-007): no edit, no deletion, ever."""
    return admin.query_audit(action=action, principal=principal, limit=limit)


# ------------------------------------------------------------- tools (06-01) ---
#
# Administration surface of the tool recommendations (prompt 06-01 task 5,
# arch. 14 §4, CUI-506) and, since prompt 06-03, of the tools catalogue
# and detail consumed by the /tools page (ui 06 CUI-601..604): the manifest
# ``recommends.tools`` of every registered plugin, projected with the live
# registry/authorization state; the catalogue with the tool-specific
# contract fields; the detail with the consumer access union. Suggestions
# and read-only projections only — this surface never creates a grant
# (PERM-002); the effective activation stays the human decision through
# the grants endpoints (the server-side dangerous guard of CUI-604 lives
# there, see ``create_grant``/``grant_access_request``).


# --------------------------------------------------------------------- mcp ---
# Prompt 08-03: the /mcp administration surface (ui 10). Reads are wide
# (CUI-1006 v1 administration); writes are the two confirmed session actions
# and the client revocation, each journalised with the request id.


@admin_router.get("/mcp", dependencies=[Authorized])
async def mcp_overview(admin: AdminDep) -> McpOverviewResponse:
    """The whole /mcp page: exposure, external sessions, clients, errors."""
    return admin.mcp_overview()


@admin_router.get("/mcp/exposure/{plugin_id}", dependencies=[Authorized])
async def mcp_exposure_detail(plugin_id: str, admin: AdminDep) -> McpExposureDetailModel:
    """The side-panel detail of one exposed MCP interface."""
    return admin.mcp_exposure_detail(plugin_id)


@admin_router.post("/mcp/sessions/{plugin_id}/{session_id}/stop", dependencies=[Authorized])
async def stop_mcp_session(
    plugin_id: str, session_id: str, admin: AdminDep, request: Request
) -> McpSessionActionResponse:
    """Confirmed stop of one external session (CUI-1004)."""
    return admin.stop_mcp_session(plugin_id, session_id, request_id=_request_id(request))


@admin_router.post("/mcp/sessions/{plugin_id}/{session_id}/reconnect", dependencies=[Authorized])
async def reconnect_mcp_session(
    plugin_id: str, session_id: str, admin: AdminDep, request: Request
) -> McpSessionActionResponse:
    """Confirmed reconnection of one external session (CUI-1004)."""
    return admin.reconnect_mcp_session(plugin_id, session_id, request_id=_request_id(request))


@admin_router.post("/mcp/clients/{client_name}/revoke", dependencies=[Authorized])
async def revoke_mcp_client(
    client_name: str, admin: AdminDep, request: Request
) -> McpClientRevokeResponse:
    """Confirmed revocation of one MCP client's access (OQ-05, CUI-1006)."""
    return admin.revoke_mcp_client(client_name, request_id=_request_id(request))


@admin_router.get("/tools/recommendations", dependencies=[Authorized])
async def list_tool_recommendations(
    admin: AdminDep,
    plugin_id: Annotated[
        str | None,
        Query(description="Restrict the suggestions to one plugin id"),
    ] = None,
) -> ToolRecommendationsResponse:
    """List the activation suggestions of the plugins (suggestions, never
    rights: the authorization state is a fresh consultation per row)."""
    return admin.list_tool_recommendations(plugin_id=plugin_id)


@admin_router.get("/tools", dependencies=[Authorized])
async def list_tools(
    admin: AdminDep,
    provider: Annotated[
        str | None,
        Query(description="Filter by provider plugin id (or 'core')"),
    ] = None,
    risk: Annotated[
        str | None,
        Query(description="Filter by risk: safe | effectful | dangerous"),
    ] = None,
    status: Annotated[
        str | None,
        Query(description="Filter by availability: available | unavailable | withdrawn"),
    ] = None,
    q: Annotated[
        str | None, Query(description="Search on canonical reference and description")
    ] = None,
) -> ToolCatalogResponse:
    """The tools catalogue with the tool-specific contract fields (prompt
    06-03, ui 06 §2, CUI-601/602): one row per major version, the risk
    marker, the forced-audit flag, the default timeout and the CUI-602
    availability (a tool of a stopping/stopped provider renders
    ``withdrawn`` — never an active ghost). Discovery only, never an
    authorization (ARCH-004/CUI-104)."""
    return admin.list_tools(provider=provider, risk=risk, status=status, query=q)


# Declared **after** ``/tools/recommendations`` so the fixed path keeps
# winning over the ``{tool_ref}`` capture (FastAPI matches in order).
@admin_router.get("/tools/{tool_ref:path}", dependencies=[Authorized])
async def tool_detail(tool_ref: str, admin: AdminDep) -> ToolDetailModel:
    """Detail of one tool (ui 06 §3, CUI-603/604): contract fields, the
    collapsed declared schemas (CAP-002) and the « Accès par
    consommateur » union — grants, requests, audited invokers and the
    known active plugin consumers — with the latest audited usage per
    consumer. The reference is accepted with or without ``@major`` (the
    CUI-312 route carries none): the active inventory resolves it."""
    return admin.get_tool_detail(tool_ref)


# --------------------------------------------------------- configuration ---
#
# Settings page (prompt 04-11, ui 14 / arch. 15 §2/§5). Reads relay the
# active validated configuration; the PUT validates through the same
# ConfigurationManager schema then writes the TOML file atomically and
# revalidates it (CFG-002). Secrets never exist in the schema (CFG-003).


@admin_router.get("/config", dependencies=[Authorized])
async def get_configuration(admin: AdminDep) -> ConfigurationSnapshotResponse:
    """Effective global configuration + schema defaults + restart-required
    fields (CUI-1401/1403). Never contains a secret (CUI-004/SEC-004)."""
    return admin.get_configuration()


@admin_router.put("/config", dependencies=[Authorized])
async def update_configuration(
    body: ConfigurationUpdateRequest, admin: AdminDep, request: Request
) -> ConfigurationUpdateResponse:
    """Validate, write ``config/orbit.toml`` and revalidate (CFG-001/CFG-002).

    Invalid values answer ``422`` with the violations and leave both the file
    and the active configuration untouched; a successful save is applied at
    runtime where possible, otherwise ``restart_required`` is set.
    """
    return admin.update_configuration(body.config, request_id=_request_id(request))


@admin_router.get("/system/info", dependencies=[Authorized])
async def system_info(admin: AdminDep) -> SystemInfoResponse:
    """Versions, Python/OS/architecture and resolved directories (ui 14 §2)."""
    return admin.system_info()


@admin_router.post("/system/restart", dependencies=[Authorized])
async def restart_core(
    body: SystemActionRequest, admin: AdminDep, request: Request
) -> RestartResponse:
    """Graceful Core restart after an explicit confirmation (CONFIRM-001).

    The acceptance is returned before the shutdown: the CLI stops the Core
    then re-execs the process (``process-reexec``), so no external supervisor
    is required. Unconfirmed calls answer ``422``.
    """
    logger.info("Restart requested through the admin API (request_id=%s)", _request_id(request))
    return admin.request_restart(confirmed=body.confirmed)


@admin_router.post("/system/check-updates", dependencies=[Authorized])
async def check_updates(admin: AdminDep) -> UpdateCheckResponse:
    """Honest update status: no release channel in v1 (ARCH-007)."""
    return admin.check_updates()


# ------------------------------------------------------------------ logs ---
#
# Read-only diagnostic logs (01-05 / ui 12). Logs are not the AuditLog
# (CUI-1205): a link to /permissions?tab=audit exists in the UI.
# Source identity is computed Core-side from the logger namespace (CUI-1202).


@admin_router.get("/logs", dependencies=[Authorized])
async def list_logs(
    admin: AdminDep,
    level: Annotated[
        list[str] | None,
        Query(description="Filter by level (debug/info/warn/error/trace). Repeatable."),
    ] = None,
    source: Annotated[
        list[str] | None,
        Query(description="Filter by source: core or a plugin id. Repeatable."),
    ] = None,
    q: Annotated[
        str | None, Query(description="Local text search over message/fields/correlation.")
    ] = None,
    since: Annotated[str | None, Query(description="ISO 8601 lower bound (inclusive).")] = None,
    until: Annotated[str | None, Query(description="ISO 8601 upper bound (inclusive).")] = None,
    limit: Annotated[
        int | None,
        Query(ge=1, le=10000, description="Max entries to return (default 500, max 10000)."),
    ] = None,
    order: Annotated[
        str, Query(description="Sort order: desc (newest first, default) or asc.")
    ] = "desc",
) -> LogListResponse:
    """Read structured JSONL logs with filters (CUI-1201..1203)."""
    return admin.list_logs(
        level=level,
        source=source,
        q=q,
        since=since,
        until=until,
        limit=limit,
        order=order,
    )


@admin_router.get("/logs/sources", dependencies=[Authorized])
async def list_log_sources(admin: AdminDep) -> LogSourcesResponse:
    """Known log sources for the filter (core + plugin ids)."""
    return admin.list_log_sources()


# ----------------------------------------------------- capabilities (04-09) ---
#
# Read-only catalogue of the CapabilityRegistry (prompt 04-09, arch. 11 §1,
# ui 07 CUI-701..706). Discovery is NOT authorization (ARCH-004/CUI-104): this
# endpoint exposes the inventory and access state, never a decision and never a
# mutation. The grant/request decisions stay on the permission endpoints (05-04).


@admin_router.get("/capabilities", dependencies=[Authorized])
async def list_capabilities(
    admin: AdminDep,
    kind: Annotated[
        str | None,
        Query(description="Filter by capability kind (api|tool|mcp|generic|event)"),
    ] = None,
    provider: Annotated[
        str | None,
        Query(description="Filter by provider plugin id"),
    ] = None,
    q: Annotated[
        str | None,
        Query(description="Search on canonical reference and description"),
    ] = None,
) -> AdminCapabilityCatalogResponse:
    """List the capabilities (one line per major version, CUI-705) with
    provider/availability/access projections (CUI-701/704)."""
    return admin.list_capabilities(kind=kind, provider=provider, query=q)


@admin_router.get("/capabilities/{capability_ref:path}", dependencies=[Authorized])
async def capability_detail(capability_ref: str, admin: AdminDep) -> CapabilityDetailModel:
    """Detail of one capability (ui 07 §3): provider state/availability,
    consumers in the 3 states (granted/not_authorized/request_pending),
    and contract schemas when available (ERR-003/CUI-703/704)."""
    return admin.get_capability_detail(capability_ref)


# ---------------------------------------------------------- notifications ---
#
# Prompt 09-01 (UI-EVOL-01, ui 13 §2/§7): the NotificationCenter
# administration surface. Reads are wide (the local UI sees the centre);
# marking read is the only write here, and the Core owns it (a plugin can
# never mark its own notifications read, ARCH-001/STOR-002). The action
# request answers and the export belong to 09-02/09-03.


@admin_router.get("/notifications", dependencies=[Authorized])
async def list_notifications(
    admin: AdminDep,
    category: Annotated[
        str | None, Query(description="Filter by category: informative | interactive")
    ] = None,
    level: Annotated[
        str | None, Query(description="Filter by level: info | success | warning | error")
    ] = None,
    priority: Annotated[
        str | None, Query(description="Filter by priority: low | normal | critical")
    ] = None,
    source: Annotated[
        str | None, Query(description="Filter by source: core or plugin:<id>")
    ] = None,
    request_state: Annotated[
        str | None,
        Query(
            description=(
                "Filter by request state: pending | accepted | rejected | expired | cancelled"
            )
        ),
    ] = None,
    read: Annotated[bool | None, Query(description="Filter by read flag")] = None,
    limit: Annotated[
        int | None, Query(ge=1, le=200, description="Page size (default 50, max 200)")
    ] = None,
    cursor: Annotated[str | None, Query(description="Opaque pagination cursor")] = None,
) -> NotificationListResponse:
    """Paginated notification history with filters (CUI-1305) + counters."""
    return admin.list_notifications(
        category=category,
        level=level,
        priority=priority,
        source=source,
        request_state=request_state,
        read=read,
        limit=limit,
        cursor=cursor,
    )


@admin_router.get("/notifications/counters", dependencies=[Authorized])
async def notification_counters(admin: AdminDep) -> NotificationCountersResponse:
    """Unread bell badge + pending critical requests (CUI-1303)."""
    return admin.notification_counters()


@admin_router.post("/notifications/read-all", dependencies=[Authorized])
async def mark_all_notifications_read(admin: AdminDep) -> NotificationBulkReadResponse:
    """Global "mark all read" (CUI-1303): publishes ``core.notification.read``."""
    return admin.mark_all_notifications_read()


# Prompt 09-02 (UI-EVOL-02, ui 13 §4/§5): the action-request administration.
# Declared before the ``{notification_id}`` routes so ``requests`` is never
# captured as an identifier. Answering is the only human write; the Core never
# executes the chosen action (CUI-1308) and the second answer is idempotent
# (CUI-1309).


@admin_router.get("/notifications/requests", dependencies=[Authorized])
async def list_action_requests(
    admin: AdminDep,
    state: Annotated[
        str | None,
        Query(
            description=(
                "Filter by request state: pending | accepted | rejected | expired | cancelled"
            )
        ),
    ] = None,
    source: Annotated[
        str | None, Query(description="Filter by emitter source: plugin:<id>")
    ] = None,
    limit: Annotated[
        int, Query(ge=1, le=200, description="Maximum requests returned (default 50)")
    ] = 50,
) -> ActionRequestListResponse:
    """Action requests by state/source (CUI-1311)."""
    return admin.list_action_requests(state=state, source=source, limit=limit)


@admin_router.get("/notifications/requests/{request_id}", dependencies=[Authorized])
async def get_action_request(request_id: str, admin: AdminDep) -> ActionRequestModel:
    """Detail of one request: state, decision history, validated target."""
    return admin.get_action_request(request_id)


@admin_router.post("/notifications/requests/{request_id}/respond", dependencies=[Authorized])
async def respond_action_request(
    request_id: str,
    body: ActionRequestRespondBody,
    admin: AdminDep,
) -> ActionRequestResponse:
    """Answer a pending request (accept/reject, idempotent CUI-1309)."""
    return admin.respond_action_request(
        request_id,
        action_id=body.action_id,
        decision=body.decision,
        answered_by=body.answered_by,
    )


@admin_router.get("/notifications/{notification_id}", dependencies=[Authorized])
async def get_notification(notification_id: str, admin: AdminDep) -> NotificationModel:
    """Detail of one notification (persisted after any toast, CUI-1304)."""
    return admin.get_notification(notification_id)


@admin_router.post("/notifications/{notification_id}/read", dependencies=[Authorized])
async def mark_notification_read(notification_id: str, admin: AdminDep) -> NotificationReadResponse:
    """Mark one notification read (idempotent), publish the change."""
    return admin.mark_notification_read(notification_id)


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
