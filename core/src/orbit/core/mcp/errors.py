"""MCP ↔ Orbit error mapping (prompt 08-01, arch. 13 §7, API-ERR-002).

The gateway never lets an Orbit exception cross the MCP boundary raw. The
documented table is applied line by line:

==============================  =========================  ==============================
MCP error                       Orbit code                 Gateway behaviour
==============================  =========================  ==============================
``MethodNotFound``              ``NOT_FOUND``              unknown/withdrawn object
``InvalidParams``               ``VALIDATION_FAILED``      schema not respected
internal timeout                ``TIMEOUT`` → ``INTERNAL``  the Orbit timeout is masked
plugin stopped/paused           ``INTERNAL``               message ``CAPABILITY_UNAVAILABLE``
permission refused              ``INTERNAL``               message ``PERMISSION_DENIED``,
                                                            always audited upstream
==============================  =========================  ==============================

Messages carry the canonical Orbit code and a short cause only: never a
stack trace, a system path or a raw exception text (API-ERR-002).
"""

from __future__ import annotations

from dataclasses import dataclass

from mcp.shared.exceptions import McpError
from mcp.types import INTERNAL_ERROR, INVALID_PARAMS, METHOD_NOT_FOUND, ErrorData

from orbit.sdk.errors import (
    CapabilityNotFound,
    CapabilityUnavailable,
    OperationTimeout,
    PermissionDenied,
    QuotaExceeded,
    SdkError,
    ValidationFailed,
)

__all__ = [
    "ORBIT_TO_MCP",
    "McpErrorMapping",
    "McpPrincipalError",
    "map_orbit_error",
    "to_mcp_error",
]


class McpPrincipalError(Exception):
    """No resolvable principal for an MCP client (MCP-AUTH-001).

    The gateway refuses the client instead of serving it anonymously: the
    permission model requires a principal for every decision.
    """


@dataclass(frozen=True, slots=True)
class McpErrorMapping:
    """The MCP projection of one Orbit error (arch. 13 §7).

    Attributes:
        code: The JSON-RPC error code returned to the MCP client.
        orbit_code: The canonical Orbit code carried in the message.
        message: The safe, client-facing message (no stack trace, no path).
    """

    code: int
    orbit_code: str
    message: str


#: The documented table as data (unit-tested line by line, arch. 13 §7).
ORBIT_TO_MCP: dict[str, tuple[int, str]] = {
    "NOT_FOUND": (METHOD_NOT_FOUND, "NOT_FOUND"),
    "VALIDATION_FAILED": (INVALID_PARAMS, "VALIDATION_FAILED"),
    "TIMEOUT": (INTERNAL_ERROR, "INTERNAL: TIMEOUT"),
    "CAPABILITY_UNAVAILABLE": (INTERNAL_ERROR, "INTERNAL: CAPABILITY_UNAVAILABLE"),
    "PERMISSION_DENIED": (INTERNAL_ERROR, "INTERNAL: PERMISSION_DENIED"),
    "QUOTA_EXCEEDED": (INTERNAL_ERROR, "INTERNAL: QUOTA_EXCEEDED"),
    "INTERNAL": (INTERNAL_ERROR, "INTERNAL"),
}


def map_orbit_error(error: BaseException) -> McpErrorMapping:
    """Project one Orbit error onto the MCP error model (arch. 13 §7).

    Args:
        error: The exception raised by the gateway invocation pipeline.

    Returns:
        The explicit mapping: a malformed or unknown failure is always an
        ``INTERNAL`` error, never a leaked exception.
    """
    if isinstance(error, CapabilityNotFound):
        return McpErrorMapping(
            code=METHOD_NOT_FOUND,
            orbit_code="NOT_FOUND",
            message=f"NOT_FOUND: {error}",
        )
    if isinstance(error, ValidationFailed):
        return McpErrorMapping(
            code=INVALID_PARAMS,
            orbit_code="VALIDATION_FAILED",
            message=f"VALIDATION_FAILED: {error}",
        )
    if isinstance(error, OperationTimeout):
        # The Orbit timeout is masked: the MCP client sees an internal error.
        return McpErrorMapping(
            code=INTERNAL_ERROR,
            orbit_code="TIMEOUT",
            message="INTERNAL: TIMEOUT",
        )
    if isinstance(error, CapabilityUnavailable):
        return McpErrorMapping(
            code=INTERNAL_ERROR,
            orbit_code="CAPABILITY_UNAVAILABLE",
            message="INTERNAL: CAPABILITY_UNAVAILABLE",
        )
    if isinstance(error, PermissionDenied):
        # The refusal itself was audited by the PermissionManager: the
        # message states it explicitly, a silent absence is a defect.
        return McpErrorMapping(
            code=INTERNAL_ERROR,
            orbit_code="PERMISSION_DENIED",
            message="INTERNAL: PERMISSION_DENIED",
        )
    if isinstance(error, QuotaExceeded):
        return McpErrorMapping(
            code=INTERNAL_ERROR,
            orbit_code="QUOTA_EXCEEDED",
            message="INTERNAL: QUOTA_EXCEEDED",
        )
    if isinstance(error, SdkError):
        return McpErrorMapping(
            code=INTERNAL_ERROR,
            orbit_code="INTERNAL",
            message="INTERNAL",
        )
    return McpErrorMapping(code=INTERNAL_ERROR, orbit_code="INTERNAL", message="INTERNAL")


def to_mcp_error(error: BaseException) -> McpError:
    """Build the :class:`McpError` returned to the client for ``error``."""
    mapping = map_orbit_error(error)
    return McpError(ErrorData(code=mapping.code, message=mapping.message))
