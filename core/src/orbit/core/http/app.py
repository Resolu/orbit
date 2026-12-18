"""FastAPI application of the Orbit Core HTTP server (DEC-P01, arch. 10).

Routes cover the internal Core namespace ``/api/core/`` (arch. 10 §4):
the extended health report and the administration API of prompt 04-04
(module :mod:`orbit.core.api`), the declarative plugin-view contract
``/api/plugins/{id}/ui/...`` of prompts 03-06 §5.2 / 04-07, and — since
prompt 07-01 — the **generic** plugin-route pattern
``/api/plugins/{...}`` of the ApiGateway (module
:mod:`orbit.core.api_gateway.routes`): the framework never learns
individual plugin routes (API-RT-001), every resolution happens in the
Core dispatch table. The health endpoint reports the application state
plus the state of every registered component (prompt 01-02 §5.7); past
shutdown it answers with the common error format of architecture 10
§9.

The aggregated OpenAPI document ``/api/core/openapi.json`` (Core +
active plugin routes, arch. 10 §7) is served by the ApiGateway router —
the framework's own generated endpoint stays disabled so the single
document is the aggregated one.

Cross-cutting concerns applied to **every** request (arch. 10 §9, arch. 03
§6): a generated ``request_id`` returned in the ``X-Request-Id`` header and
bound to the log correlation context, plus the common error format
(API-ERR-001/002 — never a raw exception, never a stack trace or a system
path in a response).
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any, Protocol

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from orbit.core.api.plugin_ui_routes import plugin_ui_router
from orbit.core.api.routes import admin_router
from orbit.core.api_gateway.routes import api_gateway_router
from orbit.core.errors import ErrorCode, OrbitError, structured_from_exception
from orbit.core.http.cors import TauriCorsMiddleware
from orbit.core.http.errors import error_response, status_for
from orbit.core.http.static_ui import install_ui_static
from orbit.core.logging.context import bind_context

#: Canonical error code reported when the core cannot serve a request.
HEALTH_ERROR_CODE = "CAPABILITY_UNAVAILABLE"

#: Application states in which the health endpoint reports unavailability.
_UNAVAILABLE_STATES = frozenset({"stopped", "failed"})

logger = logging.getLogger("orbit.core.http")


class CoreSnapshotProvider(Protocol):
    """Anything able to expose the application state and its component states."""

    def current_state(self) -> str:
        """Return the current application state (``starting``, ``running``, ...)."""
        ...

    def component_states(self) -> dict[str, str]:
        """Return the state of every registered component, keyed by name."""
        ...


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Generate the ``request_id`` of each request (arch. 03 §6).

    The id is stamped on ``request.state``, bound to the log correlation
    context for the whole handling scope (propagated to logs — including
    background tasks spawned from the request, which inherit the context)
    and echoed back in the ``X-Request-Id`` response header.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = f"req_{uuid.uuid4().hex}"
        request.state.request_id = request_id
        with bind_context(request_id=request_id):
            response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response


def _install_exception_handlers(app: FastAPI) -> None:
    """Common error format on every failure path (arch. 10 §9).

    Handlers keep the whole exception material in the Core logs only
    (API-ERR-002): the client receives the canonical code, a safe message
    and the ``request_id`` correlation id.
    """

    @app.exception_handler(OrbitError)
    async def orbit_error_handler(request: Request, exc: OrbitError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "")
        status = getattr(exc, "http_status", None) or status_for(exc.code)
        return error_response(
            code=exc.code,
            message=exc.message,
            request_id=request_id,
            status=status,
            details=exc.details,
            plugin_id=exc.plugin_id,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "")
        details = {
            "violations": [
                {
                    "loc": [str(part) for part in error.get("loc", [])],
                    "message": str(error.get("msg", "invalid value")),
                }
                for error in exc.errors()
            ]
        }
        return error_response(
            code=ErrorCode.VALIDATION_FAILED,
            message="The request payload is invalid.",
            request_id=request_id,
            status=422,
            details=details,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "")
        code = ErrorCode.NOT_FOUND if exc.status_code == 404 else ErrorCode.VALIDATION_FAILED
        return error_response(
            code=code,
            message=str(exc.detail),
            request_id=request_id,
            status=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def internal_error_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "")
        structured = structured_from_exception(exc)
        logger.exception(
            "Unhandled exception on %s %s (request_id=%s)",
            request.method,
            request.url.path,
            request_id,
        )
        return error_response(
            code=ErrorCode.INTERNAL,
            message=structured["error"]["message"],
            request_id=request_id,
            status=500,
        )


def create_core_http_app(
    snapshot: CoreSnapshotProvider,
    *,
    admin_api: Any = None,
    ui_web_dir: Path | None = None,
) -> FastAPI:
    """Create the FastAPI application served by the Core.

    Args:
        snapshot: Provider of the application state and component states
            (the :class:`orbit.core.app.OrbitApp` bootstrap).
        admin_api: Optional :class:`orbit.core.api.service.CoreAdminApi`
            instance, when already constructed. It is also reachable at
            request time through ``app.state.core_admin_api`` so the
            bootstrap can wire it after the app creation (GLOB-004).
        ui_web_dir: Optional directory of the static web UI build served
            by the Core at ``/`` and ``/ui/`` (prompt 13-01, DEC-T04). When
            omitted, no static route is installed (tests and tooling that
            only exercise the API).

    Returns:
        The FastAPI application: the ``/api/core/`` administration
        surface, the plugin-view contract and the **generic**
        plugin-route pattern of the ApiGateway (prompt 07-01). The
        aggregated OpenAPI document of arch. 10 §7 is served by the
        ApiGateway router; the framework's own generated endpoint stays
        disabled so ``/api/core/openapi.json`` is the single aggregated
        document. When ``ui_web_dir`` is given, the static UI build is
        served last so its SPA fallback never shadows the API.
    """
    application = FastAPI(
        title="Orbit Core",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    application.state.core_snapshot = snapshot
    application.state.core_admin_api = admin_api
    application.add_middleware(RequestIdMiddleware)
    # Outermost: the desktop webview is cross-origin to the loopback Core
    # (prompt 13-02); the allowance is limited to the Tauri origins.
    application.add_middleware(TauriCorsMiddleware)
    _install_exception_handlers(application)
    application.include_router(admin_router)
    application.include_router(plugin_ui_router)
    application.include_router(api_gateway_router)
    # Static UI last: its catch-all must never shadow the API routers
    # (prompt 13-01, DEC-T04).
    if ui_web_dir is not None:
        install_ui_static(application, ui_web_dir)
    return application
