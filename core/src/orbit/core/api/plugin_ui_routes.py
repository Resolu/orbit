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

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from orbit.core.errors import ErrorCode, NotFoundError, OrbitError
from orbit.core.ui.descriptors import ViewDescriptorRegistry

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
