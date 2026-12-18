"""Action-request lifecycle of the NotificationCenter (prompt 09-02).

Source of truth: ``documentation/ui/13-notifications.md`` §4/§5/§8.

An action request is an **interactive notification** whose lifecycle is owned
by the Core: the emitter plugin defines the actions (``id``/``label``/
``style``) but the Core never executes them (CUI-1308, ARCH-001). It validates
and persists the request, enforces the single-answer rule (CUI-1309), the
reserved transitions (CUI-1310: human answer, Core expiration, emitter
cancellation), expires it on ``expires_at`` (CUI-1312), relays the answer to
the emitter through the EventBus and keeps the decision history until an
explicit purge (CUI-1311/1315).

Persistence: the ``action_requests`` table of ``data/core/orbit.db``
(migration 9), keyed by the notification id (``request_id``). The notification
row carries the UI projection (state, ``answered_at``/``answered_by``); the
request row carries the lifecycle and relay state, the chosen action and the
validated navigation context.

Relaying: the response is published on the emitter's own event space
(``event.<plugin_id>.notification.request.resolved``), which the plugin may
subscribe to without a grant (PERM-001 own-space exception). When the plugin is
stopped the relay stays **pending** in the database and is replayed at its next
activation (or Core startup): a response is never silently lost.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import sqlite3
import threading
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from orbit.core.events.bus import EventBus, EventBusNotRunningError
from orbit.core.events.model import EventProducer
from orbit.core.notifications.center import NotificationCenter
from orbit.core.notifications.model import (
    Notification,
    NotificationAction,
    NotificationCategory,
    NotificationLevel,
    NotificationPriority,
    NotificationRequestState,
    NotificationValidationError,
    utc_now_iso,
)
from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.services import Service, ServiceState
from orbit.core.storage.errors import StorageMigrationError
from orbit.core.storage.manager import StorageManager
from orbit.core.ui.bridge import UiBridge

__all__ = [
    "ActionRequestForbiddenError",
    "ActionRequestManager",
    "ActionRequestNotFoundError",
    "ActionRequestRecord",
    "ActionRequestResolution",
    "ActionRequestStateError",
    "ActionRequestStore",
    "ActionRequestTargetError",
    "ActionRequestValidationError",
    "ResolvedTarget",
    "TargetReference",
    "resolve_target_reference",
    "validate_target_context",
]

logger = logging.getLogger("orbit.core.notifications.requests")

_TABLE = "action_requests"
_COLUMNS = (
    "request_id, source, state, action_id, context, target_valid, target_error, "
    "created_at, expires_at, answered_at, answered_by, resolved_at, relay_state, relayed_at"
)
_RELAY_PENDING = "pending"
_RELAY_DELIVERED = "delivered"

#: Bounded navigation parameters (CUI-1318).
MAX_TARGET_PARAMS = 16
MAX_PARAM_KEY_LENGTH = 64
MAX_PARAM_VALUE_LENGTH = 256
MAX_PARAM_LIST_ITEMS = 32

_TARGET_KEY = "target"
_TARGET_KEYS = frozenset({"plugin_id", "view_id", "params"})
_PARAM_KEY_RE = re.compile(r"^[a-z][a-z0-9_.-]*$")
_PLUGIN_SOURCE_PREFIX = "plugin:"
_ACTIVE_PLUGIN_STATES = frozenset({"active", "degraded"})


# --------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------


class ActionRequestError(Exception):
    """Base class of the action-request lifecycle errors."""


class ActionRequestNotFoundError(ActionRequestError, LookupError):
    """No action request carries the requested identifier."""


class ActionRequestValidationError(ActionRequestError, ValueError):
    """The request payload or the chosen action is invalid."""


class ActionRequestStateError(ActionRequestError):
    """The transition is not allowed from the current state (CUI-1310)."""


class ActionRequestForbiddenError(ActionRequestError, PermissionError):
    """Only the emitter plugin may cancel its own request (CUI-1310)."""


class ActionRequestTargetError(ActionRequestError):
    """The navigation target is invalid and must never be followed (CUI-1317)."""


# --------------------------------------------------------------------------
# Navigation target (CUI-1317/1318)
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TargetReference:
    """Bounded internal navigation reference carried by ``context``."""

    plugin_id: str
    view_id: str
    params: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "plugin_id": self.plugin_id,
            "view_id": self.view_id,
            "params": dict(self.params),
        }


@dataclass(frozen=True, slots=True)
class ResolvedTarget:
    """A target reference resolved against the live navigation registry."""

    plugin_id: str
    view_id: str
    route: str
    params: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "plugin_id": self.plugin_id,
            "view_id": self.view_id,
            "route": self.route,
            "params": dict(self.params),
        }


def _validate_param_value(name: str, value: Any) -> Any:
    """Validate one bounded, simple parameter value (CUI-1318)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        if len(value) > MAX_PARAM_VALUE_LENGTH:
            raise ActionRequestTargetError(
                f"Parameter {name!r} exceeds the {MAX_PARAM_VALUE_LENGTH} character bound"
            )
        if any(marker in value for marker in ("<", ">", "\x00", "\n", "\r")):
            raise ActionRequestTargetError(
                f"Parameter {name!r} contains markup, a control character or a command separator"
            )
        return value
    if isinstance(value, list):
        if len(value) > MAX_PARAM_LIST_ITEMS:
            raise ActionRequestTargetError(
                f"Parameter {name!r} exceeds the {MAX_PARAM_LIST_ITEMS} item bound"
            )
        return [_validate_param_value(name, item) for item in value]
    raise ActionRequestTargetError(
        f"Parameter {name!r} must be a simple scalar or a bounded list of scalars"
    )


def _validate_params(params: Any) -> dict[str, Any]:
    if params is None:
        return {}
    if not isinstance(params, Mapping):
        raise ActionRequestTargetError("Target params must be a bounded mapping")
    if len(params) > MAX_TARGET_PARAMS:
        raise ActionRequestTargetError(f"At most {MAX_TARGET_PARAMS} target parameters are allowed")
    validated: dict[str, Any] = {}
    for key, value in params.items():
        if not isinstance(key, str) or _PARAM_KEY_RE.fullmatch(key) is None:
            raise ActionRequestTargetError(f"Invalid target parameter name {key!r}")
        if len(key) > MAX_PARAM_KEY_LENGTH:
            raise ActionRequestTargetError("A target parameter name is too long")
        validated[key] = _validate_param_value(key, value)
    return validated


def _validate_context_values(context: Mapping[str, Any]) -> None:
    """Every non-target context entry stays a bounded, plain value."""
    for key, value in context.items():
        if key == _TARGET_KEY:
            continue
        if not isinstance(key, str) or _PARAM_KEY_RE.fullmatch(key) is None:
            raise ActionRequestTargetError(f"Invalid context key {key!r}")
        _validate_param_value(key, value)


def resolve_target_reference(
    context: Mapping[str, Any] | None, *, emitter_plugin_id: str | None
) -> TargetReference | None:
    """Extract and validate the internal target reference from ``context``.

    The canonical shape is ``{"target": {"plugin_id": ..., "view_id": ...,
    "params": {...}}}``. A bare string, a URL or any other shape is invalid
    (CUI-1317): the Core never follows a free URL. ``plugin_id`` must be the
    emitter's own plugin (the manifest only declares its own targets,
    UI-EVOL-03).

    Returns:
        The validated reference, or ``None`` when no target is declared.

    Raises:
        ActionRequestTargetError: The target is malformed or out of bounds.
    """
    context = dict(context or {})
    if not isinstance(context, Mapping):  # defensive: callers pass a mapping
        raise ActionRequestTargetError("The request context must be a mapping")
    _validate_context_values(context)
    raw_target = context.get(_TARGET_KEY)
    if raw_target is None:
        return None
    if not isinstance(raw_target, Mapping):
        raise ActionRequestTargetError(
            "The target must be an internal reference object (plugin_id/view_id), never a URL"
        )
    unknown = set(raw_target) - _TARGET_KEYS
    if unknown:
        raise ActionRequestTargetError(f"Unknown target field(s): {sorted(unknown)!r}")
    plugin_id = raw_target.get("plugin_id")
    view_id = raw_target.get("view_id")
    if not isinstance(plugin_id, str) or not plugin_id.strip():
        raise ActionRequestTargetError("The target requires a plugin_id")
    if not isinstance(view_id, str) or not view_id.strip():
        raise ActionRequestTargetError("The target requires a view_id")
    if emitter_plugin_id is not None and plugin_id != emitter_plugin_id:
        raise ActionRequestTargetError(
            "A notification may only target a view of its own emitter plugin"
        )
    if "/" in view_id or "://" in view_id:
        raise ActionRequestTargetError("The target view_id must be an internal view identifier")
    params = _validate_params(raw_target.get("params"))
    return TargetReference(plugin_id=plugin_id, view_id=view_id, params=params)


def validate_target_context(
    context: Mapping[str, Any] | None, *, emitter_plugin_id: str | None
) -> tuple[bool, str | None]:
    """Return ``(valid, reason)`` without raising (the request stays consultable)."""
    try:
        resolve_target_reference(context, emitter_plugin_id=emitter_plugin_id)
    except ActionRequestTargetError as error:
        return False, str(error)
    return True, None


# --------------------------------------------------------------------------
# Persisted record
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ActionRequestRecord:
    """One persisted action request (lifecycle + relay state)."""

    request_id: str
    source: str
    state: NotificationRequestState
    created_at: str
    action_id: str | None = None
    context: dict[str, Any] = field(default_factory=dict)
    target_valid: bool = False
    target_error: str | None = None
    expires_at: str | None = None
    answered_at: str | None = None
    answered_by: str | None = None
    resolved_at: str | None = None
    relay_state: str = _RELAY_PENDING
    relayed_at: str | None = None

    @property
    def emitter_plugin_id(self) -> str | None:
        """The emitter plugin id, ``None`` for a Core-originated request."""
        if self.source.startswith(_PLUGIN_SOURCE_PREFIX):
            return self.source[len(_PLUGIN_SOURCE_PREFIX) :]
        return None

    @property
    def pending(self) -> bool:
        return self.state is NotificationRequestState.PENDING

    def as_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "source": self.source,
            "state": self.state.value,
            "action_id": self.action_id,
            "context": dict(self.context),
            "target_valid": self.target_valid,
            "target_error": self.target_error,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "answered_at": self.answered_at,
            "answered_by": self.answered_by,
            "resolved_at": self.resolved_at,
            "relay_state": self.relay_state,
            "relayed_at": self.relayed_at,
        }


@dataclass(frozen=True, slots=True)
class ActionRequestResolution:
    """Outcome of one answer/expiration/cancellation.

    ``changed`` is ``False`` for an idempotent repeat (CUI-1309): the recorded
    state is returned untouched, never a second transition.
    """

    request: ActionRequestRecord
    changed: bool
    relayed: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "request": self.request.as_dict(),
            "changed": self.changed,
            "relayed": self.relayed,
        }


# --------------------------------------------------------------------------
# Store
# --------------------------------------------------------------------------


class ActionRequestStore:
    """Typed SQL access to the ``action_requests`` table (Core single writer)."""

    def __init__(self, storage: StorageManager) -> None:
        self._storage = storage

    def _execute(self, statement: str, params: tuple[object, ...] = ()) -> Any:
        try:
            return self._storage.core_database.connection().execute(statement, params)
        except sqlite3.Error as error:
            msg = f"Action request storage operation failed: {error}"
            raise StorageMigrationError(msg) from error

    def insert(self, record: ActionRequestRecord) -> ActionRequestRecord:
        self._execute(
            f"INSERT INTO {_TABLE} ({_COLUMNS}) VALUES ({', '.join('?' for _ in range(14))})",
            (
                record.request_id,
                record.source,
                record.state.value,
                record.action_id,
                _json(record.context),
                1 if record.target_valid else 0,
                record.target_error,
                record.created_at,
                record.expires_at,
                record.answered_at,
                record.answered_by,
                record.resolved_at,
                record.relay_state,
                record.relayed_at,
            ),
        )
        return record

    def get(self, request_id: str) -> ActionRequestRecord:
        row = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE} WHERE request_id = ?", (request_id,)
        ).fetchone()
        if row is None:
            raise ActionRequestNotFoundError(f"Unknown action request {request_id!r}")
        return _row_to_record(row)

    def query(
        self,
        *,
        state: NotificationRequestState | None = None,
        source: str | None = None,
        limit: int = 50,
    ) -> list[ActionRequestRecord]:
        clauses: list[str] = []
        params: list[object] = []
        if state is not None:
            clauses.append("state = ?")
            params.append(state.value)
        if source is not None:
            clauses.append("source = ?")
            params.append(source)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        bound = max(1, min(limit, 200))
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE}{where} ORDER BY created_at DESC, request_id DESC "
            "LIMIT ?",
            (*params, bound),
        ).fetchall()
        return [_row_to_record(row) for row in rows]

    def pending_with_expiration(self) -> list[ActionRequestRecord]:
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE} WHERE state = ? AND expires_at IS NOT NULL",
            (NotificationRequestState.PENDING.value,),
        ).fetchall()
        return [_row_to_record(row) for row in rows]

    def pending_relays(self) -> list[ActionRequestRecord]:
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE} WHERE relay_state = ? ORDER BY created_at",
            (_RELAY_PENDING,),
        ).fetchall()
        return [_row_to_record(row) for row in rows]

    def transition(
        self,
        request_id: str,
        *,
        expected: NotificationRequestState,
        new_state: NotificationRequestState,
        action_id: str | None = None,
        answered_at: str | None = None,
        answered_by: str | None = None,
        resolved_at: str | None = None,
    ) -> bool:
        """Atomically move ``expected`` → ``new_state``; ``False`` if already moved."""
        cursor = self._execute(
            f"UPDATE {_TABLE} SET state = ?, action_id = ?, answered_at = ?, "
            "answered_by = ?, resolved_at = ? WHERE request_id = ? AND state = ?",
            (
                new_state.value,
                action_id,
                answered_at,
                answered_by,
                resolved_at,
                request_id,
                expected.value,
            ),
        )
        return int(cursor.rowcount) == 1

    def mark_relayed(self, request_id: str, *, relayed_at: str) -> bool:
        cursor = self._execute(
            f"UPDATE {_TABLE} SET relay_state = ?, relayed_at = ? "
            "WHERE request_id = ? AND relay_state = ?",
            (_RELAY_DELIVERED, relayed_at, request_id, _RELAY_PENDING),
        )
        return int(cursor.rowcount) == 1


def _json(value: Mapping[str, Any]) -> str:
    return json.dumps(dict(value))


def _row_to_record(row: Any) -> ActionRequestRecord:
    return ActionRequestRecord(
        request_id=str(row[0]),
        source=str(row[1]),
        state=NotificationRequestState(str(row[2])),
        action_id=str(row[3]) if row[3] is not None else None,
        context=dict(json.loads(str(row[4]) or "{}")),
        target_valid=bool(row[5]),
        target_error=str(row[6]) if row[6] is not None else None,
        created_at=str(row[7]),
        expires_at=str(row[8]) if row[8] is not None else None,
        answered_at=str(row[9]) if row[9] is not None else None,
        answered_by=str(row[10]) if row[10] is not None else None,
        resolved_at=str(row[11]) if row[11] is not None else None,
        relay_state=str(row[12]),
        relayed_at=str(row[13]) if row[13] is not None else None,
    )


# --------------------------------------------------------------------------
# Manager
# --------------------------------------------------------------------------


class ActionRequestManager(Service):
    """The Core lifecycle owner of interactive action requests (09-02)."""

    def __init__(
        self,
        storage: StorageManager,
        notification_center: NotificationCenter,
        event_bus: EventBus | None = None,
        *,
        ui_bridge: UiBridge | None = None,
        permission_checker: Callable[[str, str], bool] | None = None,
        plugin_active: Callable[[str], bool] | None = None,
        audit_log: AuditLog | None = None,
        clock: Callable[[], datetime] | None = None,
        expiration_interval: float | None = None,
    ) -> None:
        super().__init__(
            name="action-requests",
            dependencies=("storage", "event_bus", "notification-center"),
        )
        self._storage = storage
        self._center = notification_center
        self._event_bus = event_bus
        self._producer: EventProducer | None = (
            event_bus.create_producer("core.notifications.requests")
            if event_bus is not None
            else None
        )
        self._store = ActionRequestStore(storage)
        self._ui_bridge = ui_bridge
        self._permission_checker = permission_checker
        self._plugin_active = plugin_active or (lambda _plugin_id: True)
        self._audit_log = audit_log
        self._clock = clock or (lambda: datetime.now(UTC))
        self._expiration_interval = expiration_interval
        self._lock = threading.RLock()
        self._expiration_task: asyncio.Task[None] | None = None
        self._unsubscribe_lifecycle: Callable[[], None] | None = None

    # ------------------------------------------------------------- service ---

    async def start(self) -> None:
        """Re-evaluate persisted expirations and queued relays, then poll."""
        self.expire_due()
        self.flush_relays()
        if self._event_bus is not None:
            self._unsubscribe_lifecycle = self._event_bus.subscribe(
                "plugin.*.state.changed",
                self._on_state_changed,
                consumer="orbit.core.notifications.requests",
            )
        if self._expiration_interval is not None and self._expiration_interval > 0:
            self._expiration_task = asyncio.create_task(
                self._expiration_loop(), name="orbit-action-request-expiration"
            )
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        task = self._expiration_task
        self._expiration_task = None
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        unsubscribe = self._unsubscribe_lifecycle
        self._unsubscribe_lifecycle = None
        if unsubscribe is not None:
            unsubscribe()
        self._set_state(ServiceState.STOPPED)

    async def _expiration_loop(self) -> None:
        interval = float(self._expiration_interval or 5.0)
        while True:
            await asyncio.sleep(interval)
            try:
                self.expire_due()
            except Exception:  # never kill the poller on one bad row
                logger.exception("Action request expiration sweep failed")

    # -------------------------------------------------------------- create ---

    def create(
        self,
        *,
        source: str,
        title: str,
        actions: Sequence[NotificationAction | Mapping[str, Any]],
        body: str = "",
        priority: NotificationPriority = NotificationPriority.NORMAL,
        level: NotificationLevel = NotificationLevel.INFO,
        expires_at: str | None = None,
        context: Mapping[str, Any] | None = None,
    ) -> Notification:
        """Persist one pending action request and return its notification.

        The source is the **verified** origin (CUI-1301), injected by the SDK
        proxy. The target reference is validated once here; an invalid target
        never blocks the request (it stays consultable) but is never followed.
        """
        if not source:
            raise ActionRequestValidationError("An action request requires a verified source")
        parsed_actions = tuple(
            action
            if isinstance(action, NotificationAction)
            else NotificationAction.from_dict(dict(action))
            for action in actions
        )
        if not parsed_actions:
            raise ActionRequestValidationError("An action request requires at least one action")
        identifiers = [action.id for action in parsed_actions]
        if len(set(identifiers)) != len(identifiers):
            raise ActionRequestValidationError("Action ids must be unique within a request")
        emitter = (
            source[len(_PLUGIN_SOURCE_PREFIX) :]
            if source.startswith(_PLUGIN_SOURCE_PREFIX)
            else None
        )
        raw_context = dict(context or {})
        target_valid, target_error = validate_target_context(raw_context, emitter_plugin_id=emitter)
        if target_valid and emitter is not None:
            reference = resolve_target_reference(raw_context, emitter_plugin_id=emitter)
            if reference is not None:
                target_error = self._static_target_error(reference)
                target_valid = target_error is None
        if not target_valid:
            logger.warning(
                "CUI-1317/1318: request from %r carries an invalid target: %s",
                source,
                target_error,
            )
        try:
            notification = self._center.emit(
                source=source,
                title=title,
                body=body,
                category=NotificationCategory.INTERACTIVE,
                level=level,
                priority=priority,
                actions=parsed_actions,
                expires_at=expires_at,
                context=raw_context,
                request_state=NotificationRequestState.PENDING,
            )
        except NotificationValidationError as error:
            raise ActionRequestValidationError(str(error)) from error
        record = ActionRequestRecord(
            request_id=notification.id,
            source=source,
            state=NotificationRequestState.PENDING,
            created_at=notification.created_at,
            context=raw_context,
            target_valid=target_valid,
            target_error=target_error,
            expires_at=expires_at,
        )
        self._store.insert(record)
        logger.info(
            "Action request %s created by %r (priority=%s, expires_at=%s)",
            record.request_id,
            source,
            priority.value,
            expires_at,
        )
        return notification

    # --------------------------------------------------------------- answer ---

    def respond(
        self,
        request_id: str,
        *,
        action_id: str,
        accepted: bool,
        answered_by: str = "user",
    ) -> ActionRequestResolution:
        """Record the single human answer (accept/reject) of a request.

        Idempotent (CUI-1309): a second answer returns the recorded state
        without a second transition, whichever view or click produced it.
        """
        record = self._store.get(request_id)
        if not record.pending:
            logger.info(
                "CUI-1309: duplicate answer for %s ignored (state=%s)",
                request_id,
                record.state.value,
            )
            return ActionRequestResolution(request=record, changed=False)
        notification = self._center.get(request_id)
        valid_ids = {action.id for action in notification.actions}
        if action_id not in valid_ids:
            raise ActionRequestValidationError(
                f"Unknown action {action_id!r} for request {request_id!r}"
            )
        moment = utc_now_iso()
        new_state = (
            NotificationRequestState.ACCEPTED if accepted else NotificationRequestState.REJECTED
        )
        with self._lock:
            changed = self._store.transition(
                request_id,
                expected=NotificationRequestState.PENDING,
                new_state=new_state,
                action_id=action_id,
                answered_at=moment,
                answered_by=answered_by,
                resolved_at=moment,
            )
        if not changed:
            return ActionRequestResolution(request=self._store.get(request_id), changed=False)
        self._center.resolve_request(
            request_id,
            state=new_state,
            answered_at=moment,
            answered_by=answered_by,
            action_id=action_id,
        )
        resolved = self._store.get(request_id)
        relayed = self._relay(resolved)
        resolved = self._store.get(request_id)
        self._audit(
            principal=answered_by,
            request=resolved,
            action=AuditAction.NOTIFICATION_REQUEST_RESOLVED,
            result="committed",
        )
        return ActionRequestResolution(request=resolved, changed=True, relayed=relayed)

    # ------------------------------------------------------------- cancel ---

    def cancel(self, request_id: str, *, plugin_id: str) -> ActionRequestResolution:
        """Cancel a pending request — emitter plugin only (CUI-1310)."""
        record = self._store.get(request_id)
        emitter = record.emitter_plugin_id
        if emitter is None or emitter != plugin_id:
            logger.warning(
                "CUI-1310: plugin %r cannot cancel request %s owned by %r",
                plugin_id,
                request_id,
                record.source,
            )
            self._audit(
                principal=f"plugin:{plugin_id}",
                request=record,
                action=AuditAction.NOTIFICATION_REQUEST_CANCELLED,
                result="denied",
            )
            raise ActionRequestForbiddenError(
                f"Request {request_id!r} does not belong to plugin {plugin_id!r}"
            )
        if record.state is NotificationRequestState.CANCELLED:
            return ActionRequestResolution(request=record, changed=False)
        if not record.pending:
            raise ActionRequestStateError(
                f"Request {request_id!r} is already {record.state.value!r} and cannot be cancelled"
            )
        moment = utc_now_iso()
        with self._lock:
            changed = self._store.transition(
                request_id,
                expected=NotificationRequestState.PENDING,
                new_state=NotificationRequestState.CANCELLED,
                resolved_at=moment,
            )
        if not changed:
            return ActionRequestResolution(request=self._store.get(request_id), changed=False)
        self._center.resolve_request(
            request_id,
            state=NotificationRequestState.CANCELLED,
            answered_at=None,
            answered_by=None,
            action_id=None,
        )
        resolved = self._store.get(request_id)
        relayed = self._relay(resolved)
        resolved = self._store.get(request_id)
        self._audit(
            principal=f"plugin:{plugin_id}",
            request=resolved,
            action=AuditAction.NOTIFICATION_REQUEST_CANCELLED,
            result="committed",
        )
        return ActionRequestResolution(request=resolved, changed=True, relayed=relayed)

    # ----------------------------------------------------------- expiration ---

    def expire_due(self, now: datetime | None = None) -> list[ActionRequestResolution]:
        """Expire every pending request whose ``expires_at`` is reached (CUI-1312)."""
        moment = now or self._clock()
        expired: list[ActionRequestResolution] = []
        for record in self._store.pending_with_expiration():
            deadline = _parse_timestamp(record.expires_at)
            if deadline is None or deadline > moment:
                continue
            stamp = moment.isoformat()
            with self._lock:
                changed = self._store.transition(
                    record.request_id,
                    expected=NotificationRequestState.PENDING,
                    new_state=NotificationRequestState.EXPIRED,
                    resolved_at=stamp,
                )
            if not changed:
                continue
            self._center.resolve_request(
                record.request_id,
                state=NotificationRequestState.EXPIRED,
                answered_at=None,
                answered_by=None,
                action_id=None,
            )
            resolved = self._store.get(record.request_id)
            relayed = self._relay(resolved)
            resolved = self._store.get(record.request_id)
            self._audit(
                principal="core",
                request=resolved,
                action=AuditAction.NOTIFICATION_REQUEST_EXPIRED,
                result="committed",
            )
            expired.append(ActionRequestResolution(request=resolved, changed=True, relayed=relayed))
        return expired

    # --------------------------------------------------------------- relay ---

    def flush_relays(self, plugin_id: str | None = None) -> int:
        """Replay pending relays of active emitters (never a silent loss)."""
        delivered = 0
        for record in self._store.pending_relays():
            emitter = record.emitter_plugin_id
            if emitter is None:
                continue
            if plugin_id is not None and emitter != plugin_id:
                continue
            if self._relay(record):
                delivered += 1
        return delivered

    def _relay(self, record: ActionRequestRecord) -> bool:
        emitter = record.emitter_plugin_id
        if emitter is None:
            return False
        if not self._plugin_active(emitter):
            logger.info(
                "Relay of request %s queued: plugin %r is not active",
                record.request_id,
                emitter,
            )
            return False
        if self._event_bus is None or self._producer is None:
            return False
        payload = {
            "request_id": record.request_id,
            "notification_id": record.request_id,
            "source": record.source,
            "state": record.state.value,
            "action_id": record.action_id,
            "answered_at": record.answered_at,
            "answered_by": record.answered_by,
            "resolved_at": record.resolved_at,
        }
        try:
            self._event_bus.publish_threadsafe(
                f"event.{emitter}.notification.request.resolved",
                payload,
                producer=self._producer,
            )
        except EventBusNotRunningError:
            logger.debug("EventBus not running: relay of %s stays queued", record.request_id)
            return False
        self._store.mark_relayed(record.request_id, relayed_at=utc_now_iso())
        logger.info("Response sent to %s (request %s)", emitter, record.request_id)
        return True

    def _on_state_changed(self, event: Any) -> None:
        new_state = event.data.get("new_state")
        plugin_id = event.data.get("plugin_id")
        if not isinstance(new_state, str) or new_state not in _ACTIVE_PLUGIN_STATES:
            return
        if isinstance(plugin_id, str):
            self.flush_relays(plugin_id)

    # ---------------------------------------------------------------- read ---

    def get(self, request_id: str) -> ActionRequestRecord:
        return self._store.get(request_id)

    def list(
        self,
        *,
        state: NotificationRequestState | None = None,
        source: str | None = None,
        limit: int = 50,
    ) -> list[ActionRequestRecord]:
        return self._store.query(state=state, source=source, limit=limit)

    # --------------------------------------------------------------- target ---

    def resolve_target(self, request_id: str) -> ResolvedTarget:
        """Resolve a request target against the live registry (CUI-1317).

        Raises:
            ActionRequestTargetError: Unknown view, foreign plugin, free URL,
                inactive plugin, undeclared target or unsatisfied permission.
        """
        record = self._store.get(request_id)
        reference = resolve_target_reference(
            record.context, emitter_plugin_id=record.emitter_plugin_id
        )
        if reference is None:
            raise ActionRequestTargetError(f"Request {request_id!r} has no navigation target")
        if not record.target_valid:
            raise ActionRequestTargetError(
                record.target_error or f"Request {request_id!r} carries an invalid target"
            )
        emitter = record.emitter_plugin_id
        if emitter is None:
            raise ActionRequestTargetError("Only plugin requests carry a navigation target")
        if not self._plugin_active(emitter):
            raise ActionRequestTargetError(f"The plugin {emitter!r} is not active")
        view_id, view = self._registered_target(reference)
        error = self._static_target_error(reference)
        if error is not None:
            raise ActionRequestTargetError(error)
        assert view is not None
        if (
            view.permission is not None
            and self._permission_checker is not None
            and not self._permission_checker("user", view.permission)
        ):
            raise ActionRequestTargetError(
                f"Not authorized to open {view_id!r} (permission {view.permission!r})"
            )
        return ResolvedTarget(
            plugin_id=reference.plugin_id,
            view_id=view_id,
            route=view.route,
            params=dict(reference.params),
        )

    def _registered_target(self, reference: TargetReference) -> tuple[str, Any | None]:
        """Return the normalized view id and its registered view (or ``None``)."""
        view_id = reference.view_id
        if "." not in view_id:
            view_id = f"{reference.plugin_id}.{view_id}"
        bridge = self._ui_bridge
        if bridge is None:
            return view_id, None
        views = {view.view_id: view for view in bridge.views(reference.plugin_id)}
        return view_id, views.get(view_id)

    def _static_target_error(self, reference: TargetReference) -> str | None:
        """Registry/declaration error of a target, ``None`` when it is usable."""
        bridge = self._ui_bridge
        if bridge is None:
            return None
        view_id, view = self._registered_target(reference)
        if view is None:
            return f"The target view {view_id!r} does not exist"
        declared = bridge.notification_targets(reference.plugin_id)
        if declared is not None and view.route not in declared:
            return f"The route {view.route!r} is not declared in ui.notifications[].targets"
        return None

    # --------------------------------------------------------------- audit ---

    def _audit(
        self,
        *,
        principal: str,
        request: ActionRequestRecord,
        action: AuditAction,
        result: str,
    ) -> None:
        audit = self._audit_log
        if audit is None:
            return
        try:
            audit.append(
                principal=principal,
                object=request.request_id,
                action=action,
                result=result,
                details={
                    "source": request.source,
                    "state": request.state.value,
                    "action_id": request.action_id,
                },
            )
        except Exception:  # an audit failure must never undo a committed decision
            logger.exception("Audit of action request %s failed", request.request_id)


def _parse_timestamp(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed
