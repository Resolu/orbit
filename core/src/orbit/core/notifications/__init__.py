"""NotificationCenter of the Core (prompt 09-01, UI-EVOL-01, ui 13)."""

from __future__ import annotations

from orbit.core.notifications.center import (
    DEFAULT_AGGREGATION_WINDOW_SECONDS,
    DEFAULT_NOTIFICATION_RETENTION_DAYS,
    DEFAULT_SOURCE_QUOTA_PER_WINDOW,
    INotificationCenter,
    NotificationCenter,
    NotificationRejectedError,
)
from orbit.core.notifications.model import (
    Notification,
    NotificationAction,
    NotificationCategory,
    NotificationChannel,
    NotificationLevel,
    NotificationPriority,
    NotificationRequestState,
    NotificationValidationError,
    channels_for_priority,
)
from orbit.core.notifications.requests import (
    ActionRequestError,
    ActionRequestForbiddenError,
    ActionRequestManager,
    ActionRequestNotFoundError,
    ActionRequestRecord,
    ActionRequestResolution,
    ActionRequestStateError,
    ActionRequestStore,
    ActionRequestTargetError,
    ActionRequestValidationError,
    ResolvedTarget,
    TargetReference,
)
from orbit.core.notifications.store import NotificationNotFoundError, NotificationStore

__all__ = [
    "DEFAULT_AGGREGATION_WINDOW_SECONDS",
    "DEFAULT_NOTIFICATION_RETENTION_DAYS",
    "DEFAULT_SOURCE_QUOTA_PER_WINDOW",
    "ActionRequestError",
    "ActionRequestForbiddenError",
    "ActionRequestManager",
    "ActionRequestNotFoundError",
    "ActionRequestRecord",
    "ActionRequestResolution",
    "ActionRequestStateError",
    "ActionRequestStore",
    "ActionRequestTargetError",
    "ActionRequestValidationError",
    "INotificationCenter",
    "Notification",
    "NotificationAction",
    "NotificationCategory",
    "NotificationCenter",
    "NotificationChannel",
    "NotificationLevel",
    "NotificationNotFoundError",
    "NotificationPriority",
    "NotificationRejectedError",
    "NotificationRequestState",
    "NotificationStore",
    "NotificationValidationError",
    "ResolvedTarget",
    "TargetReference",
    "channels_for_priority",
]
