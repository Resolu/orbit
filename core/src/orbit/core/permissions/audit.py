"""AuditLog — the append-only journal of the permission layer (prompt 05-01
task 4, PERM-007, arch. 12 §7, arch. 03 §6).

The audit journal is a **proof**, categorically distinct from the
diagnostic LoggingSystem (arch. 03 §6: the logs are diagnostic and
rotating, the audit is an append-only evidence). It records — from this
prompt on — the grant changes (who, what, when) and is ready for the
access grants/refusals that the PermissionManager (05-02) will write at
every invocation.

Append-only guarantee (PERM-007, arch. 12 §7):

- the public surface exposes **no** update or delete path: an entry can
  never be modified or removed through the Core, the administration or the
  UI (nothing else exists — there is no admin API for mutations);
- the only deletion path is :meth:`AuditLog.prune_expired`, the explicit
  **retention** command, gated by the module-level
  :data:`AUDIT_RETENTION_AUTHORITY` token: it removes solely the entries
  older than the configured retention and is never wired to a user-facing
  action. Retention is a documented lifecycle policy (arch. 12 §7:
  "rétention configurable"), not a content edit — the distinction is
  reported to the command authority.

Storage: a dedicated table of the internal Core database
``data/core/orbit.db`` (arch. 15 §6 lists the AuditLog among the internal
data; the same base guarantees a coherent, single-source-of-truth backup
with the grants — DEC-P09), created and evolved exclusively by the
versioned migrations of :mod:`orbit.core.storage.core_db` (CORE-003).
"""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any

from orbit.core.permissions.errors import AuditAccessError, PermissionLayerError
from orbit.core.services import Service, ServiceState
from orbit.core.storage.manager import StorageManager

__all__ = [
    "AUDIT_RETENTION_AUTHORITY",
    "AuditAction",
    "AuditEntry",
    "AuditLog",
    "AuditRetentionAuthority",
]

logger = logging.getLogger("orbit.core.permissions.audit")

_TABLE = "audit_log"

_COLUMNS = "entry_id, ts, principal, object, action, request_id, invocation_id, result, details"


class AuditRetentionAuthority:
    """Opaque authority token gating the retention prune (PERM-007).

    Only the module-level :data:`AUDIT_RETENTION_AUTHORITY` instance opens
    the single deletion path; any other object — including an equal-looking
    copy — is refused.
    """

    __slots__ = ()

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return "AuditRetentionAuthority(append-only retention gate)"


#: The unique retention authority of the process (see above).
AUDIT_RETENTION_AUTHORITY: AuditRetentionAuthority = AuditRetentionAuthority()


class AuditAction(StrEnum):
    """Audited actions of the permission layer (arch. 12 §7).

    The grant/access actions are written from this prompt; the invocation
    and tool actions are recorded by the later phases (05-02, 06-01) through
    the same append API.
    """

    #: Access granted at invocation time (written by the 05-02 proxies).
    ACCESS_GRANTED = "access.granted"
    #: Access refused at invocation time (written by the 05-02 proxies).
    ACCESS_DENIED = "access.denied"
    #: A quota (frequency or payload size) was exceeded (prompt 05-02,
    #: arch. 12 §8 — stability mechanism, journalised in the audit journal).
    QUOTA_EXCEEDED = "quota.exceeded"
    #: A grant was created by a human decision (PERM-002).
    GRANT_CREATED = "grant.created"
    #: A grant was revoked.
    GRANT_REVOKED = "grant.revoked"
    #: Grants suspended at the consumer's uninstallation (PERM-006).
    GRANT_SUSPENDED = "grant.suspended"
    #: Suspended grants restored after explicit confirmation (PERM-006).
    GRANT_RESTORED = "grant.restored"
    #: An access request was created by a consumer (prompt 05-03, arch. 11 §4,
    #: CAP-003 — the request itself is a permission-layer fact, not a grant).
    ACCESS_REQUEST_CREATED = "access_request.created"
    #: An access request was granted by a human decision (prompt 05-03,
    #: CUI-804: both outcomes of a request decision are audited).
    ACCESS_REQUEST_GRANTED = "access_request.granted"
    #: An access request was rejected by a human decision (prompt 05-03,
    #: CUI-804); the request stays consultable in state ``rejected``.
    ACCESS_REQUEST_REJECTED = "access_request.rejected"
    #: A plugin identity change (installation provenance, OQ-04/DEC-V22).
    PLUGIN_INSTALLED = "plugin.installed"
    #: An invocation of a sensitive tool (phase 06, arch. 12 §7).
    TOOL_INVOKED = "tool.invoked"
    #: A MCP connection event (phase 08, arch. 12 §7).
    MCP_CONNECTION = "mcp.connection"
    #: A named external API key was created (prompt 07-02, CUI-905): the
    #: secret itself is never journalised, only the key identity.
    API_KEY_CREATED = "api_key.created"
    #: A named external API key was revoked (prompt 07-02); the row and its
    #: history stay consultable (revocation is a state, not a deletion).
    API_KEY_REVOKED = "api_key.revoked"
    #: An external API request was authenticated but refused (prompt 07-02,
    #: API-AUTH-001 — authentication refusals are journalised too).
    AUTHENTICATION_DENIED = "auth.denied"
    #: One authenticated API request with its route, decision and Core-side
    #: latency (prompt 07-02 task 4, arch. 12 §7).
    API_REQUEST = "api.request"
    #: A human answer to an action request (prompt 09-02, CUI-1308/1309,
    #: PERM-007): the chosen action and the final state are recorded, never
    #: executed by the Core.
    NOTIFICATION_REQUEST_RESOLVED = "notification.request.resolved"
    #: The emitter plugin cancelled its own request (prompt 09-02, CUI-1310);
    #: a foreign cancellation attempt is recorded with result ``denied``.
    NOTIFICATION_REQUEST_CANCELLED = "notification.request.cancelled"
    #: A request expired at its ``expires_at`` deadline (prompt 09-02,
    #: CUI-1312) — decided by the Core, never by a plugin.
    NOTIFICATION_REQUEST_EXPIRED = "notification.request.expired"
    #: A secret was read from the encrypted store (prompt 11-01, PERM-007,
    #: SEC-004): the principal, the secret name and the result are recorded,
    #: never the value.
    SECRET_READ = "secret.read"
    #: A secret was stored or replaced (prompt 11-01).
    SECRET_WRITTEN = "secret.written"
    #: A secret was deleted (prompt 11-01).
    SECRET_DELETED = "secret.deleted"
    #: A secret store was re-encrypted, with or without a new master key
    #: (prompt 11-01).
    SECRET_ROTATED = "secret.rotated"


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One immutable audit entry (arch. 12 §7 shape).

    Attributes:
        entry_id: Unique entry identifier (UUID4 hex).
        ts: UTC ISO 8601 timestamp (TIME-001).
        principal: The audited subject (``plugin:<id>``, ``core``, ``user``...).
        object: The audited object (capability reference, grant id...).
        action: The audited action (an :class:`AuditAction` value).
        request_id: Correlation id of the API request, when applicable.
        invocation_id: Correlation id of the capability invocation, when
            applicable.
        result: The outcome (``allowed``/``denied``/``committed``...).
        details: Structured, JSON-ready complement.
    """

    entry_id: str
    ts: str
    principal: str
    object: str
    action: str
    result: str
    request_id: str | None = None
    invocation_id: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class AuditLog(Service):
    """The append-only audit journal of the Core (CORE-003: storage only).

    As a Core component it registers on the service registry of prompt
    01-02 (name ``audit-log``, after ``storage``).
    """

    def __init__(self, storage: StorageManager, *, retention_days: int | None = None) -> None:
        super().__init__(name="audit-log", dependencies=("storage",))
        self._storage = storage
        self._retention_days = retention_days

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Bind to the open internal database (opened and migrated by the
        StorageManager, started before this component)."""
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        """Release nothing: the connection stays owned by the storage layer."""
        self._set_state(ServiceState.STOPPED)

    @property
    def retention_days(self) -> int | None:
        """The configured retention (``None``: keep every entry)."""
        return self._retention_days

    # ------------------------------------------------------------- append ---

    def append(
        self,
        *,
        principal: str,
        object: str,
        action: str | AuditAction,
        result: str,
        request_id: str | None = None,
        invocation_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditEntry:
        """Append one entry to the journal (the **only** write operation).

        Args:
            principal: The audited subject (never caller-declared by a
                plugin: the Core stamps the verified identity).
            object: The audited object (capability reference, grant id...).
            action: The audited action (an :class:`AuditAction` value).
            result: The outcome (``allowed``/``denied``/``committed``...).
            request_id: Optional API correlation id.
            invocation_id: Optional capability invocation correlation id.
            details: Optional structured, JSON-ready complement.

        Returns:
            The immutable entry as persisted.

        Raises:
            PermissionLayerError: The storage write failed — an audit
                failure is never silently swallowed.
        """
        action_value = action.value if isinstance(action, AuditAction) else str(action)
        if not action_value:
            msg = "An audit entry requires a non-empty action"
            raise PermissionLayerError(msg)
        entry = AuditEntry(
            entry_id=_new_entry_id(),
            ts=_utc_now_iso(),
            principal=principal,
            object=object,
            action=action_value,
            result=result,
            request_id=request_id,
            invocation_id=invocation_id,
            details=dict(details or {}),
        )
        self._execute(
            f"INSERT INTO {_TABLE} ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                entry.entry_id,
                entry.ts,
                entry.principal,
                entry.object,
                entry.action,
                entry.request_id,
                entry.invocation_id,
                entry.result,
                json.dumps(entry.details),
            ),
        )
        return entry

    # ------------------------------------------------------------- queries ---

    def query(
        self,
        *,
        principal: str | None = None,
        object: str | None = None,
        action: str | None = None,
        limit: int = 1000,
    ) -> list[AuditEntry]:
        """Read the journal (read-only, ordered by insertion).

        Args:
            principal: Filter by subject.
            object: Filter by audited object.
            action: Filter by action value.
            limit: Maximum number of entries returned (most recent last
                within the filtered set).
        """
        clauses: list[str] = []
        params: list[Any] = []
        if principal is not None:
            clauses.append("principal = ?")
            params.append(principal)
        if object is not None:
            clauses.append("object = ?")
            params.append(object)
        if action is not None:
            clauses.append("action = ?")
            params.append(action)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, limit))
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE}{where} ORDER BY rowid LIMIT ?",
            tuple(params),
        ).fetchall()
        return [self._entry_from_row(row) for row in rows]

    def export_jsonl(self, target: Path) -> int:
        """Export the whole journal to a JSONL file (arch. 12 §7: export
        possible — the export is a read, never a move or a wipe).

        Returns:
            The number of exported entries.
        """
        target.parent.mkdir(parents=True, exist_ok=True)
        rows = self._execute(f"SELECT {_COLUMNS} FROM {_TABLE} ORDER BY rowid").fetchall()
        with target.open("w", encoding="utf-8") as stream:
            for row in rows:
                entry = self._entry_from_row(row)
                stream.write(
                    json.dumps(
                        {
                            "entry_id": entry.entry_id,
                            "ts": entry.ts,
                            "principal": entry.principal,
                            "object": entry.object,
                            "action": entry.action,
                            "request_id": entry.request_id,
                            "invocation_id": entry.invocation_id,
                            "result": entry.result,
                            "details": entry.details,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        return len(rows)

    # ----------------------------------------------------------- retention ---

    def prune_expired(self, *, authority: AuditRetentionAuthority | None = None) -> int:
        """Remove the entries older than the configured retention.

        The **single** deletion path of the journal (PERM-007): it is gated
        by :data:`AUDIT_RETENTION_AUTHORITY`, driven only by the configured
        retention policy, and never reachable from the plugin SDK or the
        user-facing surfaces.

        Args:
            authority: The module-level retention authority token.

        Returns:
            The number of removed entries.

        Raises:
            AuditAccessError: ``authority`` is not the retention authority,
                or no retention is configured (nothing may be deleted on a
                hunch).
        """
        if authority is not AUDIT_RETENTION_AUTHORITY:
            msg = (
                "AuditLog prune refused: the retention command requires the "
                "Core retention authority (PERM-007: append-only journal)"
            )
            raise AuditAccessError(msg)
        if self._retention_days is None:
            logger.debug("AuditLog prune skipped: no retention configured")
            return 0
        cutoff = (datetime.now(UTC) - timedelta(days=self._retention_days)).isoformat()
        removed = self._execute(
            f"DELETE FROM {_TABLE} WHERE ts < ?",
            (cutoff,),
        ).rowcount
        if removed:
            logger.info(
                "AuditLog retention: %d entr(y/ies) older than %d day(s) removed",
                removed,
                self._retention_days,
            )
        return removed

    # ------------------------------------------------------------ storage ---

    def _entry_from_row(self, row: tuple[Any, ...]) -> AuditEntry:
        (
            entry_id,
            ts,
            principal,
            object_,
            action,
            request_id,
            invocation_id,
            result,
            details_raw,
        ) = row
        return AuditEntry(
            entry_id=entry_id,
            ts=ts,
            principal=principal,
            object=object_,
            action=action,
            result=result,
            request_id=request_id,
            invocation_id=invocation_id,
            details=json.loads(details_raw),
        )

    def _execute(self, statement: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        """Run one statement on the Core database connection (CORE-003).

        Raises:
            PermissionLayerError: The storage operation failed.
        """
        connection = self._storage.core_database.connection()
        try:
            return connection.execute(statement, params)
        except sqlite3.Error as error:
            msg = f"AuditLog storage operation failed: {error}"
            raise PermissionLayerError(msg) from error


def _new_entry_id() -> str:
    return uuid.uuid4().hex
