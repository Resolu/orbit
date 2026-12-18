"""Shared structured error model of the Orbit Core (prompt 01-05,
arch. 10 §9, arch. 16 §2, API-ERR-001/002).

Every error that crosses a Core boundary (API, IPC, SDK — future prompts) is
represented **structurally**: a canonical, catalogued code, a message,
optional schematised details and the ``request_id`` correlation id. A raw
Python exception (with its stack trace or system paths) is never exposed to a
consumer (API-ERR-002); stack traces stay in the Core logs — see
:func:`structured_from_exception`, the conversion function used by the future
boundaries.

The canonical codes form a **closed catalogue** (:class:`ErrorCode`,
arch. 10 §9). Constructing an :class:`OrbitError` with a code outside the
catalogue is a development error and raises immediately.

SEC-004: sensitive keys and registered secret values are redacted from the
``details`` of the structured representation as well (see
:mod:`orbit.core.logging.redaction`).

Note (arch. 12 §7): this module is about **errors**, not about the AuditLog.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from enum import StrEnum
from typing import Any, Literal

from orbit.core.logging.redaction import mask_text, mask_value

__all__ = [
    "CANONICAL_ERROR_CODES",
    "CAPABILITY_UNAVAILABLE",
    "INTERNAL",
    "NOT_FOUND",
    "PERMISSION_DENIED",
    "PLUGIN_ERROR",
    "PLUGIN_INACTIVE",
    "RATE_LIMITED",
    "TIMEOUT",
    "UNAUTHENTICATED",
    "VALIDATION_FAILED",
    "CapabilityUnavailableError",
    "ErrorCode",
    "InternalError",
    "NotFoundError",
    "OrbitError",
    "OrbitTimeoutError",
    "PermissionDeniedError",
    "PluginError",
    "PluginInactiveError",
    "RateLimitedError",
    "UnauthenticatedError",
    "ValidationError",
    "structured_from_exception",
]

logger = logging.getLogger("orbit.core.errors")

#: Loggers used by :func:`structured_from_exception` when the caller does not
#: provide one; the full exception (with stack) goes to the Core logs only.
_CORE_ERROR_LOGGER = "orbit.core.errors"
_PLUGIN_ERROR_LOGGER = "orbit.core.errors.plugin"


class ErrorCode(StrEnum):
    """Closed catalogue of the canonical error codes (arch. 10 §9).

    The catalogue is closed by construction (an ``Enum``): a code that is not
    listed here cannot be created. Adding a code is a deliberate, reviewed
    change of this module.
    """

    NOT_FOUND = "NOT_FOUND"
    PLUGIN_INACTIVE = "PLUGIN_INACTIVE"
    CAPABILITY_UNAVAILABLE = "CAPABILITY_UNAVAILABLE"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    RATE_LIMITED = "RATE_LIMITED"
    PLUGIN_ERROR = "PLUGIN_ERROR"
    TIMEOUT = "TIMEOUT"
    INTERNAL = "INTERNAL"


#: Machine-readable form of the closed catalogue (for validation at
#: boundaries that receive codes as plain strings).
CANONICAL_ERROR_CODES: frozenset[str] = frozenset(code.value for code in ErrorCode)

#: Shorthand aliases kept stable for callers (arch. 10 §9 wording).
CAPABILITY_UNAVAILABLE = ErrorCode.CAPABILITY_UNAVAILABLE
INTERNAL = ErrorCode.INTERNAL
NOT_FOUND = ErrorCode.NOT_FOUND
PERMISSION_DENIED = ErrorCode.PERMISSION_DENIED
PLUGIN_ERROR = ErrorCode.PLUGIN_ERROR
PLUGIN_INACTIVE = ErrorCode.PLUGIN_INACTIVE
RATE_LIMITED = ErrorCode.RATE_LIMITED
TIMEOUT = ErrorCode.TIMEOUT
UNAUTHENTICATED = ErrorCode.UNAUTHENTICATED
VALIDATION_FAILED = ErrorCode.VALIDATION_FAILED

#: Source of an exception crossing a boundary; decides the fallback code and
#: the logger that receives the full stack (API-ERR-001).
ErrorSource = Literal["core", "plugin"]


def _coerce_code(code: str | ErrorCode) -> ErrorCode:
    """Validate ``code`` against the closed catalogue.

    Raises:
        ValueError: If ``code`` is not a catalogued canonical code — a
            development error, refused immediately (prompt 01-05 §5.5).
    """
    if isinstance(code, ErrorCode):
        return code
    try:
        return ErrorCode(code)
    except ValueError:
        msg = (
            f"Unknown error code {code!r}: canonical codes form a closed "
            f"catalogue (arch. 10 §9). Development error."
        )
        raise ValueError(msg) from None


def _json_safe(value: Any) -> Any:
    """Return a JSON-serialisable, redacted copy of ``value``.

    Values that cannot be represented are replaced by a type placeholder —
    never by ``repr()`` (which could leak system paths or payloads).
    """
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return f"<{type(value).__name__}>"


class OrbitError(Exception):
    """Base exception of the Orbit Core, carrying a structured payload.

    Attributes:
        code: Canonical code from the closed catalogue (:class:`ErrorCode`).
        message: Human-readable message, safe to expose (no stack, no
            system paths — API-ERR-002 is a construction requirement).
        details: Optional schematised details (JSON-serialisable mapping).
        request_id: Optional correlation id, tying the error to the log
            entries of the request that produced it (arch. 03 §6).
        plugin_id: Optional plugin identifier, when the error is attributable
            to a plugin (arch. 10 §9).

    Raises:
        ValueError: If ``code`` is not in the closed catalogue.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str | ErrorCode = ErrorCode.INTERNAL,
        details: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        plugin_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code: ErrorCode = _coerce_code(code)
        self.message: str = message
        self.details: dict[str, Any] | None = dict(details) if details is not None else None
        self.request_id: str | None = request_id
        self.plugin_id: str | None = plugin_id

    def to_structured(self) -> dict[str, Any]:
        """Return the exposed representation (arch. 10 §9 format).

        Guarantees (API-ERR-002): no stack trace, no system path, no
        non-serialisable value; sensitive ``details`` entries are redacted
        (SEC-004). The payload is exactly what the future boundaries return.
        """
        error: dict[str, Any] = {
            "code": self.code.value,
            "message": mask_text(self.message),
        }
        if self.plugin_id is not None:
            error["plugin_id"] = self.plugin_id
        if self.request_id is not None:
            error["request_id"] = self.request_id
        if self.details is not None:
            error["details"] = _redacted_json_safe(self.details)
        return {"error": error}

    def to_json(self) -> str:
        """Serialise :meth:`to_structured` (never raises: falls back to the
        minimal representation)."""
        try:
            return json.dumps(self.to_structured(), ensure_ascii=False)
        except (TypeError, ValueError):
            minimal = {"error": {"code": self.code.value, "message": mask_text(self.message)}}
            if self.request_id is not None:
                minimal["error"]["request_id"] = self.request_id
            return json.dumps(minimal, ensure_ascii=False)


def _redacted_json_safe(details: Mapping[str, Any]) -> dict[str, Any]:
    """Redact sensitive keys/values (SEC-004), then enforce JSON safety."""
    redacted: dict[str, Any] = {}
    for key, value in details.items():
        name = str(key)
        redacted[name] = mask_value(name, value)
    return {key: _json_safe(value) for key, value in redacted.items()}


class NotFoundError(OrbitError):
    """Requested resource does not exist (``NOT_FOUND``)."""

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        plugin_id: str | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ErrorCode.NOT_FOUND,
            details=details,
            request_id=request_id,
            plugin_id=plugin_id,
        )


class PluginInactiveError(OrbitError):
    """Targeted plugin is not active (``PLUGIN_INACTIVE``)."""

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        plugin_id: str | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ErrorCode.PLUGIN_INACTIVE,
            details=details,
            request_id=request_id,
            plugin_id=plugin_id,
        )


class CapabilityUnavailableError(OrbitError):
    """Capability exists but is currently unavailable (``CAPABILITY_UNAVAILABLE``)."""

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        plugin_id: str | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ErrorCode.CAPABILITY_UNAVAILABLE,
            details=details,
            request_id=request_id,
            plugin_id=plugin_id,
        )


class UnauthenticatedError(OrbitError):
    """Missing or invalid credentials (``UNAUTHENTICATED``)."""

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        plugin_id: str | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ErrorCode.UNAUTHENTICATED,
            details=details,
            request_id=request_id,
            plugin_id=plugin_id,
        )


class PermissionDeniedError(OrbitError):
    """Authenticated but not authorised (``PERMISSION_DENIED``)."""

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        plugin_id: str | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ErrorCode.PERMISSION_DENIED,
            details=details,
            request_id=request_id,
            plugin_id=plugin_id,
        )


class ValidationError(OrbitError):
    """Input failed schematised validation (``VALIDATION_FAILED``)."""

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        plugin_id: str | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ErrorCode.VALIDATION_FAILED,
            details=details,
            request_id=request_id,
            plugin_id=plugin_id,
        )


class RateLimitedError(OrbitError):
    """Quota or rate limit exceeded (``RATE_LIMITED``)."""

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        plugin_id: str | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ErrorCode.RATE_LIMITED,
            details=details,
            request_id=request_id,
            plugin_id=plugin_id,
        )


class PluginError(OrbitError):
    """A plugin raised an unhandled error (``PLUGIN_ERROR``, API-ERR-001)."""

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        plugin_id: str | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ErrorCode.PLUGIN_ERROR,
            details=details,
            request_id=request_id,
            plugin_id=plugin_id,
        )


class OrbitTimeoutError(OrbitError):
    """Operation exceeded its allowed duration (``TIMEOUT``).

    Named ``OrbitTimeoutError`` to avoid shadowing the built-in
    :class:`TimeoutError`.
    """

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        plugin_id: str | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ErrorCode.TIMEOUT,
            details=details,
            request_id=request_id,
            plugin_id=plugin_id,
        )


class InternalError(OrbitError):
    """Unexpected internal Core failure (``INTERNAL``)."""

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        plugin_id: str | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ErrorCode.INTERNAL,
            details=details,
            request_id=request_id,
            plugin_id=plugin_id,
        )


def structured_from_exception(
    error: BaseException,
    *,
    source: ErrorSource = "core",
    request_id: str | None = None,
    log: logging.Logger | None = None,
) -> dict[str, Any]:
    """Convert any exception into the exposed structured representation.

    The boundary guard of API-ERR-001/002: the full exception — message,
    stack trace, system paths — is journaled **only** in the Core logs (under
    ``orbit.core.errors[.plugin]``, level ``error``); the returned
    representation contains none of it:

    - :class:`OrbitError`: its own structured payload (the developer chose
      the message/details; they are re-redacted anyway, SEC-004);
    - any other exception raised by plugin code: ``PLUGIN_ERROR`` with a
      generic message (never ``str(error)``);
    - any other exception raised by the Core: ``INTERNAL`` with a generic
      message.

    Args:
        error: The caught exception.
        source: ``"core"`` or ``"plugin"``; decides the fallback code and the
            logger receiving the stack.
        request_id: Correlation id to attach to both the representation and
            the Core log entry.
        log: Logger to journal into; defaults to the module error loggers.

    Returns:
        The JSON-ready ``{"error": {...}}`` representation (arch. 10 §9).
    """
    target = log or logging.getLogger(
        _PLUGIN_ERROR_LOGGER if source == "plugin" else _CORE_ERROR_LOGGER
    )
    target.error(
        "Structured error produced for %s exception (request_id=%s); "
        "full details below stay in the Core logs (API-ERR-001)",
        source,
        request_id or "-",
        exc_info=error,
    )
    if isinstance(error, OrbitError):
        payload = error.to_structured()
        if request_id is not None:
            payload["error"].setdefault("request_id", request_id)
        return payload
    code = ErrorCode.PLUGIN_ERROR if source == "plugin" else ErrorCode.INTERNAL
    message = (
        "The plugin raised an unhandled error; see the request_id in the logs."
        if source == "plugin"
        else "An internal error occurred; see the request_id in the logs."
    )
    body: dict[str, Any] = {"code": code.value, "message": message}
    if request_id is not None:
        body["request_id"] = request_id
    return {"error": body}
