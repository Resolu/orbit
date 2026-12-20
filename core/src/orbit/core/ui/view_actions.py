"""Core view-action registry and framed ``invoke`` dispatch (prompt 15-06).

An ``orbit.view/1`` descriptor already references actions: an ``invoke``
action names a ``handler`` and an ``invocation_id``.  This module is the
missing link between that declarative reference and real plugin code:

- :class:`ViewActionRegistry` holds one handler per ``(plugin_id, name)``,
  registered by the plugin through ``ctx.ui.register_action`` during
  Initialize and withdrawn by the activation ledger (LC-006) or the plugin
  lifecycle;
- :class:`ViewActionDispatcher` runs one invocation with the CORE-006
  sequence: the view permission is re-evaluated without cache (CUI-317,
  BRIDGE-008), the handler is resolved from the published descriptor, the
  execution is bounded (timeout, one invocation per view, idempotence by
  ``invocation_id``) and every decision/outcome is audited.

The handler is plugin code. For a subprocess plugin the registry holds a
remote stub (registered by the Host Agent bridge): the stub crosses
``orbit.ipc/1`` and the handler itself runs in the plugin process, never in
the Core.  An in-process handler may be synchronous (run with
``asyncio.to_thread``) or asynchronous.

Nothing here renders a view (CUI-1508) and no plugin exception is ever
serialized into a response (API-ERR-002).
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import logging
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Final

from orbit.core.errors import (
    CapabilityUnavailableError,
    ErrorCode,
    NotFoundError,
    OrbitError,
    PermissionDeniedError,
    ValidationError,
)
from orbit.core.events.bus import EventBus
from orbit.core.plugins.registry.states import PluginState
from orbit.core.services import Service, ServiceState
from orbit.sdk.ui import ACTION_NAME_RE

__all__ = [
    "ACTION_ARGS_MAX_BYTES",
    "ACTION_ARGS_MAX_KEYS",
    "ACTION_RESULT_MAX_BYTES",
    "ACTION_TIMEOUT_SECONDS",
    "ViewAction",
    "ViewActionDispatcher",
    "ViewActionError",
    "ViewActionRegistry",
]

logger = logging.getLogger("orbit.core.ui.view_actions")

#: Hard bound of one action invocation (15-01 §6.6: ``action.invoke`` 30 s).
ACTION_TIMEOUT_SECONDS: Final[float] = 30.0
#: A view runs at most one action at a time (15-06 task 8).
MAX_CONCURRENT_PER_VIEW: Final[int] = 1
#: Request bound of the action ``args`` (15-01 §6.4).
ACTION_ARGS_MAX_BYTES: Final[int] = 16 * 1024
ACTION_ARGS_MAX_KEYS: Final[int] = 16
ACTION_ARGS_MAX_DEPTH: Final[int] = 8
#: Response bound of the action payload (15-01 §6.4).
ACTION_RESULT_MAX_BYTES: Final[int] = 64 * 1024
#: Finished invocations are remembered (never re-executed) for this long.
INVOCATION_MEMORY_SECONDS: Final[float] = 300.0
#: Bound of the invocation memory per plugin (oldest finished entries go).
INVOCATION_MEMORY_MAX: Final[int] = 128
#: Byte bound of the remembered answers (15-07 §5.3): a result payload is
#: runtime data, never durable storage.
INVOCATION_MEMORY_MAX_BYTES: Final[int] = 4 * 1024 * 1024

#: Plugin states for which an action stays registered (same serving states
#: as the descriptor registry, 03-06 §7).
_SERVING_STATES: Final[frozenset[str]] = frozenset(
    {
        PluginState.ACTIVE.value,
        PluginState.DEGRADED.value,
        PluginState.PAUSED.value,
        PluginState.STARTING.value,
        PluginState.PAUSING.value,
        PluginState.RESUMING.value,
        PluginState.STOPPING.value,
        PluginState.LOADING.value,
    }
)

_SOURCES: Final[frozenset[str]] = frozenset({"in-process", "subprocess"})

#: Invocation id visible to a Core-side handler stub while it runs (the
#: subprocess stub forwards it on the IPC envelope; the plugin handler never
#: sees it because only ``args`` is unwrapped on the other side).
_CURRENT_INVOCATION: ContextVar[str | None] = ContextVar(
    "orbit_view_action_invocation", default=None
)


def current_invocation_id() -> str | None:
    """The ``invocation_id`` of the action currently executed, if any."""
    return _CURRENT_INVOCATION.get()


class ViewActionError(OrbitError):
    """A view-action registration or dispatch rule was violated.

    Keeps a canonical :class:`ErrorCode` while carrying the HTTP status the
    route should use (409 for a duplicate or an invocation already running).
    """

    def __init__(
        self,
        message: str,
        *,
        code: str | ErrorCode = ErrorCode.VALIDATION_FAILED,
        plugin_id: str | None = None,
        details: dict[str, Any] | None = None,
        http_status: int = 422,
    ) -> None:
        super().__init__(message, code=code, plugin_id=plugin_id, details=details)
        self.http_status = http_status


@dataclass(frozen=True, slots=True)
class ViewAction:
    """One registered handler, keyed by ``(plugin_id, name)``."""

    plugin_id: str
    name: str
    handler: Callable[[Mapping[str, Any]], Any]
    source: str = "in-process"

    @property
    def action_id(self) -> str:
        """Qualified identifier ``<plugin-id>.<name>``."""
        return f"{self.plugin_id}.{self.name}"


class ViewActionRegistry(Service):
    """Thread-safe registry of the plugin view-action handlers (15-06).

    As a Core component it subscribes to ``plugin.*.state.changed`` at start
    and drops every handler of a plugin leaving its serving states (same
    lifecycle contract as :class:`~orbit.core.ui.descriptors.ViewDescriptorRegistry`).

    The lifecycle events are asynchronous (arch. 03 §5): a state change can be
    delivered **after** a new activation already re-registered its handlers —
    the restart reconcile of arch. 06 §7 (ghost stop → auto re-activation)
    produces exactly that window. ``plugin_state`` (wired by the bootstrap to
    the authoritative plugin registry) guards the drop: a state-change event
    is only honoured when the plugin's **current** state is non-serving too.
    """

    def __init__(
        self,
        event_bus: EventBus,
        ui_bridge: Any = None,
        plugin_state: Callable[[str], str | None] | None = None,
    ) -> None:
        super().__init__(name="view-actions", dependencies=("event_bus",))
        self._event_bus = event_bus
        self._ui_bridge = ui_bridge
        self._plugin_state = plugin_state
        self._actions: dict[tuple[str, str], ViewAction] = {}
        self._lock = threading.RLock()
        self._unsubscribe_lifecycle: Callable[[], None] | None = None
        #: Wired by the bootstrap to the dispatcher's ledger purge (15-07):
        #: a stopped plugin leaves no invocation result in memory.
        self.on_drop_plugin: Callable[[str], Any] | None = None

    # --------------------------------------------------------- registry ---

    def register(
        self,
        plugin_id: str,
        name: str,
        handler: Callable[[Mapping[str, Any]], Any],
        *,
        source: str = "in-process",
    ) -> str:
        """Register one handler; a duplicate ``(plugin_id, name)`` is refused.

        Returns:
            The qualified action identifier ``<plugin-id>.<name>``.

        Raises:
            ViewActionError: Invalid name/source, non-callable handler or
                duplicate registration (HTTP 409).
        """
        if ACTION_NAME_RE.fullmatch(name or "") is None:
            msg = (
                f"Invalid action name {name!r}: expected the descriptor identifier "
                "pattern [A-Za-z_][A-Za-z0-9_-]{0,63}"
            )
            raise ViewActionError(msg, plugin_id=plugin_id)
        if source not in _SOURCES:
            msg = f"Unknown action source {source!r}: expected one of {sorted(_SOURCES)}"
            raise ViewActionError(msg, plugin_id=plugin_id)
        if not callable(handler):
            msg = "A view action handler must be callable"
            raise ViewActionError(msg, plugin_id=plugin_id)
        key = (plugin_id, name)
        with self._lock:
            if key in self._actions:
                msg = f"Action {name!r} is already registered for plugin {plugin_id!r}"
                raise ViewActionError(
                    msg,
                    plugin_id=plugin_id,
                    details={"reason": "duplicate"},
                    http_status=409,
                )
            self._actions[key] = ViewAction(
                plugin_id=plugin_id, name=name, handler=handler, source=source
            )
        logger.info(
            "View action registered: plugin=%r action=%r source=%s", plugin_id, name, source
        )
        return f"{plugin_id}.{name}"

    def unregister(self, plugin_id: str, name: str) -> bool:
        """Withdraw one handler (idempotent). Returns whether one existed."""
        with self._lock:
            removed = self._actions.pop((plugin_id, name), None) is not None
        if removed:
            logger.info("View action withdrawn: plugin=%r action=%r", plugin_id, name)
        return removed

    def drop_plugin(self, plugin_id: str) -> None:
        """Withdraw every handler of one plugin (Stop/disactivation)."""
        with self._lock:
            owned = [key for key in self._actions if key[0] == plugin_id]
            for key in owned:
                del self._actions[key]
        if owned:
            logger.info("View actions dropped: plugin=%r count=%d", plugin_id, len(owned))
        purge = self.on_drop_plugin
        if purge is not None:
            try:
                purge(plugin_id)
            except Exception:  # pragma: no cover - purge is best effort
                logger.exception("Invocation memory purge failed for plugin %r", plugin_id)

    def resolve(self, plugin_id: str, name: str) -> ViewAction | None:
        """Return the registered handler (or ``None``: unknown action)."""
        with self._lock:
            return self._actions.get((plugin_id, name))

    def names(self, plugin_id: str) -> tuple[str, ...]:
        """Registered action names of one plugin (diagnostics/tests)."""
        with self._lock:
            return tuple(sorted(name for owner, name in self._actions if owner == plugin_id))

    # -------------------------------------------------------- lifecycle ---

    async def start(self) -> None:
        """Subscribe to the plugin lifecycle events (LC-004)."""
        self._unsubscribe_lifecycle = self._event_bus.subscribe(
            "plugin.*.state.changed",
            self._on_state_changed,
            consumer="orbit.core.ui.view_actions",
        )
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        """Unsubscribe from the lifecycle and forget every handler."""
        unsubscribe = self._unsubscribe_lifecycle
        self._unsubscribe_lifecycle = None
        if unsubscribe is not None:
            unsubscribe()
        with self._lock:
            self._actions.clear()
        self._set_state(ServiceState.STOPPED)

    def _on_state_changed(self, event: Any) -> None:
        new_state = event.data.get("new_state")
        if not isinstance(new_state, str) or new_state in _SERVING_STATES:
            return
        plugin_id = event.data.get("plugin_id")
        if not isinstance(plugin_id, str):
            return
        # Stale-event guard (arch. 03 §5 delivery vs. arch. 06 §7 restart
        # reconcile): honour the drop only when the plugin's *current* state
        # is non-serving as well. A ghost-stop's ``installed`` event can be
        # delivered after the auto re-activation already registered its new
        # handlers; dropping then would kill the fresh activation's actions.
        if self._plugin_state is not None:
            current = self._plugin_state(plugin_id)
            if isinstance(current, str) and current in _SERVING_STATES:
                logger.warning(
                    "View actions of plugin %r kept: a %r state-change event arrived "
                    "while the plugin is currently %r (stale delivery, arch. 03 §5)",
                    plugin_id,
                    new_state,
                    current,
                )
                return
        self.drop_plugin(plugin_id)


# ------------------------------------------------------------------ ledger ---


def _json_size(value: Any) -> int:
    """Serialized UTF-8 size of one JSON-ready value (best effort)."""
    try:
        return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError):
        return 0


class _InvocationLedger:
    """Bounded idempotence memory: one execution per ``invocation_id``.

    A running key is a conflict; a finished key returns the memorized answer
    (for a bounded time, count and total bytes) instead of running the
    handler again. A result payload is runtime memory only: it is dropped at
    TTL, evicted oldest-first beyond the bounds, and purged when its plugin
    stops (15-07 §5.3).
    """

    def __init__(
        self,
        *,
        ttl: float = INVOCATION_MEMORY_SECONDS,
        max_entries: int = INVOCATION_MEMORY_MAX,
        max_bytes: int = INVOCATION_MEMORY_MAX_BYTES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._clock = clock
        self._entries: OrderedDict[str, tuple[str, dict[str, Any] | None, float, str, int]] = (
            OrderedDict()
        )

    def _prune(self) -> None:
        now = self._clock()
        expired = [
            key
            for key, (state, _answer, stamp, _fingerprint, _size) in self._entries.items()
            if state == "done" and now - stamp > self._ttl
        ]
        for key in expired:
            del self._entries[key]
        finished = [key for key, entry in self._entries.items() if entry[0] == "done"]
        while len(self._entries) > self._max_entries and finished:
            del self._entries[finished.pop(0)]
        total = sum(entry[4] for entry in self._entries.values())
        while total > self._max_bytes and finished:
            evicted = self._entries.pop(finished.pop(0), None)
            if evicted is not None:
                total -= evicted[4]

    def purge_plugin(self, plugin_id: str) -> int:
        """Forget every memorized answer of one plugin (Stop, 15-07)."""
        prefix = f"{plugin_id}:"
        keys = [key for key in self._entries if key.startswith(prefix)]
        for key in keys:
            del self._entries[key]
        return len(keys)

    def clear(self) -> None:
        """Forget everything (Core shutdown / tests)."""
        self._entries.clear()

    def begin(self, key: str, fingerprint: str) -> dict[str, Any] | None:
        """Reserve ``key``; return the memorized answer or ``None``.

        ``fingerprint`` identifies the exact request (view, action, args): an
        ``invocation_id`` reused for another request is a conflict, never a
        replay of a foreign answer.

        Raises:
            ViewActionError: The same invocation is running or was reused for
                another request (409).
        """
        self._prune()
        entry = self._entries.get(key)
        if entry is not None:
            state, answer, _stamp, known, _size = entry
            if known != fingerprint:
                msg = "This invocation_id was already used for another request."
                raise ViewActionError(
                    msg,
                    details={"reason": "conflict", "invocation_id": key},
                    http_status=409,
                )
            if state == "running":
                msg = "This invocation_id is already running; it is never executed twice."
                raise ViewActionError(
                    msg,
                    details={"reason": "conflict", "invocation_id": key},
                    http_status=409,
                )
            if answer is not None:
                return dict(answer)
        self._entries[key] = ("running", None, self._clock(), fingerprint, 0)
        return None

    def finish(self, key: str, answer: dict[str, Any]) -> None:
        """Memorize the final answer of ``key`` (bounded memory)."""
        entry = self._entries.get(key)
        fingerprint = entry[3] if entry is not None else ""
        self._entries[key] = (
            "done",
            dict(answer),
            self._clock(),
            fingerprint,
            _json_size(answer),
        )
        self._prune()

    def abort(self, key: str) -> None:
        """Forget a reservation that never executed the handler."""
        entry = self._entries.get(key)
        if entry is not None and entry[0] == "running":
            del self._entries[key]


# --------------------------------------------------------------- dispatcher ---


def _is_uuid4(value: str) -> bool:
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return False
    return parsed.version == 4


def _json_depth(value: Any, depth: int = 0) -> int:
    if isinstance(value, Mapping):
        return max((_json_depth(item, depth + 1) for item in value.values()), default=depth)
    if isinstance(value, (list, tuple)):
        return max((_json_depth(item, depth + 1) for item in value), default=depth)
    return depth


def _validate_args(args: Mapping[str, Any]) -> dict[str, Any]:
    """Bound the request args: keys, JSON types, depth and serialized size."""
    if len(args) > ACTION_ARGS_MAX_KEYS:
        msg = f"Action args carry at most {ACTION_ARGS_MAX_KEYS} keys."
        raise ValidationError(msg)
    try:
        encoded = json.dumps(dict(args), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as error:
        msg = "Action args must be JSON values (no NaN/Infinity, no non-serializable object)."
        raise ValidationError(msg) from error
    if len(encoded.encode("utf-8")) > ACTION_ARGS_MAX_BYTES:
        msg = f"Action args exceed the {ACTION_ARGS_MAX_BYTES}-byte bound."
        raise ValidationError(msg)
    if _json_depth(args) > ACTION_ARGS_MAX_DEPTH:
        msg = f"Action args exceed the maximum nesting depth {ACTION_ARGS_MAX_DEPTH}."
        raise ValidationError(msg)
    return dict(args)


def _json_ready_result(value: Any) -> Any:
    """Validate the handler result as bounded JSON (never expose the object).

    Raises:
        ViewActionError: The result is not JSON or exceeds the bound; the
            message never contains the value.
    """
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as error:
        msg = "The plugin action returned a value that is not JSON-ready."
        raise ViewActionError(msg, code=ErrorCode.PLUGIN_ERROR) from error
    if len(encoded.encode("utf-8")) > ACTION_RESULT_MAX_BYTES:
        msg = f"The plugin action payload exceeds the {ACTION_RESULT_MAX_BYTES}-byte bound."
        raise ViewActionError(msg, code=ErrorCode.PLUGIN_ERROR)
    return json.loads(encoded)


class ViewActionDispatcher:
    """Run one framed invocation of a published view action (15-06 §5.3).

    The dispatcher owns no state of the plugin: it reads the published
    descriptor (source of truth), the registered view (permission), the
    action registry (handler) and the audit journal. Every invocation
    re-evaluates the permission without cache (CORE-006, ARCH-004).
    """

    def __init__(
        self,
        *,
        registry: ViewActionRegistry,
        descriptors: Any,
        ui_bridge: Any = None,
        permission_manager: Any = None,
        audit_log: Any = None,
        timeout: float = ACTION_TIMEOUT_SECONDS,
        max_concurrent_per_view: int = MAX_CONCURRENT_PER_VIEW,
        ledger: _InvocationLedger | None = None,
    ) -> None:
        self._registry = registry
        self._descriptors = descriptors
        self._ui_bridge = ui_bridge
        self._permission_manager = permission_manager
        self._audit_log = audit_log
        self._timeout = timeout
        self._max_concurrent_per_view = max_concurrent_per_view
        self._ledger = ledger or _InvocationLedger()
        self._view_locks: dict[tuple[str, str], asyncio.Lock] = {}

    # ------------------------------------------------------------ public ---

    async def dispatch(
        self,
        *,
        plugin_id: str,
        view_id: str,
        action: str,
        invocation_id: str,
        args: Mapping[str, Any],
        principal: str = "user",
        request_id: str = "",
    ) -> dict[str, Any]:
        """Validate, authorize, execute and audit one action invocation.

        Returns the typed response ``{invocation_id, status, payload?,
        error?}``: a handler exception or timeout is a ``failed`` answer with
        a masked canonical error, never a raw plugin exception.
        """
        if not _is_uuid4(invocation_id):
            msg = "invocation_id must be a UUID v4."
            raise ValidationError(msg, plugin_id=plugin_id)
        bounded_args = _validate_args(args)
        qualified_view = (
            view_id if view_id.startswith(f"{plugin_id}.") else f"{plugin_id}.{view_id}"
        )
        registered_view = self._registered_view(plugin_id, qualified_view)
        if registered_view is not None and (
            getattr(registered_view, "renderer", "declarative") == "web"
        ):
            # A web view publishes no descriptor (WEB-002): its actions are
            # named directly by the bridge (`action.invoke`), and the handler
            # is the registered action of the same name. Permission and audit
            # stay exactly the same as for a declarative invocation.
            handler_name: str = action
        else:
            descriptor = self._descriptors.get(plugin_id, qualified_view)
            actions = descriptor.get("actions") or {}
            definition = actions.get(action)
            if not isinstance(definition, dict):
                msg = f"Action {action!r} is not declared by view {qualified_view!r}."
                raise NotFoundError(msg, plugin_id=plugin_id)
            if definition.get("kind") != "invoke":
                msg = (
                    f"Action {action!r} of view {qualified_view!r} is not an invoke action "
                    f"(kind {definition.get('kind')!r})."
                )
                raise ValidationError(msg, plugin_id=plugin_id)
            declared = definition.get("handler")
            if not isinstance(declared, str) or not declared:
                msg = f"Action {action!r} declares no handler."
                raise ValidationError(msg, plugin_id=plugin_id)
            handler_name = declared
        permission = self._view_permission(plugin_id, qualified_view)
        started = time.monotonic()
        if permission is not None:
            if self._permission_manager is None:
                msg = "The permission service is not wired; the action is refused by default."
                raise CapabilityUnavailableError(msg, plugin_id=plugin_id)
            decision = self._permission_manager.evaluate(principal, permission)
            if not getattr(decision, "allowed", False):
                self._audit(
                    plugin_id=plugin_id,
                    view_id=qualified_view,
                    action=action,
                    invocation_id=invocation_id,
                    principal=principal,
                    request_id=request_id,
                    decision="denied",
                    result="denied",
                    started=started,
                )
                msg = f"Permission {permission!r} is not granted to this principal."
                raise PermissionDeniedError(msg, plugin_id=plugin_id)
        registered = self._registry.resolve(plugin_id, handler_name)
        if registered is None:
            msg = f"No handler {handler_name!r} is registered for plugin {plugin_id!r}."
            raise NotFoundError(msg, plugin_id=plugin_id)

        ledger_key = f"{plugin_id}:{invocation_id}"
        fingerprint = hashlib.sha256(
            f"{plugin_id}|{qualified_view}|{action}|"
            f"{json.dumps(bounded_args, sort_keys=True, ensure_ascii=False)}".encode()
        ).hexdigest()
        memorized = self._ledger.begin(ledger_key, fingerprint)
        if memorized is not None:
            return memorized
        lock = self._view_locks.setdefault((plugin_id, qualified_view), asyncio.Lock())
        if lock.locked():
            self._ledger.abort(ledger_key)
            msg = "Another action of this view is already running."
            raise ViewActionError(
                msg,
                plugin_id=plugin_id,
                details={"reason": "busy", "view_id": qualified_view},
                http_status=409,
            )
        async with lock:
            token = _CURRENT_INVOCATION.set(invocation_id)
            try:
                payload = await self._execute(registered.handler, bounded_args)
            except TimeoutError:
                answer = self._failed(
                    invocation_id,
                    "TIMEOUT",
                    "The plugin action exceeded its allowed duration.",
                    plugin_id=plugin_id,
                    request_id=request_id,
                )
                self._ledger.finish(ledger_key, answer)
                self._audit(
                    plugin_id=plugin_id,
                    view_id=qualified_view,
                    action=action,
                    invocation_id=invocation_id,
                    principal=principal,
                    request_id=request_id,
                    decision="allowed",
                    result="timeout",
                    started=started,
                )
                return answer
            except Exception as error:
                # The full material stays in the Core log; the answer carries
                # no stack, path, secret or raw plugin exception (API-ERR-002).
                logger.exception(
                    "View action failed: plugin=%r view=%r action=%r handler=%r",
                    plugin_id,
                    qualified_view,
                    action,
                    handler_name,
                )
                _ = error
                answer = self._failed(
                    invocation_id,
                    "PLUGIN_ERROR",
                    "The plugin action failed.",
                    plugin_id=plugin_id,
                    request_id=request_id,
                )
                self._ledger.finish(ledger_key, answer)
                self._audit(
                    plugin_id=plugin_id,
                    view_id=qualified_view,
                    action=action,
                    invocation_id=invocation_id,
                    principal=principal,
                    request_id=request_id,
                    decision="allowed",
                    result="failed",
                    started=started,
                )
                return answer
            except BaseException:
                # Cancellation never leaves a phantom "running" invocation.
                self._ledger.abort(ledger_key)
                raise
            finally:
                _CURRENT_INVOCATION.reset(token)
        try:
            bounded_payload = _json_ready_result(payload)
        except ViewActionError:
            logger.exception(
                "View action returned an invalid payload: plugin=%r action=%r",
                plugin_id,
                action,
            )
            answer = self._failed(
                invocation_id,
                "PLUGIN_ERROR",
                "The plugin action returned an invalid payload.",
                plugin_id=plugin_id,
                request_id=request_id,
            )
            self._ledger.finish(ledger_key, answer)
            self._audit(
                plugin_id=plugin_id,
                view_id=qualified_view,
                action=action,
                invocation_id=invocation_id,
                principal=principal,
                request_id=request_id,
                decision="allowed",
                result="failed",
                started=started,
            )
            return answer
        answer = {
            "invocation_id": invocation_id,
            "status": "completed",
            **({"payload": bounded_payload} if bounded_payload is not None else {}),
        }
        self._ledger.finish(ledger_key, answer)
        self._audit(
            plugin_id=plugin_id,
            view_id=qualified_view,
            action=action,
            invocation_id=invocation_id,
            principal=principal,
            request_id=request_id,
            decision="allowed",
            result="completed",
            started=started,
        )
        return answer

    # ---------------------------------------------------------- internal ---

    def purge_plugin(self, plugin_id: str) -> int:
        """Drop the memorized invocation answers of one plugin (15-07)."""
        return self._ledger.purge_plugin(plugin_id)

    async def _execute(
        self, handler: Callable[[Mapping[str, Any]], Any], args: dict[str, Any]
    ) -> Any:
        """Run the handler off the event loop when it is synchronous, bounded.

        Cooperative cancellation (documented limit): the timeout bounds the
        request, not a blocking thread. A synchronous handler that ignores
        cancellation may keep running in its worker thread after the answer;
        its late result is discarded and the view slot is released.
        """
        if inspect.iscoroutinefunction(handler):
            return await asyncio.wait_for(handler(args), timeout=self._timeout)
        value = await asyncio.wait_for(asyncio.to_thread(handler, args), timeout=self._timeout)
        if inspect.isawaitable(value):
            return await asyncio.wait_for(value, timeout=self._timeout)
        return value

    def _view_permission(self, plugin_id: str, view_id: str) -> str | None:
        """The navigation permission of the served view (CUI-317), or None.

        Raises:
            NotFoundError: The view is not registered/served for this plugin.
            CapabilityUnavailableError: The UI bridge is not wired.
        """
        if self._ui_bridge is None:
            msg = "The UI bridge is not wired; the view cannot be authorized."
            raise CapabilityUnavailableError(msg, plugin_id=plugin_id)
        registered = self._registered_view(plugin_id, view_id)
        if registered is None:
            msg = f"View {view_id!r} is not registered for plugin {plugin_id!r}."
            raise NotFoundError(msg, plugin_id=plugin_id)
        return getattr(registered, "permission", None)

    def _registered_view(self, plugin_id: str, view_id: str) -> Any | None:
        """The registered navigation view, when the UI bridge is wired."""
        if self._ui_bridge is None:
            return None
        return next(
            (view for view in self._ui_bridge.views(plugin_id) if view.view_id == view_id),
            None,
        )

    @staticmethod
    def _failed(
        invocation_id: str,
        code: str,
        message: str,
        *,
        plugin_id: str,
        request_id: str,
    ) -> dict[str, Any]:
        return {
            "invocation_id": invocation_id,
            "status": "failed",
            "error": {
                "code": code,
                "message": message,
                "plugin_id": plugin_id,
                "request_id": request_id,
            },
        }

    def _audit(
        self,
        *,
        plugin_id: str,
        view_id: str,
        action: str,
        invocation_id: str,
        principal: str,
        request_id: str,
        decision: str,
        result: str,
        started: float,
    ) -> None:
        """Journal one invocation decision/outcome (never args nor payload)."""
        if self._audit_log is None:
            return
        try:
            self._audit_log.append(
                principal=principal,
                object=f"action:{plugin_id}.{action}",
                action="action.invoke",
                result=result,
                request_id=request_id or None,
                invocation_id=invocation_id,
                details={
                    "plugin_id": plugin_id,
                    "view_id": view_id,
                    "method": "action.invoke",
                    "decision": decision,
                    "latency_ms": round((time.monotonic() - started) * 1000, 3),
                },
            )
        except Exception:  # pragma: no cover - storage failure is logged, not hidden
            logger.exception("View action audit append failed for %r/%r", plugin_id, action)
