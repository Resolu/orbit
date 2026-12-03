"""JSON-RPC 2.0 messages and canonical error codes of ``orbit.ipc/1``.

Errors crossing the channel are data, never exceptions or tracebacks. Each
carries a canonical name from the SDK error taxonomy (arch. 07 §7) plus a
JSON-RPC numeric code in the server-error range. The Core turns the canonical
name back into an SDK exception; no stack trace or filesystem path is sent.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from orbit.sdk.errors import (
    CapabilityNotFound,
    CapabilityUnavailable,
    OperationTimeout,
    PermissionDenied,
    PluginUnloadedError,
    QuotaExceeded,
    SdkError,
)

__all__ = [
    "AUTHENTICATION_ERROR",
    "INTERNAL_ERROR",
    "INVALID_REQUEST",
    "PROTOCOL_ERROR",
    "RpcError",
    "canonical_to_sdk_error",
    "error_from_mapping",
]

#: JSON-RPC error codes used by ``orbit.ipc/1`` (server-error range).
INVALID_REQUEST: int = -32600
AUTHENTICATION_ERROR: int = -32001
PROTOCOL_ERROR: int = -32002
UNSUPPORTED_PROTOCOL: int = -32003
INTERNAL_ERROR: int = -32004

#: Canonical error name → JSON-RPC code. Adding a name is a protocol MINOR.
ERROR_CODES: dict[str, int] = {
    "InvalidRequest": INVALID_REQUEST,
    "AuthenticationError": AUTHENTICATION_ERROR,
    "ProtocolError": PROTOCOL_ERROR,
    "UnsupportedProtocolVersion": UNSUPPORTED_PROTOCOL,
    "InternalError": INTERNAL_ERROR,
    "OperationTimeout": -32101,
    "PluginUnloadedError": -32102,
    "PermissionDenied": -32103,
    "CapabilityNotFound": -32104,
    "CapabilityUnavailable": -32105,
    "PluginImportFailed": -32106,
    "PluginInitializationFailed": -32107,
    "IdentityMismatch": -32108,
    # Prompt 05-02 (protocol MINOR, DEC-P10): the canonical quota error of
    # the capability invocations crosses the channel (arch. 07 §7).
    "QuotaExceeded": -32109,
    "SdkError": -32110,
}


@dataclass(slots=True)
class RpcError(Exception):
    """A structured, serialisable ``orbit.ipc/1`` error.

    Attributes:
        canonical: Stable name understood by both sides.
        message: Short, human-readable English detail.
        data: Optional JSON-ready details (no paths, no tracebacks).
    """

    canonical: str
    message: str
    data: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Exception.args must be populated for readable tracebacks on the
        # Core side. The dataclass is intentionally not frozen so context
        # managers can set `__traceback__` on a raised RpcError.
        self.args = (self.message,)

    @property
    def code(self) -> int:
        """JSON-RPC code paired with the canonical error name."""
        return ERROR_CODES.get(self.canonical, INTERNAL_ERROR)

    def to_mapping(self) -> dict[str, Any]:
        """Serialise the error into a JSON-RPC error object."""
        payload: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "canonical": self.canonical,
        }
        if self.data:
            payload["data"] = dict(self.data)
        return payload


def error_from_mapping(payload: Mapping[str, Any]) -> RpcError:
    """Rebuild an :class:`RpcError` from a validated JSON-RPC error object."""
    canonical = str(payload.get("canonical", "InternalError"))
    return RpcError(
        canonical=canonical,
        message=str(payload.get("message", "orbit.ipc error")),
        data=dict(payload.get("data", {})),
    )


def canonical_to_sdk_error(error: RpcError) -> SdkError:
    """Translate a canonical IPC error into the public SDK error contract."""
    kinds: dict[str, type[SdkError]] = {
        "OperationTimeout": OperationTimeout,
        "PluginUnloadedError": PluginUnloadedError,
        "PermissionDenied": PermissionDenied,
        "CapabilityNotFound": CapabilityNotFound,
        "CapabilityUnavailable": CapabilityUnavailable,
        "QuotaExceeded": QuotaExceeded,
    }
    kind = kinds.get(error.canonical, SdkError)
    return kind(error.message)
