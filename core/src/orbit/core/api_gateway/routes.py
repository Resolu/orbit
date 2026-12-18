"""HTTP boundary of the plugin routes (prompt 07-01, arch. 10 §4/§7).

The framework knows exactly **one** generic pattern for every plugin
route (API-RT-001):

```text
ANY /api/plugins/{plugin_id}/{api_name}/v{major}/{...path}
```

The resolution of ``(plugin_id, api_name, major, path)`` — including the
HTTP method match — happens in the Core dispatch table
(:class:`~orbit.core.api_gateway.gateway.ApiGateway`), never in the
framework's routing table. No route is ever mounted or unmounted here:
activations and deactivations only mutate the Core table.

Discovery endpoints (arch. 10 §7, additive to the administration API):

| Route | Rôle |
|---|---|
| ``GET /api/plugins`` | Inventory of the active plugins and their surfaces |
| ``GET /api/plugins/{id}/openapi.json`` | Per-plugin document, from the declared schemas |
| ``GET /api/core/openapi.json`` | Aggregated document (Core + active plugin routes) |

Authentication (API-AUTH-001, OQ-05/DEC-V23, prompt 07-02): every
endpoint — discovery included — resolves a **principal** at the boundary
(:meth:`CoreAdminApi.authenticate_gateway_request`):

- the **local loopback token**, from a loopback client only, is attributed
  to the internal ``user`` principal (``LOCAL_PRINCIPAL``, arch. 10 §8);
- a **named external API key** is attributed to ``http-client:<name>``.

Authentication and authorization stay two distinct steps: a valid key is
never a right. The plugin dispatch then re-evaluates the PermissionManager
for the resolved principal on **every** invocation (CORE-006, no cache), so
an external principal is refused **by default** (API-AUTH-001) unless a
grant covers the exact surface. Every authenticated request is journalised
(principal, route, decision, Core-measured latency) in the AuditLog.

Every failure — here or inside the gateway — is serialized in the
common error format (API-ERR-001/002); a 503 additionally carries
``Retry-After`` (arch. 10 §4) and a 429 the quota window
(``RATE_LIMIT_RETRY_AFTER_SECONDS``).
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from orbit.core.api.service import CoreAdminApi
from orbit.core.api_gateway.gateway import RETRY_AFTER_SECONDS, ApiGateway
from orbit.core.errors import ErrorCode, NotFoundError, OrbitError, ValidationError
from orbit.core.http.errors import error_response, status_for
from orbit.sdk.api import ALLOWED_METHODS

__all__ = ["api_gateway_router"]

#: The gateway router: discovery endpoints first, the generic dispatch
#: pattern last (Starlette matches routes in declaration order — a
#: specific path must never fall into the catch-all).
api_gateway_router = APIRouter()

#: Version segment grammar of the URL: ``v<major>`` (API-VER-001).
_VERSION_SEGMENT_RE = re.compile(r"^v([1-9][0-9]*)$")

#: ``Retry-After`` of a 429: the sliding window of the quota enforcer is one
#: minute (arch. 12 §8), so a refused principal may retry after it.
RATE_LIMIT_RETRY_AFTER_SECONDS: int = 60


def _gateway(request: Request) -> ApiGateway:
    """Resolve the ApiGateway at request time (GLOB-004): until the
    bootstrap registers it, the endpoints answer
    ``CAPABILITY_UNAVAILABLE`` instead of failing."""
    gateway = cast("ApiGateway | None", getattr(request.app.state, "api_gateway", None))
    if gateway is None:
        msg = "The plugin api gateway is not wired yet."
        raise OrbitError(msg, code=ErrorCode.CAPABILITY_UNAVAILABLE)
    return gateway


def _admin(request: Request) -> CoreAdminApi:
    """Resolve the Core administration API (auth/audit owner) at request time."""
    admin = cast("CoreAdminApi | None", getattr(request.app.state, "core_admin_api", None))
    if admin is None:
        msg = "The Core administration API is not wired yet."
        raise OrbitError(msg, code=ErrorCode.CAPABILITY_UNAVAILABLE)
    return admin


def _principal(request: Request, admin: Annotated[CoreAdminApi, Depends(_admin)]) -> str:
    """Resolve the authenticated principal of one gateway request.

    External authentication only (who is calling): a local loopback token
    maps to ``user``, a named key to ``http-client:<name>``. Authorizing the
    invoked surface is the PermissionManager's job, later (API-AUTH-001).
    """
    return admin.authenticate_gateway_request(request)


@contextmanager
def _audited_request(
    admin: CoreAdminApi, request: Request, principal: str
) -> Iterator[dict[str, Any]]:
    """Journal one gateway request with its decision and Core-side latency.

    The latency is measured around the Core handling (before/after the
    dispatch), never taken from a client metric (prompt 07-02 §12). The
    outcome dict is mutated by the handler: a caught failure sets the
    ``denied`` decision and the HTTP status, a success the served status.
    """
    started = time.perf_counter()
    outcome: dict[str, Any] = {"decision": "allowed", "status": 200}
    try:
        yield outcome
    except OrbitError as error:
        outcome["decision"] = "denied"
        outcome["status"] = status_for(error.code)
        outcome["error_code"] = error.code.value
        raise
    finally:
        details: dict[str, Any] = {"method": request.method}
        if "error_code" in outcome:
            details["error_code"] = outcome["error_code"]
        admin.journal_api_request(
            principal=principal,
            route=request.url.path,
            decision=str(outcome["decision"]),
            status=int(outcome["status"]),
            request_id=getattr(request.state, "request_id", ""),
            latency_ms=(time.perf_counter() - started) * 1000.0,
            details=details,
        )


GatewayDep = Annotated[ApiGateway, Depends(_gateway)]
AdminDep = Annotated[CoreAdminApi, Depends(_admin)]
PrincipalDep = Annotated[str, Depends(_principal)]
Authorized = Depends(_principal)


# ------------------------------------------------------------------ discovery ---


@api_gateway_router.get("/api/plugins", dependencies=[Authorized])
async def list_plugin_apis(
    gateway: GatewayDep, admin: AdminDep, principal: PrincipalDep, request: Request
) -> dict[str, Any]:
    """Inventory of the active plugins and their api surfaces (arch. 10
    §7) — a wide read: discovery is never authorization (ARCH-004)."""
    with _audited_request(admin, request, principal):
        return {"plugins": gateway.api_inventory()}


@api_gateway_router.get(
    "/api/plugins/{plugin_id}/openapi.json",
    dependencies=[Authorized],
)
async def get_plugin_openapi(
    plugin_id: str,
    gateway: GatewayDep,
    admin: AdminDep,
    principal: PrincipalDep,
    request: Request,
) -> dict[str, Any]:
    """The OpenAPI document of one plugin, generated from its declared
    route schemas (arch. 10 §7).

    The document is runtime state: an unknown plugin answers the
    standard 404, a known but non-serving plugin answers 503 (its routes
    are withdrawn — retry after activation).
    """
    with _audited_request(admin, request, principal):
        return gateway.plugin_openapi(plugin_id)


@api_gateway_router.get("/api/core/openapi.json", dependencies=[Authorized])
async def get_aggregated_openapi(
    request: Request, admin: AdminDep, principal: PrincipalDep
) -> dict[str, Any]:
    """The aggregated OpenAPI document: the Core surface plus the routes
    of the active plugins (arch. 10 §7).

    Without a wired gateway (e.g. a minimal app mounting only the admin
    surface), the document degrades gracefully to the Core spec alone —
    the route stays available and authenticated, only plugin paths are
    absent. This keeps the admin API contract (prompt 04-04) intact when
    the gateway is not bootstrapped.
    """
    with _audited_request(admin, request, principal):
        spec = dict(cast("dict[str, Any]", request.app.openapi()))
        paths = dict(spec.get("paths") or {})
        gateway = cast("ApiGateway | None", getattr(request.app.state, "api_gateway", None))
        if gateway is not None:
            paths.update(gateway.plugin_openapi_paths())
        spec["paths"] = paths
        return spec


# -------------------------------------------------------------------- dispatch ---


@api_gateway_router.api_route(
    "/api/plugins/{plugin_id}/{api_name}/{version_segment}/{rest:path}",
    methods=sorted(ALLOWED_METHODS),
    dependencies=[Authorized],
)
async def invoke_plugin_route(
    plugin_id: str,
    api_name: str,
    version_segment: str,
    rest: str,
    request: Request,
    gateway: GatewayDep,
    admin: AdminDep,
    principal: PrincipalDep,
) -> JSONResponse:
    """The single generic pattern of every plugin route (API-RT-001).

    The framework matches nothing but this shape; the Core dispatch
    table resolves ``(plugin_id, api_name, major, method, path)``, runs
    the CORE-006 pipeline for the **resolved** principal and returns the
    plugin response. The pipeline call is offloaded to a worker thread:
    the Core loop stays free and the plugin handler is marshalled back
    onto it (DEC-P02).
    """
    request_id = getattr(request.state, "request_id", "")
    with _audited_request(admin, request, principal) as outcome:
        version_match = _VERSION_SEGMENT_RE.fullmatch(version_segment)
        if version_match is None:
            msg = (
                f"Unknown api version segment {version_segment!r}: "
                "expected 'v<major>' (API-VER-001)"
            )
            raise NotFoundError(msg, plugin_id=plugin_id)
        raw_body = await request.body()
        body: Any = None
        if raw_body:
            try:
                body = json.loads(raw_body)
            except ValueError as error:
                msg = "The request body is not valid JSON."
                raise ValidationError(msg, plugin_id=plugin_id) from error
        try:
            result = await asyncio.to_thread(
                gateway.invoke_request,
                plugin_id=plugin_id,
                api_name=api_name,
                major=int(version_match.group(1)),
                method=request.method,
                path="/" + rest,
                query=dict(request.query_params),
                headers=dict(request.headers),
                body=body,
                request_id=request_id,
                principal=principal,
            )
        except OrbitError as error:
            # Common error format (API-ERR-001/002) with the explicit
            # Retry-After of every 503 (arch. 10 §4) and of a 429 quota
            # refusal (arch. 12 §8).
            status = status_for(error.code)
            outcome["decision"] = "denied"
            outcome["status"] = status
            outcome["error_code"] = error.code.value
            headers: dict[str, str] = {}
            if status == 503:
                headers["Retry-After"] = str(RETRY_AFTER_SECONDS)
            elif status == 429:
                headers["Retry-After"] = str(RATE_LIMIT_RETRY_AFTER_SECONDS)
            return error_response(
                code=error.code,
                message=error.message,
                request_id=request_id,
                status=status,
                details=error.details,
                plugin_id=error.plugin_id,
                headers=headers,
            )
        outcome["status"] = result.status
        response_headers = {str(key): str(value) for key, value in result.headers.items()}
        response_headers["X-Request-Id"] = request_id
        return JSONResponse(
            status_code=result.status, content=result.body, headers=response_headers
        )
