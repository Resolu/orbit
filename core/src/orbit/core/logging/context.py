"""Correlation context of the Orbit Core (prompt 01-05, arch. 03 §6).

Correlation fields travel with every log record via :mod:`contextvars`:

- ``request_id`` — one API request (arch. 10 §9);
- ``invocation_id`` — one capability invocation;
- ``plugin_id`` — the plugin that produced the entry;
- ``event_id`` — one event flowing through the bus.

The explicit API is :func:`bind_context`, returning a scope: every log entry
emitted inside the scope (including across ``await`` in the same task) carries
the bound fields; nested scopes merge (a child scope only overrides the fields
it binds) and are restored on exit. This is the **mechanism** only: the
automatic SDK-side injection (proxies attaching ``plugin_id``/``invocation_id``,
arch. 03 §6) is wired in phase 03 on top of this stable API.

Binding an unknown field name or an empty value is a development error
(:class:`UnknownCorrelationFieldError` / :class:`ValueError`): correlation ids
are Core-controlled, plugins cannot forge them through this API (phase 03
proxies pass the verified identity).
"""

from __future__ import annotations

import logging
import re
from contextvars import ContextVar, Token
from types import TracebackType
from typing import ClassVar

__all__ = [
    "CORRELATION_FIELDS",
    "CorrelationFilter",
    "CorrelationScope",
    "UnknownCorrelationFieldError",
    "bind_context",
    "core_logger",
    "current_correlation",
    "plugin_logger",
]

#: Correlation fields carried in every structured log record (arch. 03 §6).
CORRELATION_FIELDS: tuple[str, ...] = (
    "request_id",
    "invocation_id",
    "plugin_id",
    "event_id",
)

#: Root logger name of the whole Orbit process (file/console handlers of the
#: LoggingSystem attach here — see :mod:`orbit.core.logging.system`).
ORBIT_LOG_ROOT: str = "orbit"

#: Namespace reserved for Core components (arch. 03 §6).
CORE_LOGGER_PREFIX: str = "orbit.core."

#: Namespace reserved for plugins, keyed by plugin id (arch. 03 §6).
PLUGINS_LOGGER_PREFIX: str = "orbit.plugins."

#: Valid identifiers for components and plugin ids in logger names.
_LOGGER_LEAF_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,127}$")


class UnknownCorrelationFieldError(ValueError):
    """Raised when binding a field outside the correlation catalogue."""


class CorrelationScope:
    """Scope binding correlation fields to the current context.

    Created through :func:`bind_context`; usable as a synchronous context
    manager (values persist across ``await`` points within the same task,
    since ``contextvars`` are copied per task, not per await).
    """

    __slots__ = ("_fields", "_tokens")

    def __init__(self, fields: dict[str, str]) -> None:
        self._fields = fields
        self._tokens: list[tuple[ContextVar[str | None], Token[str | None]]] = []

    def __enter__(self) -> CorrelationScope:
        for name in CORRELATION_FIELDS:
            if name in self._fields:
                var = _VARS[name]
                self._tokens.append((var, var.set(self._fields[name])))
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        for _var, token in reversed(self._tokens):
            _var.reset(token)


_VARS: dict[str, ContextVar[str | None]] = {
    name: ContextVar(f"orbit_correlation_{name}", default=None) for name in CORRELATION_FIELDS
}


def bind_context(**fields: str) -> CorrelationScope:
    """Bind correlation fields for the dynamic extent of the returned scope.

    Usage::

        with bind_context(request_id="req_01H..."):
            logger.info("handling request")  # record carries request_id

    Nested scopes merge: a child binding ``plugin_id``/``invocation_id`` keeps
    the parent ``request_id``. On exit, every field is restored to its previous
    value (token-based reset, LIFO order).

    Raises:
        UnknownCorrelationFieldError: On a field outside
            :data:`CORRELATION_FIELDS` — a development error.
        ValueError: On an empty field value.
    """
    unknown = sorted(set(fields) - set(_VARS))
    if unknown:
        msg = (
            f"Unknown correlation field(s) {unknown}: allowed fields are {list(CORRELATION_FIELDS)}"
        )
        raise UnknownCorrelationFieldError(msg)
    empty = sorted(name for name, value in fields.items() if not value)
    if empty:
        msg = f"Correlation field(s) {empty} must be non-empty strings"
        raise ValueError(msg)
    return CorrelationScope(dict(fields))


def current_correlation() -> dict[str, str | None]:
    """Snapshot of the correlation fields of the current context.

    Every field of :data:`CORRELATION_FIELDS` is present (``None`` when
    unbound) so that structured records have a stable shape.
    """
    return {name: var.get() for name, var in _VARS.items()}


class CorrelationFilter(logging.Filter):
    """Injects the correlation fields of the current context into each record.

    Attached by the LoggingSystem to its handlers (arch. 03 §6): the fields
    become plain record attributes (``record.request_id``, …) that the
    formatters render. Records that never pass through it carry no
    correlation attributes (formatters then read the context directly).
    """

    def filter(self, record: logging.LogRecord) -> bool:
        for name, var in _VARS.items():
            setattr(record, name, var.get())
        return True


def _validate_leaf(kind: str, name: str) -> str:
    if not _LOGGER_LEAF_RE.match(name):
        msg = f"Invalid {kind} name for a logger: {name!r}"
        raise ValueError(msg)
    return name


def core_logger(component: str) -> logging.Logger:
    """Return the hierarchical logger ``orbit.core.<component>`` (arch. 03 §6).

    Raises:
        ValueError: If ``component`` is not a valid logger leaf name.
    """
    return logging.getLogger(CORE_LOGGER_PREFIX + _validate_leaf("component", component))


def plugin_logger(plugin_id: str) -> logging.Logger:
    """Return the hierarchical logger ``orbit.plugins.<plugin_id>`` (arch. 03 §6).

    Raises:
        ValueError: If ``plugin_id`` is not a valid logger leaf name.
    """
    return logging.getLogger(PLUGINS_LOGGER_PREFIX + _validate_leaf("plugin id", plugin_id))


class _LoggerNameCatalogue:
    """Documentation anchor: the closed logger-name namespaces of Orbit.

    - ``orbit.core.<component>`` — Core components only;
    - ``orbit.plugins.<id>`` — plugins only, through the SDK (phase 03);
    - anything else outside ``orbit`` is not part of the Core contract.
    """

    namespaces: ClassVar[tuple[str, ...]] = (CORE_LOGGER_PREFIX, PLUGINS_LOGGER_PREFIX)
