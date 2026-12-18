"""Routes of the declarative plugin-view contract (prompts 03-06 §5.2 and
04-07) under ``/api/plugins/{plugin_id}/ui/...``.

| Route | Verbe | Rôle |
|---|---|---|
| ``GET …/ui/views/{view_id}/descriptor`` | GET | Source of truth of ``orbit.view/1`` |
| ``PUT`` same path | PUT | Publication, ``revision`` strictly increasing (409 otherwise) |
| ``POST …/ui/invoke`` | POST | Action invocation of a plugin view |
| ``GET …/ui/i18n/{locale}`` | GET | Plugin i18n catalogue resolving the descriptor keys |

The ``/api/plugins/`` namespace stays out of ``/api/core``: these routes
serve the plugin views contract, not the administration surface (arch.
10 §4). Every route authenticates the loopback token (API-AUTH-001) and
answers in the common error format (arch. 10 §9).

The ``invoke`` endpoint is deliberately a **closed failure** in this
step: dispatching ``invoke`` actions to plugin handlers requires the
handler registry of the SDK/permissions phases (05/07). The shape of the
request and the typed error are already the final contract, so the UI
Host wires the real dispatch without a second migration.
"""

from __future__ import annotations

from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from orbit.core.errors import ErrorCode, NotFoundError, OrbitError
from orbit.core.http.errors import error_response
from orbit.core.ui.descriptors import ViewDescriptorRegistry
from orbit.core.ui.web_assets import (
    WebSessionQuotaError,
    WebSessionRegistry,
    format_iso,
)

#: Router of the plugin-view contract; every route requires the token.
plugin_ui_router = APIRouter(prefix="/api/plugins")


class ViewInvokeRequest(BaseModel):
    """Body of ``POST /api/plugins/{id}/ui/invoke`` (03-06 §5.2)."""

    view_id: str = Field(min_length=1, max_length=192)
    action: str = Field(min_length=1, max_length=64)
    invocation_id: str = Field(min_length=36, max_length=36)
    args: dict[str, Any] = Field(default_factory=dict)


class ViewInvokeResponse(BaseModel):
    """Response shape of the invoke contract (kept for the final dispatch)."""

    invocation_id: str
    status: str


def _registry(request: Request) -> ViewDescriptorRegistry:
    """Resolve the descriptor registry at request time (GLOB-004)."""
    registry = cast(
        "ViewDescriptorRegistry | None",
        getattr(request.app.state, "view_descriptor_registry", None),
    )
    if registry is None:
        msg = "The view descriptor registry is not wired yet."
        raise OrbitError(msg, code=ErrorCode.CAPABILITY_UNAVAILABLE)
    return registry


def _authorized(request: Request) -> None:
    """Loopback-token guard shared by every route (API-AUTH-001)."""
    admin = getattr(request.app.state, "core_admin_api", None)
    if admin is None:
        msg = "The Core administration API is not wired yet."
        raise OrbitError(msg, code=ErrorCode.CAPABILITY_UNAVAILABLE)
    admin.authenticate_request(request)


def _web_sessions(request: Request) -> WebSessionRegistry:
    """Resolve the web-session registry at request time (GLOB-004)."""
    sessions = cast(
        "WebSessionRegistry | None",
        getattr(request.app.state, "web_sessions", None),
    )
    if sessions is None:
        msg = "The web asset service is not wired yet."
        raise OrbitError(msg, code=ErrorCode.CAPABILITY_UNAVAILABLE)
    return sessions


WebSessionsDep = Annotated[WebSessionRegistry, Depends(_web_sessions)]


RegistryDep = Annotated[ViewDescriptorRegistry, Depends(_registry)]
Authorized = Depends(_authorized)


@plugin_ui_router.get(
    "/{plugin_id}/ui/views/{view_id}/descriptor",
    dependencies=[Authorized],
)
async def get_view_descriptor(
    plugin_id: str, view_id: str, registry: RegistryDep
) -> dict[str, Any]:
    """Serve the published ``orbit.view/1`` descriptor (source of truth).

    The URL carries the local view id; the stored key is the fully
    qualified ``<plugin-id>.<view-id>`` produced by the UiBridge.
    """
    return registry.get(plugin_id, f"{plugin_id}.{view_id}")


@plugin_ui_router.put(
    "/{plugin_id}/ui/views/{view_id}/descriptor",
    dependencies=[Authorized],
)
async def put_view_descriptor(
    plugin_id: str, view_id: str, request: Request, registry: RegistryDep
) -> dict[str, Any]:
    """Publish or replace a descriptor (``revision`` strictly increasing)."""
    try:
        body: Any = await request.json()
    except ValueError as error:
        msg = "The request body is not valid JSON."
        raise OrbitError(msg, code=ErrorCode.VALIDATION_FAILED) from error
    qualified_view_id = f"{plugin_id}.{view_id}"
    if isinstance(body, dict) and body.get("view_id") != qualified_view_id:
        msg = (
            f"The body view_id {body.get('view_id')!r} does not match "
            f"the URL {qualified_view_id!r}."
        )
        raise OrbitError(msg, code=ErrorCode.VALIDATION_FAILED, plugin_id=plugin_id)
    return registry.publish(plugin_id, body)


@plugin_ui_router.post("/{plugin_id}/ui/invoke", dependencies=[Authorized])
async def invoke_view_action(
    plugin_id: str, body: ViewInvokeRequest, registry: RegistryDep
) -> ViewInvokeResponse:
    """Invoke one action of a plugin view.

    This step validates the contract and answers a closed
    ``CAPABILITY_UNAVAILABLE`` failure: the handler registry that lets the
    Core dispatch ``invoke`` actions to plugin code arrives with the
    permissions/API-gateway phases (05/07). ``ui_service`` actions never
    reach this route — the UI Host executes them locally (03-06 §5.1).
    """
    # Contract validation first: the view must exist and be published.
    registry.get(plugin_id, body.view_id)
    msg = (
        "Plugin view handler invocation is not available yet; it arrives with "
        "the permission and API-gateway phases (arch. 12 §5, arch. 10)."
    )
    raise OrbitError(
        msg,
        code=ErrorCode.CAPABILITY_UNAVAILABLE,
        plugin_id=plugin_id,
        details={"invocation_id": body.invocation_id, "action": body.action},
    )


@plugin_ui_router.get(
    "/{plugin_id}/ui/i18n/{locale}",
    dependencies=[Authorized],
)
async def get_plugin_i18n_catalog(
    plugin_id: str, locale: str, registry: RegistryDep
) -> dict[str, str]:
    """Serve the plugin i18n catalogue of one locale (I18N-001).

    The Host resolves the descriptor keys against this catalogue (03-06
    §4.3). The loader is wired by the bootstrap with the plugins folder.
    """
    loader = registry.catalog_loader
    if loader is None:
        msg = "No plugin i18n catalogue loader is wired in this deployment."
        raise OrbitError(msg, code=ErrorCode.CAPABILITY_UNAVAILABLE, plugin_id=plugin_id)
    catalog = loader(plugin_id, locale)
    if catalog is None:
        msg = f"No i18n catalogue is published for plugin {plugin_id!r} locale {locale!r}."
        raise NotFoundError(msg, plugin_id=plugin_id)
    return catalog


# --------------------------------------------------------------- web sessions ---


@plugin_ui_router.post(
    "/{plugin_id}/ui/views/{view_id}/web-session",
    dependencies=[Authorized],
)
async def create_web_session(
    plugin_id: str,
    view_id: str,
    request: Request,
    sessions: WebSessionsDep,
) -> JSONResponse:
    """Open a web session for one web view (15-01 §5.4).

    The loopback token is required (the iframe never sees it). The answer
    carries the clear ticket exactly once; it is never logged nor stored.
    """
    try:
        grant = sessions.create(plugin_id, view_id)
    except WebSessionQuotaError as error:
        return error_response(
            code=ErrorCode.RATE_LIMITED,
            message=error.message,
            request_id=getattr(request.state, "request_id", ""),
            status=429,
            details=error.details or {},
            plugin_id=plugin_id,
            headers={"Retry-After": "1"},
        )
    return JSONResponse(
        status_code=201,
        content={
            "session_id": grant.session_id,
            "ticket": grant.ticket,
            "expires_at": grant.expires_at_iso(),
            "renew_after_seconds": grant.renew_after_seconds,
            "entry_path": grant.entry_path,
            "bridge_version": grant.bridge_version,
            # Declared capabilities of the view (15-01 §6.4/§6.5): the Host
            # answers `ui.ready` with them and refuses everything else. They
            # are discovery, never a grant: each call is revalidated.
            "bridge": list(grant.bridge),
        },
        headers={"Cache-Control": "no-store"},
    )


@plugin_ui_router.post(
    "/{plugin_id}/ui/views/{view_id}/web-session/{session_id}/renew",
    dependencies=[Authorized],
)
async def renew_web_session(
    plugin_id: str,
    view_id: str,
    session_id: str,
    request: Request,
    sessions: WebSessionsDep,
) -> JSONResponse:
    """Renew a session while the view is displayed (uniform 404 otherwise)."""
    expires_at = sessions.renew_for(plugin_id, view_id, session_id)
    if expires_at is None:
        raise NotFoundError("Not found.", plugin_id=plugin_id)

    return JSONResponse(
        status_code=200,
        content={"expires_at": format_iso(expires_at)},
        headers={"Cache-Control": "no-store"},
    )


@plugin_ui_router.delete(
    "/{plugin_id}/ui/views/{view_id}/web-session/{session_id}",
    dependencies=[Authorized],
)
async def delete_web_session(
    plugin_id: str,
    view_id: str,
    session_id: str,
    sessions: WebSessionsDep,
) -> Response:
    """Close a session (idempotent, never discloses its existence)."""
    sessions.revoke_for(plugin_id, view_id, session_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


#: Every method is matched on the asset path so an unsupported one is an
#: explicit 405 here, never a fall-through to the authenticated gateway route.
_WEB_ASSET_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]


@plugin_ui_router.api_route(
    "/{plugin_id}/ui/web/{ticket}/{asset_path:path}",
    methods=_WEB_ASSET_METHODS,
    include_in_schema=False,
)
@plugin_ui_router.api_route(
    "/{plugin_id}/ui/web/{ticket}/",
    methods=_WEB_ASSET_METHODS,
    include_in_schema=False,
)
@plugin_ui_router.api_route(
    "/{plugin_id}/ui/web/{ticket}",
    methods=_WEB_ASSET_METHODS,
    include_in_schema=False,
)
async def serve_web_asset(
    plugin_id: str,
    ticket: str,
    request: Request,
    sessions: WebSessionsDep,
    asset_path: str = "",
) -> Response:
    """Serve the assets of one web session (ticket only, no token).

    No administration authentication runs here and no principal is created:
    the ticket is only an asset-read capability of one plugin session.
    """
    if request.method not in ("GET", "HEAD"):
        return Response(
            status_code=405,
            headers={"Allow": "GET, HEAD", "Cache-Control": "no-store"},
        )
    client = request.client.host if request.client is not None else ""
    answer = sessions.serve(
        plugin_id=plugin_id,
        ticket=ticket,
        asset_path=asset_path,
        client=client,
    )
    headers = dict(answer.headers)
    headers.setdefault("Content-Length", str(len(answer.body)))
    body = b"" if request.method == "HEAD" else answer.body
    return Response(content=body, status_code=answer.status_code, headers=headers)
