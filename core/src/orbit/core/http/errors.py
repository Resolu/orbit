"""Common error responses of the HTTP boundaries (arch. 10 §9).

The shared serializer of the common error format: a canonical code, a
safe message, the ``request_id`` correlation id and optional schematised
details — never a stack trace, never a system path (API-ERR-001/002).
Any HTTP-facing module (the Core application of
:mod:`orbit.core.http.app`, the plugin-route boundary of
:mod:`orbit.core.api_gateway.routes`) builds its failures through this
single helper so the format stays identical everywhere.
"""

from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse

from orbit.core.errors import ErrorCode

__all__ = ["error_response", "status_for"]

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


def status_for(code: ErrorCode) -> int:
    """The HTTP status of one canonical error code."""
    return _ERROR_STATUS.get(code, 500)


def error_response(
    *,
    code: ErrorCode,
    message: str,
    request_id: str,
    status: int,
    details: dict[str, Any] | None = None,
    plugin_id: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build a common-format error response (arch. 10 §9, API-ERR-001/002).

    The body is ``{error: {code, message, plugin_id?, request_id, details}}``
    with a canonical code — never a stack trace, never a system path.
    """
    error: dict[str, Any] = {"code": code.value, "message": message, "request_id": request_id}
    if plugin_id is not None:
        error["plugin_id"] = plugin_id
    error["details"] = details or {}
    response_headers = {"X-Request-Id": request_id}
    if headers:
        response_headers.update(headers)
    return JSONResponse(status_code=status, content={"error": error}, headers=response_headers)
