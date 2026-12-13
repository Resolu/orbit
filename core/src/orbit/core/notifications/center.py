"""NotificationCenter — the Core mechanism of Core/plugins → human messages.

Introduced by the validated evolution **UI-EVOL-01** (documentation/ui/13):
the Core owns the generic mechanism (reception, validation, persistence,
dispatch, expiration policies) and never interprets the business meaning of a
notification (CUI-002, ARCH-001).

Responsibilities of this prompt (09-01):

- receive an emission from the SDK proxy with the **verified** source injected
  by the Core (CUI-1301): the emitter never supplies ``source``;
- validate the model (13 §1), persist it in ``data/core/orbit.db``
  (UI-DEC-P07) and publish ``core.notification.created`` on the EventBus;
- derive the presentation channels from the priority (CUI-1306) and aggregate
  bursts (CUI-1307);
- mark read (single/global) and publish ``core.notification.read``;
- purge expired informative notifications according to the configurable
  retention (CUI-1315), never a human decision.

The action-request lifecycle (answer, expiry of requests, plugin feedback) is
prompt 09-02: this module stores the request fields and leaves the state
transitions to it.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from orbit.core.defaults import (
    DEFAULT_AGGREGATION_WINDOW_SECONDS,
    DEFAULT_NOTIFICATION_RETENTION_DAYS,
    DEFAULT_SOURCE_QUOTA_PER_WINDOW,
)
from orbit.core.events.bus import EventBus, EventBusNotRunningError
from orbit.core.events.model import EventProducer
from orbit.core.notifications.aggregation import NotificationAggregator
from orbit.core.notifications.model import (
    MAX_BODY_LENGTH,
    MAX_TITLE_LENGTH,
    Notification,
    NotificationAction,
    NotificationCategory,
    NotificationLevel,
    NotificationPriority,
    NotificationRequestState,
    NotificationValidationError,
    new_notification_id,
    utc_now_iso,
)
from orbit.core.notifications.store import NotificationStore
from orbit.core.services import Service, ServiceState
from orbit.core.storage.manager import StorageManager

__all__ = [
    "DEFAULT_AGGREGATION_WINDOW_SECONDS",
    "DEFAULT_NOTIFICATION_RETENTION_DAYS",
    "DEFAULT_SOURCE_QUOTA_PER_WINDOW",
    "INotificationCenter",
    "NotificationCenter",
    "NotificationRejectedError",
]

logger = logging.getLogger("orbit.core.notifications")


class NotificationRejectedError(NotificationValidationError):
    """An emission was refused before persistence (identity or model)."""


class INotificationCenter(ABC):
    """The Core notification mechanism contract (UI-EVOL-01)."""

    @abstractmethod
    def emit(
        self,
        *,
        source: str,
        title: str,
        body: str = "",
        category: NotificationCategory = NotificationCategory.INFORMATIVE,
        level: NotificationLevel = NotificationLevel.INFO,
        priority: NotificationPriority = NotificationPriority.NORMAL,
        actions: Sequence[NotificationAction] = (),
        expires_at: str | None = None,
        context: Mapping[str, Any] | None = None,
        request_state: NotificationRequestState | None = None,
    ) -> Notification:
        """Validate, persist, aggregate and dispatch one notification."""
        raise NotImplementedError

    @abstractmethod
    def mark_read(self, notification_id: str) -> Notification:
        """Mark one notification read and publish the change."""
        raise NotImplementedError

    @abstractmethod
    def mark_all_read(self) -> list[str]:
        """Mark every unread notification read and publish the change."""
        raise NotImplementedError

    @abstractmethod
    def unread_count(self) -> int:
        """Number of unread notifications (bell badge, CUI-1303)."""
        raise NotImplementedError


class NotificationCenter(Service, INotificationCenter):
    """The registered Core component (name ``notification-center``)."""

    def __init__(
        self,
        storage: StorageManager,
        event_bus: EventBus | None = None,
        *,
        retention_days: int = DEFAULT_NOTIFICATION_RETENTION_DAYS,
        aggregation_window_seconds: float = DEFAULT_AGGREGATION_WINDOW_SECONDS,
        source_quota_per_window: int = DEFAULT_SOURCE_QUOTA_PER_WINDOW,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        super().__init__(name="notification-center", dependencies=("event_bus", "storage"))
        self._store = NotificationStore(storage)
        self._event_bus = event_bus
        self._producer: EventProducer | None = (
            event_bus.create_producer("core.notifications") if event_bus is not None else None
        )
        self._retention_days = max(1, int(retention_days))
        self._aggregator = NotificationAggregator(
            window_seconds=aggregation_window_seconds,
            quota_per_window=source_quota_per_window,
        )
        self._window = timedelta(seconds=max(1.0, aggregation_window_seconds))
        self._clock = clock or (lambda: datetime.now(UTC))

    # ------------------------------------------------------------- service ---

    async def start(self) -> None:
        """Purge the expired informative notifications at startup."""
        self.purge_expired()
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        """No background work of its own: the state simply returns to stopped."""
        self._set_state(ServiceState.STOPPED)

    # -------------------------------------------------------------- emit ---

    def emit(
        self,
        *,
        source: str,
        title: str,
        body: str = "",
        category: NotificationCategory = NotificationCategory.INFORMATIVE,
        level: NotificationLevel = NotificationLevel.INFO,
        priority: NotificationPriority = NotificationPriority.NORMAL,
        actions: Sequence[NotificationAction] = (),
        expires_at: str | None = None,
        context: Mapping[str, Any] | None = None,
        request_state: NotificationRequestState | None = None,
    ) -> Notification:
        """Validate, persist, aggregate and dispatch one notification.

        ``source`` is the verified origin injected Core-side (CUI-1301). A
        missing or malformed source is rejected before any write and
        journalised.

        Raises:
            NotificationRejectedError: The identity or the model is invalid.
        """
        if not source:
            logger.warning("CUI-1301: notification refused — no verified source")
            raise NotificationRejectedError("A notification requires a verified source")
        if category is NotificationCategory.INTERACTIVE and request_state is None:
            request_state = NotificationRequestState.PENDING
        try:
            notification = Notification(
                id=new_notification_id(),
                source=source,
                category=category,
                level=level,
                priority=priority,
                title=title,
                body=body,
                actions=tuple(actions),
                request_state=request_state,
                context=dict(context or {}),
                created_at=utc_now_iso(),
                expires_at=expires_at,
            )
        except NotificationValidationError as error:
            logger.warning("CUI-1301/1302: notification refused from %r: %s", source, error)
            raise

        decision = self._aggregator.decide(notification)
        if decision is not None:
            grouped = self._extend_group(notification, decision.key)
            if grouped is not None:
                self._publish_created(grouped)
                return grouped
            notification = replace(
                notification,
                aggregation_key=decision.key,
                aggregation_count=1,
                aggregation_started_at=notification.created_at,
            )
        self._store.insert(notification)
        self._publish_created(notification)
        return notification

    def emit_core(
        self,
        *,
        title: str,
        body: str = "",
        level: NotificationLevel = NotificationLevel.INFO,
        priority: NotificationPriority = NotificationPriority.NORMAL,
        **kwargs: Any,
    ) -> Notification:
        """Emit a notification originating from the Core itself."""
        return self.emit(
            source="core",
            title=title,
            body=body,
            level=level,
            priority=priority,
            **kwargs,
        )

    def _extend_group(self, notification: Notification, key: str) -> Notification | None:
        since = (self._clock() - self._window).isoformat()
        target = self._store.find_aggregation_target(key, since=since)
        if target is None:
            return None
        count = target.aggregation_count + 1
        title, body = _grouped_summary(target, notification, count)
        return self._store.update_aggregation(target.id, title=title, body=body, count=count)

    # -------------------------------------------------------------- read ---

    def mark_read(self, notification_id: str) -> Notification:
        """Mark one notification read (idempotent) and publish the change.

        Raises:
            NotificationNotFoundError: Unknown identifier.
        """
        before = self._store.get(notification_id)
        if before.read:
            return before
        notification = self._store.mark_read(notification_id)
        self._publish_read([notification.id])
        return notification

    def mark_all_read(self) -> list[str]:
        """Mark every unread notification read; return the newly read ids."""
        ids = self._store.mark_all_read()
        if ids:
            self._publish_read(ids)
        return ids

    def unread_count(self) -> int:
        """Number of unread notifications (bell badge, CUI-1303)."""
        return self._store.unread_count()

    # ----------------------------------------------------- action requests ---

    def resolve_request(
        self,
        notification_id: str,
        *,
        state: NotificationRequestState,
        answered_at: str | None,
        answered_by: str | None,
        action_id: str | None = None,
    ) -> Notification:
        """Project one committed request decision and publish the resolution.

        Prompt 09-02: the transition itself is owned by
        :class:`orbit.core.notifications.requests.ActionRequestManager`
        (conditional update of the ``action_requests`` row first); this method
        only persists the final state on the notification row and publishes
        ``core.notification.request.resolved`` for the UI. It never executes
        the chosen action (CUI-1308).
        """
        if state is NotificationRequestState.PENDING:
            raise ValueError("A resolution cannot move a request back to pending")
        notification = self._store.update_request_state(
            notification_id,
            state=state,
            answered_at=answered_at,
            answered_by=answered_by,
        )
        payload = notification.as_dict()
        payload.update(
            {
                "request_id": notification.id,
                "notification_id": notification.id,
                "state": state.value,
                "action_id": action_id,
                "resolved_at": answered_at or utc_now_iso(),
                "unread_count": self._store.unread_count(),
            }
        )
        self._publish("core.notification.request.resolved", payload)
        return notification

    def pending_critical_requests(self) -> int:
        """Pending critical action requests (danger badge, CUI-1303)."""
        return self._store.pending_critical_requests()

    def get(self, notification_id: str) -> Notification:
        """Return one notification (admin API detail)."""
        return self._store.get(notification_id)

    def list(
        self,
        *,
        category: NotificationCategory | None = None,
        level: NotificationLevel | None = None,
        priority: NotificationPriority | None = None,
        source: str | None = None,
        request_state: NotificationRequestState | None = None,
        read: bool | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> tuple[list[Notification], str | None]:
        """One filtered page of notifications, newest first (CUI-1305)."""
        return self._store.list(
            category=category,
            level=level,
            priority=priority,
            source=source,
            request_state=request_state,
            read=read,
            limit=limit,
            cursor=cursor,
        )

    # ---------------------------------------------------------- retention ---

    def purge_expired(self) -> int:
        """Delete expired/aged informative notifications (CUI-1315)."""
        deleted = self._store.purge_expired(retention_days=self._retention_days, now=self._clock())
        if deleted:
            logger.info(
                "CUI-1315: purged %d expired informative notification(s) (retention %d day(s))",
                deleted,
                self._retention_days,
            )
        return deleted

    @property
    def retention_days(self) -> int:
        """Configured retention of informative notifications."""
        return self._retention_days

    # --------------------------------------------------------- dispatch ---

    def _publish_created(self, notification: Notification) -> None:
        if self._event_bus is None or self._producer is None:
            return
        payload = notification.as_dict()
        payload["notification_id"] = notification.id
        payload["unread_count"] = self._store.unread_count()
        self._publish("core.notification.created", payload)

    def _publish_read(self, notification_ids: Sequence[str]) -> None:
        if self._event_bus is None or self._producer is None:
            return
        self._publish(
            "core.notification.read",
            {
                "notification_ids": list(notification_ids),
                "unread_count": self._store.unread_count(),
            },
        )

    def _publish(self, event_type: str, payload: dict[str, Any]) -> None:
        assert self._event_bus is not None
        assert self._producer is not None
        try:
            self._event_bus.publish_threadsafe(event_type, payload, producer=self._producer)
        except EventBusNotRunningError:
            logger.debug("EventBus not running: %s not published", event_type)


def _grouped_summary(target: Notification, latest: Notification, count: int) -> tuple[str, str]:
    """Bounded summary of an aggregated group (dépliable by the UI)."""
    short_source = target.source.removeprefix("plugin:")
    title = f"{count} {latest.level.value} notifications from {short_source}"
    summary = f"{count} {latest.level.value} notifications from {short_source} in the last minute"
    body = f"{summary}\n\nLatest: {latest.title}"
    if latest.body:
        body = f"{body}\n{latest.body}"
    return title[:MAX_TITLE_LENGTH], body[:MAX_BODY_LENGTH]
