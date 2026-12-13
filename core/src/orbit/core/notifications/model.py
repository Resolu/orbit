"""Notification model of the Core NotificationCenter (prompt 09-01, UI-EVOL-01).

Source of truth: ``documentation/ui/13-notifications.md`` §1. One
:class:`Notification` carries the complete persisted shape: identity,
verified ``source``, category (informative/interactive), level, priority,
title/body (plain text, CUI-1302), optional actions, request state, context,
expiration, read flag and the decision history fields (``answered_at`` /
``answered_by``, CUI-1311).

The Core never interprets the business meaning of a notification (CUI-002,
ARCH-001): it validates the shape, maps the priority to presentation channels
(CUI-1306) and persists/dispatches it. The action-request lifecycle itself is
prompt 09-02; this module only carries its fields.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

__all__ = [
    "Notification",
    "NotificationAction",
    "NotificationCategory",
    "NotificationChannel",
    "NotificationLevel",
    "NotificationPriority",
    "NotificationRequestState",
    "NotificationValidationError",
    "channels_for_priority",
    "new_notification_id",
    "utc_now_iso",
]

#: Maximum length of the textual fields, a bounded payload (arbitrary plugin
#: input must not grow the internal base without bound).
MAX_TITLE_LENGTH = 512
MAX_BODY_LENGTH = 16_384
MAX_ACTIONS = 10
MAX_CONTEXT_KEYS = 32


def utc_now_iso() -> str:
    """ISO 8601 UTC timestamp of ``now`` (TIME-001)."""
    return datetime.now(UTC).isoformat()


def new_notification_id() -> str:
    """Fresh opaque notification identifier."""
    return uuid.uuid4().hex


class NotificationValidationError(ValueError):
    """The notification does not satisfy the documented model (CUI-1301/1302)."""


class NotificationCategory(StrEnum):
    """Informative message or interactive action request (13 §1)."""

    INFORMATIVE = "informative"
    INTERACTIVE = "interactive"


class NotificationLevel(StrEnum):
    """Severity of an informative notification (13 §1)."""

    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"


class NotificationPriority(StrEnum):
    """Presentation priority (UI-DEC-P06, VALIDATED)."""

    LOW = "low"
    NORMAL = "normal"
    CRITICAL = "critical"


class NotificationRequestState(StrEnum):
    """State of an interactive action request (13 §5; lifecycle owned by 09-02)."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class NotificationChannel(StrEnum):
    """Presentation channels driven by the priority (CUI-1306)."""

    CENTER = "center"
    BADGE = "badge"
    TOAST = "toast"
    PERSISTENT_TOAST = "persistent_toast"
    MODAL = "modal"


def channels_for_priority(
    priority: NotificationPriority, category: NotificationCategory
) -> tuple[NotificationChannel, ...]:
    """Map a priority to its presentation channels (CUI-1306).

    - ``low``: centre + badge only (never a toast, CUI-1307/TOAST-001);
    - ``normal``: centre + standard toast;
    - ``critical``: centre + persistent toast, plus the modal for interactive
      action requests (UI-DEC-P05; the modal rendering itself is 09-03).

    The result is stored on the notification so the UI consumes a decision
    made once, Core-side, instead of re-deriving it.
    """
    if priority is NotificationPriority.LOW:
        return (NotificationChannel.CENTER, NotificationChannel.BADGE)
    if priority is NotificationPriority.NORMAL:
        return (NotificationChannel.CENTER, NotificationChannel.TOAST)
    channels = (NotificationChannel.CENTER, NotificationChannel.PERSISTENT_TOAST)
    if category is NotificationCategory.INTERACTIVE:
        return (*channels, NotificationChannel.MODAL)
    return channels


@dataclass(frozen=True, slots=True)
class NotificationAction:
    """One action of an interactive request (defined by the emitter, 13 §4.1)."""

    id: str
    label: str
    style: str = "neutral"

    def __post_init__(self) -> None:
        if not self.id:
            raise NotificationValidationError("An action id must not be blank")
        if not self.label.strip():
            raise NotificationValidationError("An action label must not be blank")
        if self.style not in ("primary", "danger", "neutral"):
            raise NotificationValidationError(
                f"Unknown action style {self.style!r}: primary, danger or neutral expected"
            )

    def as_dict(self) -> dict[str, str]:
        return {"id": self.id, "label": self.label, "style": self.style}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NotificationAction:
        return cls(
            id=str(data.get("id", "")),
            label=str(data.get("label", "")),
            style=str(data.get("style", "neutral")),
        )


def _validate_text(field_name: str, value: str, *, maximum: int, required: bool) -> str:
    if not isinstance(value, str):
        raise NotificationValidationError(f"{field_name} must be a string")
    if required and not value.strip():
        raise NotificationValidationError(f"{field_name} must not be blank")
    if len(value) > maximum:
        raise NotificationValidationError(f"{field_name} exceeds the {maximum} character bound")
    return value


def _validate_timestamp(field_name: str, value: str | None) -> str | None:
    if value is None:
        return None
    try:
        datetime.fromisoformat(value)
    except ValueError as error:
        raise NotificationValidationError(
            f"{field_name} must be an ISO 8601 timestamp, got {value!r}"
        ) from error
    return value


def _json_ready(mapping: dict[str, Any]) -> dict[str, Any]:
    try:
        json.dumps(mapping)
    except (TypeError, ValueError) as error:
        raise NotificationValidationError(f"context must be JSON-ready: {error}") from error
    return mapping


@dataclass(frozen=True, slots=True)
class Notification:
    """One persisted notification (13 §1).

    ``title``/``body`` are **plain text data** (CUI-1302, SEC-006): the Core
    stores them verbatim and never renders or executes them. ``source`` is the
    verified origin injected by the Core (``core`` or ``plugin:<id>``), never
    a value supplied by the emitter (CUI-1301).
    """

    id: str
    source: str
    category: NotificationCategory
    level: NotificationLevel
    priority: NotificationPriority
    title: str
    body: str = ""
    actions: tuple[NotificationAction, ...] = ()
    request_state: NotificationRequestState | None = None
    context: dict[str, Any] = field(default_factory=dict)
    read: bool = False
    created_at: str = field(default_factory=utc_now_iso)
    read_at: str | None = None
    answered_at: str | None = None
    answered_by: str | None = None
    expires_at: str | None = None
    channels: tuple[NotificationChannel, ...] = ()
    aggregation_key: str | None = None
    aggregation_count: int = 1
    aggregation_started_at: str | None = None

    def __post_init__(self) -> None:
        if not self.id:
            raise NotificationValidationError("A notification id must not be blank")
        if not self.source:
            raise NotificationValidationError("A notification source must not be blank")
        if self.source != "core" and not self.source.startswith("plugin:"):
            raise NotificationValidationError(
                f"Invalid notification source {self.source!r}: 'core' or 'plugin:<id>' expected"
            )
        if self.source.startswith("plugin:") and len(self.source) == len("plugin:"):
            raise NotificationValidationError("A plugin source must name the plugin id")
        _validate_text("title", self.title, maximum=MAX_TITLE_LENGTH, required=True)
        _validate_text("body", self.body, maximum=MAX_BODY_LENGTH, required=False)
        if len(self.actions) > MAX_ACTIONS:
            raise NotificationValidationError(f"At most {MAX_ACTIONS} actions are allowed")
        if len(self.context) > MAX_CONTEXT_KEYS:
            raise NotificationValidationError(
                f"At most {MAX_CONTEXT_KEYS} context entries are allowed"
            )
        _json_ready(dict(self.context))
        _validate_timestamp("expires_at", self.expires_at)
        _validate_timestamp("created_at", self.created_at)
        _validate_timestamp("read_at", self.read_at)
        _validate_timestamp("answered_at", self.answered_at)
        if self.category is NotificationCategory.INTERACTIVE:
            if self.request_state is None:
                raise NotificationValidationError(
                    "An interactive notification requires a request state"
                )
            if not self.actions:
                raise NotificationValidationError(
                    "An interactive notification requires at least one action"
                )
        elif self.request_state is not None or self.actions:
            raise NotificationValidationError(
                "Only an interactive notification may carry actions or a request state"
            )
        if self.aggregation_count < 1:
            raise NotificationValidationError("aggregation_count must be >= 1")
        # The channel selection is derived from the priority when not given
        # explicitly (the emitter never chooses it: CUI-1306).
        if not self.channels:
            object.__setattr__(
                self, "channels", channels_for_priority(self.priority, self.category)
            )

    # ------------------------------------------------------------ helpers ---

    @property
    def primary_channel(self) -> NotificationChannel:
        """Highest presentation channel of this notification."""
        order = (
            NotificationChannel.MODAL,
            NotificationChannel.PERSISTENT_TOAST,
            NotificationChannel.TOAST,
            NotificationChannel.BADGE,
            NotificationChannel.CENTER,
        )
        for channel in order:
            if channel in self.channels:
                return channel
        return NotificationChannel.CENTER

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready projection (events, admin API, UI)."""
        return {
            "id": self.id,
            "source": self.source,
            "category": self.category.value,
            "level": self.level.value,
            "priority": self.priority.value,
            "title": self.title,
            "body": self.body,
            "actions": [action.as_dict() for action in self.actions],
            "request_state": self.request_state.value if self.request_state else None,
            "context": dict(self.context),
            "read": self.read,
            "created_at": self.created_at,
            "read_at": self.read_at,
            "answered_at": self.answered_at,
            "answered_by": self.answered_by,
            "expires_at": self.expires_at,
            "channels": [channel.value for channel in self.channels],
            "aggregation_key": self.aggregation_key,
            "aggregation_count": self.aggregation_count,
            "aggregation_started_at": self.aggregation_started_at,
        }
