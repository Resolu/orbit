"""Persistence of the NotificationCenter in ``data/core/orbit.db``.

The ``notifications`` table is migrated by version 8 of
:mod:`orbit.core.storage.core_db` (UI-DEC-P07, DEC-P09). Only the Core writes
here (ARCH-001, STOR-002): plugins emit through the SDK, they never touch the
table. The store is a thin, typed SQL layer over the single Core connection.
"""

from __future__ import annotations

import base64
import json
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

from orbit.core.notifications.model import (
    Notification,
    NotificationAction,
    NotificationCategory,
    NotificationChannel,
    NotificationLevel,
    NotificationPriority,
    NotificationRequestState,
)
from orbit.core.storage.errors import StorageMigrationError
from orbit.core.storage.manager import StorageManager

__all__ = ["NotificationNotFoundError", "NotificationStore"]

logger = logging.getLogger("orbit.core.notifications")

_TABLE = "notifications"
_COLUMNS = (
    "notification_id, source, category, level, priority, title, body, actions, "
    'request_state, context, channels, "read", created_at, read_at, answered_at, '
    "answered_by, expires_at, aggregation_key, aggregation_count, aggregation_started_at"
)


class NotificationNotFoundError(LookupError):
    """No notification carries the requested identifier."""


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _encode_cursor(created_at: str, notification_id: str) -> str:
    raw = f"{created_at}|{notification_id}".encode()
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[str, str]:
    try:
        created_at, notification_id = (
            base64.urlsafe_b64decode(cursor.encode("ascii")).decode().split("|", 1)
        )
    except (ValueError, UnicodeDecodeError) as error:
        msg = f"Invalid notification pagination cursor {cursor!r}"
        raise ValueError(msg) from error
    return created_at, notification_id


class NotificationStore:
    """Typed SQL access to the ``notifications`` table (single Core writer)."""

    def __init__(self, storage: StorageManager) -> None:
        self._storage = storage

    # ----------------------------------------------------------- internals ---

    def _connection(self) -> sqlite3.Connection:
        return self._storage.core_database.connection()

    def _execute(self, statement: str, params: tuple[object, ...] = ()) -> sqlite3.Cursor:
        try:
            return self._connection().execute(statement, params)
        except sqlite3.Error as error:
            msg = f"Notification storage operation failed: {error}"
            raise StorageMigrationError(msg) from error

    # -------------------------------------------------------------- writes ---

    def insert(self, notification: Notification) -> Notification:
        """Persist one notification and return it unchanged."""
        payload = notification.as_dict()
        self._execute(
            f"INSERT INTO {_TABLE} ({_COLUMNS}) VALUES ({', '.join('?' for _ in range(20))})",
            (
                notification.id,
                notification.source,
                notification.category.value,
                notification.level.value,
                notification.priority.value,
                notification.title,
                notification.body,
                json.dumps(payload["actions"]),
                notification.request_state.value if notification.request_state else None,
                json.dumps(notification.context),
                json.dumps([channel.value for channel in notification.channels]),
                1 if notification.read else 0,
                notification.created_at,
                notification.read_at,
                notification.answered_at,
                notification.answered_by,
                notification.expires_at,
                notification.aggregation_key,
                notification.aggregation_count,
                notification.aggregation_started_at,
            ),
        )
        return notification

    def update_aggregation(
        self, notification_id: str, *, title: str, body: str, count: int
    ) -> Notification:
        """Update the grouped summary of an aggregated notification."""
        self._execute(
            f"UPDATE {_TABLE} SET title = ?, body = ?, aggregation_count = ? "
            "WHERE notification_id = ?",
            (title, body, count, notification_id),
        )
        return self.get(notification_id)

    def mark_read(self, notification_id: str, *, read_at: str | None = None) -> Notification:
        """Mark one notification read (idempotent) and return its new state."""
        current = self.get(notification_id)
        if current.read:
            return current
        self._execute(
            f'UPDATE {_TABLE} SET "read" = 1, read_at = ? WHERE notification_id = ?',
            (read_at or _utc_now_iso(), notification_id),
        )
        return self.get(notification_id)

    def mark_all_read(self, *, read_at: str | None = None) -> list[str]:
        """Mark every unread notification read; return the newly read ids."""
        rows = self._execute(
            f'SELECT notification_id FROM {_TABLE} WHERE "read" = 0 ORDER BY created_at'
        ).fetchall()
        ids = [str(row[0]) for row in rows]
        if ids:
            self._execute(
                f'UPDATE {_TABLE} SET "read" = 1, read_at = ? WHERE "read" = 0',
                (read_at or _utc_now_iso(),),
            )
        return ids

    def update_request_state(
        self,
        notification_id: str,
        *,
        state: NotificationRequestState,
        answered_at: str | None,
        answered_by: str | None,
    ) -> Notification:
        """Persist the final state of one action request (prompt 09-02).

        The lifecycle authority is the ``ActionRequestManager`` (the
        conditional transition of ``action_requests`` happens first); this
        write only projects the committed decision onto the notification row.
        """
        self._execute(
            f"UPDATE {_TABLE} SET request_state = ?, answered_at = ?, answered_by = ? "
            "WHERE notification_id = ?",
            (state.value, answered_at, answered_by, notification_id),
        )
        return self.get(notification_id)

    def purge_expired(self, *, retention_days: int, now: datetime | None = None) -> int:
        """Purge expired/aged **informative** notifications (CUI-1315).

        Action requests and decided requests are never purged here: human
        decisions are conserved until an explicit purge (09-02 owns the
        request lifecycle and its export).

        Returns:
            The number of deleted rows.
        """
        moment = now or datetime.now(UTC)
        cutoff = (moment - timedelta(days=max(1, retention_days))).isoformat()
        moment_iso = moment.isoformat()
        cursor = self._execute(
            f"DELETE FROM {_TABLE} WHERE category = ? AND ("
            "(expires_at IS NOT NULL AND expires_at < ?) OR created_at < ?)",
            (NotificationCategory.INFORMATIVE.value, moment_iso, cutoff),
        )
        return int(cursor.rowcount)

    # ------------------------------------------------------------- queries ---

    def get(self, notification_id: str) -> Notification:
        """Return one notification.

        Raises:
            NotificationNotFoundError: No notification carries this id.
        """
        row = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE} WHERE notification_id = ?",
            (notification_id,),
        ).fetchone()
        if row is None:
            msg = f"Unknown notification {notification_id!r}"
            raise NotificationNotFoundError(msg)
        return _row_to_notification(row)

    def unread_count(self) -> int:
        """Number of unread notifications (the bell badge, CUI-1303)."""
        row = self._execute(f'SELECT COUNT(*) FROM {_TABLE} WHERE "read" = 0').fetchone()
        return int(row[0]) if row is not None else 0

    def pending_critical_requests(self) -> int:
        """Pending critical action requests (danger badge, CUI-1303)."""
        row = self._execute(
            f"SELECT COUNT(*) FROM {_TABLE} WHERE category = ? AND priority = ? "
            'AND request_state = ? AND "read" = 0',
            (
                NotificationCategory.INTERACTIVE.value,
                NotificationPriority.CRITICAL.value,
                NotificationRequestState.PENDING.value,
            ),
        ).fetchone()
        return int(row[0]) if row is not None else 0

    def find_aggregation_target(self, aggregation_key: str, *, since: str) -> Notification | None:
        """Most recent informative notification of one aggregation group."""
        row = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE} WHERE aggregation_key = ? "
            "AND category = ? AND created_at >= ? "
            "ORDER BY created_at DESC, notification_id DESC LIMIT 1",
            (aggregation_key, NotificationCategory.INFORMATIVE.value, since),
        ).fetchone()
        return _row_to_notification(row) if row is not None else None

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
        """One page of notifications, newest first (filters + pagination)."""
        clauses: list[str] = []
        params: list[object] = []
        for column, value in (
            ("category", category.value if category else None),
            ("level", level.value if level else None),
            ("priority", priority.value if priority else None),
            ("source", source),
            ("request_state", request_state.value if request_state else None),
        ):
            if value is not None:
                clauses.append(f"{column} = ?")
                params.append(value)
        if read is not None:
            clauses.append('"read" = ?')
            params.append(1 if read else 0)
        if cursor is not None:
            cursor_created, cursor_id = _decode_cursor(cursor)
            clauses.append("(created_at < ? OR (created_at = ? AND notification_id < ?))")
            params.extend([cursor_created, cursor_created, cursor_id])
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        bound = max(1, min(limit, 200))
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE}{where} "
            "ORDER BY created_at DESC, notification_id DESC LIMIT ?",
            (*params, bound + 1),
        ).fetchall()
        items = [_row_to_notification(row) for row in rows[:bound]]
        next_cursor = None
        if len(rows) > bound:
            last = items[-1]
            next_cursor = _encode_cursor(last.created_at, last.id)
        return items, next_cursor

    def count_by_source(self, source: str, *, since: str) -> int:
        """Emissions of one source since a timestamp (quota observation)."""
        row = self._execute(
            f"SELECT COUNT(*) FROM {_TABLE} WHERE source = ? AND created_at >= ?",
            (source, since),
        ).fetchone()
        return int(row[0]) if row is not None else 0


def _row_to_notification(row: sqlite3.Row | tuple[Any, ...]) -> Notification:
    actions = json.loads(str(row[7]) or "[]")
    context = json.loads(str(row[9]) or "{}")
    channels = json.loads(str(row[10]) or "[]")
    request_state = str(row[8]) if row[8] is not None else None
    return Notification(
        id=str(row[0]),
        source=str(row[1]),
        category=NotificationCategory(str(row[2])),
        level=NotificationLevel(str(row[3])),
        priority=NotificationPriority(str(row[4])),
        title=str(row[5]),
        body=str(row[6]),
        actions=tuple(NotificationAction.from_dict(item) for item in actions),
        request_state=NotificationRequestState(request_state) if request_state else None,
        context=dict(context),
        channels=tuple(NotificationChannel(item) for item in channels),
        read=bool(row[11]),
        created_at=str(row[12]),
        read_at=str(row[13]) if row[13] is not None else None,
        answered_at=str(row[14]) if row[14] is not None else None,
        answered_by=str(row[15]) if row[15] is not None else None,
        expires_at=str(row[16]) if row[16] is not None else None,
        aggregation_key=str(row[17]) if row[17] is not None else None,
        aggregation_count=int(row[18]),
        aggregation_started_at=str(row[19]) if row[19] is not None else None,
    )
