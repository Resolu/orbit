"""FastAPI application of the Orbit Core HTTP server (DEC-P01, arch. 10).

Routes cover the internal Core namespace ``/api/core/`` (arch. 10 §4):
the extended health report and the administration API of prompt 04-04
(module :mod:`orbit.core.api`), plus the declarative plugin-view contract
``/api/plugins/{id}/ui/...`` of prompts 03-06 §5.2 / 04-07. The health
endpoint reports the application state plus the state of every registered
component (prompt 01-02 §5.7); past shutdown it answers with the common
error format of architecture 10 §9.

Cross-cutting concerns applied to **every** request (arch. 10 §9, arch. 03
§6): a generated ``request_id`` returned in the ``X-Request-Id`` header and
bound to the log correlation context, plus the common error format
(API-ERR-001/002 — never a raw exception, never a stack trace or a system
path in a response).
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Protocol

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from orbit.core.api.plugin_ui_routes import plugin_ui_router
from orbit.core.api.routes import admin_router
from orbit.core.errors import ErrorCode, OrbitError, structured_from_exception
from orbit.core.logging.context import bind_context

#: Canonical error code reported when the core cannot serve a request.
HEALTH_ERROR_CODE = "CAPABILITY_UNAVAILABLE"

#: Application states in which the health endpoint reports unavailability.
_UNAVAILABLE_STATES = frozenset({"stopped", "failed"})

#: Canonical error code → HTTP status mapping (arch. 10 §9/§10).
_ERROR_STATUS: dict[ErrorCode, int] = {
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.UNAUTHENTICATED: 401,
    ErrorCode.PERMISSION_DENIED: 403,
    ErrorCode.VALIDATION_FAILED: 422,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.PLUGIN_INACTIVE: 503,
    ErrorCode.CAPABILITY_UNAVAILABLE: 503,
    ErrorCode.PLUGIN_ERROR: 502,
    ErrorCode.TIMEOUT: 504,
    ErrorCode.INTERNAL: 500,
}

logger = logging.getLogger("orbit.core.http")


class CoreSnapshotProvider(Protocol):
    """Anything able to expose the application state and its component states."""

    def current_state(self) -> str:
        """Return the current application state (``starting``, ``running``, ...)."""
        ...

    def component_states(self) -> dict[str, str]:
        """Return the state of every registered component, keyed by name."""
        ...


def error_response(
    *,
    code: ErrorCode,
    message: str,
    request_id: str,
    status: int,
    details: dict[str, Any] | None = None,
    plugin_id: str | None = None,
) -> JSONResponse:
    """Build a common-format error response (arch. 10 §9, API-ERR-001/002).

    The body is ``{error: {code, message, plugin_id?, request_id, details}}``
    with a canonical code — never a stack trace, never a system path.
    """
    error: dict[str, Any] = {"code": code.value, "message": message, "request_id": request_id}
    if plugin_id is not None:
        error["plugin_id"] = plugin_id
    error["details"] = details or {}
    return JSONResponse(
        status_code=status, content={"error": error}, headers=_request_header(request_id)
    )


def _request_header(request_id: str) -> dict[str, str]:
    return {"X-Request-Id": request_id}


def _status_for(code: ErrorCode) -> int:
    return _ERROR_STATUS.get(code, 500)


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
        status = getattr(exc, "http_status", None) or _status_for(exc.code)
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
) -> FastAPI:
    """Create the FastAPI application served by the Core.

    Args:
        snapshot: Provider of the application state and component states
            (the :class:`orbit.core.app.OrbitApp` bootstrap).
        admin_api: Optional :class:`orbit.core.api.service.CoreAdminApi`
            instance, when already constructed. It is also reachable at
            request time through ``app.state.core_admin_api`` so the
            bootstrap can wire it after the app creation (GLOB-004).

    Returns:
        The FastAPI application, with only ``/api/core/`` routes mounted.
    """
    application = FastAPI(
        title="Orbit Core",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/core/openapi.json",
    )
    application.state.core_snapshot = snapshot
    application.state.core_admin_api = admin_api
    application.add_middleware(RequestIdMiddleware)
    _install_exception_handlers(application)
    application.include_router(admin_router)
    application.include_router(plugin_ui_router)
    return application
