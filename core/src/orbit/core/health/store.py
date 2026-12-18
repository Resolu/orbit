"""Persistent incident history of the HealthMonitor in ``data/core/orbit.db``
(prompt 10-01 task 6, arch. 16 §8, DEC-P09, STOR-002).

The ``health_history`` table is migrated by version 10 of
:mod:`orbit.core.storage.core_db`. Only the Core writes here (ARCH-001): a
plugin never touches the table, it reports through the SDK. The history is
**bounded**: every insertion purges the oldest rows beyond the configured
limit (FIFO), so it can never grow without limit. It survives a Core restart
and feeds both the incident counters and the human diagnosis.

No raw stack is ever stored (ERR-003): the details column only carries the
JSON-ready structured observations built by the monitor.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from typing import Any

from orbit.core.health.model import HealthIncident, IncidentKind
from orbit.core.storage.manager import StorageManager

__all__ = ["HealthHistoryStore"]

logger = logging.getLogger("orbit.core.health")

_TABLE = "health_history"
_COLUMNS = (
    "incident_id, plugin_id, ts, kind, severity, message, details, "
    "invocation_id, action, result, consecutive_failures"
)


class HealthHistoryStore:
    """Typed SQL access to the ``health_history`` table (single Core writer)."""

    def __init__(self, storage: StorageManager) -> None:
        self._storage = storage

    # ---------------------------------------------------------- internals ---

    def _connection(self) -> sqlite3.Connection:
        return self._storage.core_database.connection()

    def _execute(self, statement: str, params: tuple[object, ...] = ()) -> sqlite3.Cursor:
        try:
            return self._connection().execute(statement, params)
        except sqlite3.Error as error:  # pragma: no cover - base failure
            logger.error("Health history SQL failure: %s", error)
            raise

    # ------------------------------------------------------------- writes ---

    def insert(self, incident: HealthIncident, *, limit: int) -> None:
        """Persist one incident and purge the oldest rows beyond ``limit``."""
        self._execute(
            f"INSERT INTO {_TABLE} ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                incident.incident_id,
                incident.plugin_id,
                incident.timestamp,
                incident.kind.value,
                incident.severity,
                incident.message,
                json.dumps(incident.details, ensure_ascii=False, default=str),
                incident.invocation_id,
                incident.action,
                incident.result,
                incident.consecutive_failures,
            ),
        )
        self.purge(limit)

    def update_action(self, incident_id: str, *, action: str | None, result: str | None) -> None:
        """Record the action finally taken for an already persisted incident."""
        self._execute(
            f"UPDATE {_TABLE} SET action = ?, result = ? WHERE incident_id = ?",
            (action, result, incident_id),
        )

    def purge(self, limit: int) -> int:
        """FIFO purge: keep the ``limit`` newest rows, delete the rest."""
        cursor = self._execute(
            f"DELETE FROM {_TABLE} WHERE incident_id NOT IN ("
            f"SELECT incident_id FROM {_TABLE} ORDER BY ts DESC, rowid DESC LIMIT ?)",
            (max(1, int(limit)),),
        )
        return int(cursor.rowcount) if cursor.rowcount and cursor.rowcount > 0 else 0

    # -------------------------------------------------------------- reads ---

    def list_for_plugin(self, plugin_id: str, *, limit: int = 20) -> list[HealthIncident]:
        """Newest-first page of one plugin's incidents (API detail)."""
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE} WHERE plugin_id = ? "
            "ORDER BY ts DESC, rowid DESC LIMIT ?",
            (plugin_id, max(1, int(limit))),
        ).fetchall()
        return [self._row_to_incident(row) for row in rows]

    def list_incidents(
        self,
        *,
        plugin_id: str | None = None,
        severity: str | None = None,
        since: str | None = None,
        limit: int = 200,
    ) -> list[HealthIncident]:
        """Newest-first incidents across plugins, with optional filters.

        Additive read of the monitoring UI (prompt 10-02): the same bounded
        history as :meth:`list_for_plugin`, filtered by plugin, severity
        (``degraded``/``failure``) and a lower bound timestamp (ISO 8601).
        """
        where, params = self._filters(plugin_id=plugin_id, severity=severity, since=since)
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE}{where} ORDER BY ts DESC, rowid DESC LIMIT ?",
            (*params, max(1, int(limit))),
        ).fetchall()
        return [self._row_to_incident(row) for row in rows]

    def count_incidents(
        self,
        *,
        plugin_id: str | None = None,
        severity: str | None = None,
        since: str | None = None,
    ) -> int:
        """Number of incidents matching the same filters as :meth:`list_incidents`."""
        where, params = self._filters(plugin_id=plugin_id, severity=severity, since=since)
        row = self._execute(f"SELECT COUNT(*) FROM {_TABLE}{where}", params).fetchone()
        return int(row[0]) if row is not None else 0

    @staticmethod
    def _filters(
        *,
        plugin_id: str | None,
        severity: str | None,
        since: str | None,
    ) -> tuple[str, tuple[object, ...]]:
        clauses: list[str] = []
        params: list[object] = []
        if plugin_id:
            clauses.append("plugin_id = ?")
            params.append(plugin_id)
        if severity:
            clauses.append("severity = ?")
            params.append(severity)
        if since:
            clauses.append("ts >= ?")
            params.append(since)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        return where, tuple(params)

    def count(self, plugin_id: str | None = None) -> int:
        """Total stored incidents, globally or for one plugin."""
        if plugin_id is None:
            row = self._execute(f"SELECT COUNT(*) FROM {_TABLE}").fetchone()
        else:
            row = self._execute(
                f"SELECT COUNT(*) FROM {_TABLE} WHERE plugin_id = ?", (plugin_id,)
            ).fetchone()
        return int(row[0]) if row is not None else 0

    @staticmethod
    def _row_to_incident(row: tuple[Any, ...]) -> HealthIncident:
        (
            incident_id,
            plugin_id,
            ts,
            kind,
            severity,
            message,
            details,
            invocation_id,
            action,
            result,
            consecutive_failures,
        ) = row
        try:
            parsed_details = json.loads(details) if details else {}
        except (TypeError, ValueError):  # pragma: no cover - defensive
            parsed_details = {}
        return HealthIncident(
            incident_id=str(incident_id),
            plugin_id=str(plugin_id),
            timestamp=str(ts),
            kind=IncidentKind(str(kind)),
            severity=str(severity),
            message=str(message),
            details=parsed_details if isinstance(parsed_details, dict) else {},
            invocation_id=str(invocation_id) if invocation_id is not None else None,
            action=str(action) if action is not None else None,
            result=str(result) if result is not None else None,
            consecutive_failures=int(consecutive_failures),
        )
