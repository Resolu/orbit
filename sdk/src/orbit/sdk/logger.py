"""``ctx.logger`` — correlated logging proxy (arch. 07 §3.1, arch. 03 §6).

The proxy is the only logging door of a plugin: the logger name is the
Core-controlled hierarchical namespace ``orbit.plugins.<plugin_id>`` and the
correlation fields (``plugin_id``, ``invocation_id``) are **injected by the
proxy** from the verified identity — a plugin cannot usurp the source of a
log entry. Plugin-supplied structured ``**fields`` are refused when they
collide with a Core-controlled correlation field name.
"""

from __future__ import annotations

import logging
import uuid
from typing import TYPE_CHECKING, Any

from orbit.sdk.errors import CapabilityUnavailable

if TYPE_CHECKING:
    from orbit.sdk._host import LoggerProvider
    from orbit.sdk._state import ContextState

__all__ = ["Logger"]

#: Correlation fields controlled by the Core (arch. 03 §6): a plugin-supplied
#: structured field may never shadow them.
RESERVED_LOG_FIELDS: frozenset[str] = frozenset(
    {"request_id", "invocation_id", "plugin_id", "event_id"}
)


class Logger:
    """The ``ctx.logger`` service (arch. 07 §3.1).

    Usage: ``ctx.logger.info("job done", count=3)`` — the structured fields
    travel with the record; ``plugin_id`` and a fresh ``invocation_id`` are
    added by the proxy on every call.
    """

    __slots__ = ("_provider", "_state")

    def __init__(self, state: ContextState, provider: LoggerProvider | None) -> None:
        self._state = state
        self._provider = provider

    # ------------------------------------------------------------- helpers ---

    def _require_provider(self) -> LoggerProvider:
        self._state.require_alive()
        if self._provider is None:
            msg = "The logger service is not wired in this deployment"
            raise CapabilityUnavailable(msg)
        return self._provider

    def _emit(self, level: int, message: str, fields: dict[str, Any]) -> None:
        unknown = sorted(set(fields) & RESERVED_LOG_FIELDS)
        if unknown:
            msg = (
                f"Refused structured log field(s) {unknown}: correlation fields are "
                "Core-controlled and cannot be forged (arch. 03 §6)"
            )
            raise ValueError(msg)
        provider = self._require_provider()
        identity = self._state.identity
        invocation_id = uuid.uuid4().hex
        extra = {"invocation_id": invocation_id, **fields}
        with provider.correlation_scope(identity.plugin_id, invocation_id):
            provider.get_logger(identity.plugin_id).log(level, message, extra=extra)

    # ------------------------------------------------------------- levels ---

    def debug(self, message: str, **fields: Any) -> None:
        """Log at DEBUG with structured fields."""
        self._emit(logging.DEBUG, message, fields)

    def info(self, message: str, **fields: Any) -> None:
        """Log at INFO with structured fields."""
        self._emit(logging.INFO, message, fields)

    def warning(self, message: str, **fields: Any) -> None:
        """Log at WARNING with structured fields."""
        self._emit(logging.WARNING, message, fields)

    def error(self, message: str, **fields: Any) -> None:
        """Log at ERROR with structured fields."""
        self._emit(logging.ERROR, message, fields)
