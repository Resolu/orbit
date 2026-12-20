"""AuthorizationRegistry — the persistent inventory of the grants (prompt
05-01 task 3, arch. 12 §1/§6, arch. 11 §1).

The registry answers the question **"who may use what?"**. It is one of the
three decoupled registries of the DEC-V13 model: it **stores, it never
evaluates** (the decision belongs to the PermissionManager, prompt 05-02),
and it never shares a table with the CapabilityRegistry — a grant survives,
suspended, the uninstallation of its consumer (PERM-006), which is
impossible if the two registries were one.

Bounds and rules:

- **CORE-003**: the registry depends on the storage layer only (its table
  ``authorization_registry`` is created and evolved exclusively by the
  versioned migrations of :mod:`orbit.core.storage.core_db`); the audit of
  the grant changes goes through the sibling :class:`AuditLog` of the same
  permission truth layer (arch. 12 §6 makes ``history`` part of the
  registry's administration API);
- **PERM-002**: a grant is created by a human decision (``granted_by``) —
  the registry is an administration API (``list / grant / revoke /
  history``, arch. 12 §6), **never** exposed to the plugin SDK;
- **PERM-006**: the uninstallation of a consumer **suspends** its grants
  (wired through the ``grant_suspension_hook`` announced by prompt 02-05);
  the restoration requires an explicit confirmation;
- **COMPAT-003**: the major version is part of the grant's capability
  identity — ``@2`` never inherits the grants of ``@1``;
- **PERM-005**: the revocation is immediate and persisted (the next
  invocation — evaluated by 05-02 — is refused);
- arch. 11 §6: the grants of an uninstalled **provider** are kept, simply
  without effect while the capability is absent.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from orbit.core.permissions.audit import AuditAction, AuditEntry, AuditLog
from orbit.core.permissions.errors import (
    DuplicateGrantError,
    GrantNotFoundError,
    GrantStateError,
    PermissionLayerError,
)
from orbit.core.permissions.refs import CapabilityRef
from orbit.core.services import Service, ServiceState
from orbit.core.storage.manager import StorageManager

__all__ = [
    "GRANT_CHANGE_ACTIONS",
    "AuthorizationRegistry",
    "Grant",
    "GrantRequest",
    "GrantState",
]

logger = logging.getLogger("orbit.core.permissions.authorization")

_REGISTRY_TABLE = "authorization_registry"

_COLUMNS = (
    "grant_id, consumer, provider, capability, scope, state, granted_by, "
    "granted_at, reason, suspended_at, restored_at, revoked_at, updated_at"
)

#: The action labels notified through the change publisher (and audited).
GRANT_CHANGE_ACTIONS: frozenset[str] = frozenset({"created", "revoked", "suspended", "restored"})


class GrantState(StrEnum):
    """The three documented states of a grant (arch. 12 §1)."""

    ACTIVE = "active"
    SUSPENDED = "suspended"
    REVOKED = "revoked"


@dataclass(frozen=True, slots=True)
class GrantRequest:
    """One grant creation request (a **human** decision, PERM-002).

    Attributes:
        consumer: The principal allowed by the grant (``plugin:<id>``,
            ``http-client:<name>``, ``mcp-client:<name>``, ``core``...).
        capability: The granted capability reference (the major version is
            part of the identity — COMPAT-003) or an event grant object
            (``event:publish:<pattern>``).
        granted_by: The principal who took the decision (``user`` for the
            local administration).
        reason: The human-readable, English rationale shown in the UI
            (I18N-001).
        scope: Optional constraints (ex. a rate limit, arch. 12 §1).
    """

    consumer: str
    capability: CapabilityRef
    granted_by: str
    reason: str = ""
    scope: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Grant:
    """One persisted grant (arch. 12 §1 shape)."""

    grant_id: str
    consumer: str
    provider: str
    capability: str
    scope: dict[str, Any]
    state: GrantState
    granted_by: str
    granted_at: str
    reason: str
    suspended_at: str | None = None
    restored_at: str | None = None
    revoked_at: str | None = None
    updated_at: str | None = None


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class AuthorizationRegistry(Service):
    """The persistent source of truth of the authorizations (CORE-003).

    As a Core component it registers on the service registry of prompt
    01-02 (name ``authorization-registry``, after ``storage``). The
    ``grant_suspension_hook`` of the installation pipeline (prompt 02-05)
    is wired to :meth:`suspend_consumer_grants` by the application bootstrap.
    """

    def __init__(
        self,
        storage: StorageManager,
        audit_log: AuditLog,
        *,
        on_change: Callable[[Grant, str], None] | None = None,
    ) -> None:
        super().__init__(name="authorization-registry", dependencies=("storage", "audit-log"))
        self._storage = storage
        self._audit_log = audit_log
        self._on_change = on_change

    @property
    def audit_log(self) -> AuditLog:
        """The sibling audit journal used for the change history."""
        return self._audit_log

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Bind to the open internal database (opened and migrated by the
        StorageManager, started before this component)."""
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        """Release nothing: the connection stays owned by the storage layer."""
        self._set_state(ServiceState.STOPPED)

    # ------------------------------------------------------- administration --

    def grant(self, request: GrantRequest) -> Grant:
        """Create one grant from a **human** decision (PERM-002, arch. 12
        §6 ``grant``).

        Raises:
            DuplicateGrantError: An active or suspended grant already
                covers the same (consumer, capability) pair — revoke it
                first (an explicit re-grant after a revocation is allowed).
            PermissionLayerError: The storage write failed.
        """
        existing = self.list(consumer=request.consumer, capability=str(request.capability))
        if any(grant.state in (GrantState.ACTIVE, GrantState.SUSPENDED) for grant in existing):
            msg = (
                f"A grant already exists for {request.consumer!r} on "
                f"{request.capability} — revoke it before granting again"
            )
            raise DuplicateGrantError(msg)
        return self._create_grant(
            consumer=request.consumer,
            capability=str(request.capability),
            provider=request.capability.provider,
            granted_by=request.granted_by,
            reason=request.reason,
            scope=request.scope,
        )

    def grant_service(
        self,
        *,
        consumer: str,
        object: str,
        provider: str,
        granted_by: str,
        reason: str = "",
        scope: dict[str, Any] | None = None,
    ) -> Grant:
        """Create one grant for a **service object** that is not a capability.

        Used by the config-write decision of prompt 15-10
        (``config:write:<plugin-id>``): the same registry, the same states
        and the same audit as a capability grant, still by human decision
        only (PERM-002).

        Raises:
            DuplicateGrantError: An active or suspended grant already exists.
        """
        existing = self.list(consumer=consumer, capability=object)
        if any(grant.state in (GrantState.ACTIVE, GrantState.SUSPENDED) for grant in existing):
            msg = (
                f"A grant already exists for {consumer!r} on {object} — "
                "revoke it before granting again"
            )
            raise DuplicateGrantError(msg)
        return self._create_grant(
            consumer=consumer,
            capability=object,
            provider=provider,
            granted_by=granted_by,
            reason=reason,
            scope=scope or {},
        )

    def _create_grant(
        self,
        *,
        consumer: str,
        capability: str,
        provider: str,
        granted_by: str,
        reason: str,
        scope: dict[str, Any],
    ) -> Grant:
        now = _utc_now_iso()
        grant = Grant(
            grant_id=_new_grant_id(),
            consumer=consumer,
            provider=provider,
            capability=capability,
            scope=dict(scope),
            state=GrantState.ACTIVE,
            granted_by=granted_by,
            granted_at=now,
            reason=reason,
            updated_at=now,
        )
        self._execute(
            f"INSERT INTO {_REGISTRY_TABLE} ({_COLUMNS}) "
            f"VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            self._grant_params(grant),
        )
        logger.info(
            "Grant %s created: %s -> %s (by %s)",
            grant.grant_id,
            grant.consumer,
            grant.capability,
            grant.granted_by,
        )
        self._record_change(grant, AuditAction.GRANT_CREATED, "created")
        return grant

    def revoke(self, grant_id: str) -> Grant:
        """Revoke one grant — immediate, persisted (PERM-005, arch. 12 §6
        ``revoke``).

        Raises:
            GrantNotFoundError: The identifier does not exist.
            GrantStateError: The grant is already revoked.
        """
        grant = self._mutate_state(
            grant_id,
            GrantState.REVOKED,
            allowed_from=frozenset({GrantState.ACTIVE, GrantState.SUSPENDED}),
            timestamp_field="revoked_at",
        )
        logger.info(
            "Grant %s revoked (consumer %s, capability %s)",
            grant_id,
            grant.consumer,
            grant.capability,
        )
        self._record_change(grant, AuditAction.GRANT_REVOKED, "revoked")
        return grant

    def suspend_consumer_grants(self, consumer: str) -> int:
        """Suspend every active grant of one consumer (PERM-006): called at
        the uninstallation of the plugin (the pipeline hook passes the bare
        plugin id; the consumer principal is ``plugin:<id>``).

        Returns:
            The number of grants transitioned ``active → suspended``.
        """
        return self._transition_consumer_grants(
            consumer=self._consumer_principal(consumer),
            from_state=GrantState.ACTIVE,
            to_state=GrantState.SUSPENDED,
            timestamp_field="suspended_at",
            action=AuditAction.GRANT_SUSPENDED,
            label="suspended",
        )

    def restore_consumer_grants(self, consumer: str, *, confirmed: bool) -> int:
        """Restore the suspended grants of one consumer **after an explicit
        confirmation** (PERM-006, arch. 08 §6: re-association after
        confirmation).

        Raises:
            GrantStateError: ``confirmed`` is ``False`` — the restoration is
                never implicit.
        Returns:
            The number of grants transitioned ``suspended → active``.
        """
        if not confirmed:
            msg = (
                f"Restoring the grants of {consumer!r} requires the explicit "
                "confirmation of the user (PERM-006, arch. 08 §6)"
            )
            raise GrantStateError(msg)
        return self._transition_consumer_grants(
            consumer=self._consumer_principal(consumer),
            from_state=GrantState.SUSPENDED,
            to_state=GrantState.ACTIVE,
            timestamp_field="restored_at",
            action=AuditAction.GRANT_RESTORED,
            label="restored",
        )

    # -------------------------------------------------------------- queries --

    def get(self, grant_id: str) -> Grant:
        """Return one grant.

        Raises:
            GrantNotFoundError: The identifier does not exist.
        """
        row = self._execute(
            f"SELECT {_COLUMNS} FROM {_REGISTRY_TABLE} WHERE grant_id = ?",
            (grant_id,),
        ).fetchone()
        if row is None:
            msg = f"Grant {grant_id!r} does not exist"
            raise GrantNotFoundError(msg)
        return self._grant_from_row(row)

    def list(
        self,
        *,
        consumer: str | None = None,
        provider: str | None = None,
        capability: str | None = None,
        state: GrantState | None = None,
    ) -> list[Grant]:
        """List the grants with optional filters (arch. 12 §6 ``list``).

        Listing never raises on an absent capability (arch. 11 §6: a grant
        of an uninstalled provider is kept, without effect).
        """
        clauses: list[str] = []
        params: list[Any] = []
        if consumer is not None:
            clauses.append("consumer = ?")
            params.append(consumer)
        if provider is not None:
            clauses.append("provider = ?")
            params.append(provider)
        if capability is not None:
            clauses.append("capability = ?")
            params.append(capability)
        if state is not None:
            clauses.append("state = ?")
            params.append(state.value)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_REGISTRY_TABLE}{where} ORDER BY granted_at, grant_id",
            tuple(params),
        ).fetchall()
        return [self._grant_from_row(row) for row in rows]

    def history(
        self,
        *,
        consumer: str | None = None,
        object_contains: str | None = None,
        limit: int = 1000,
    ) -> Sequence[AuditEntry]:
        """The audit history of the grant changes (arch. 12 §6 ``history``).

        Args:
            consumer: Filter by audited principal (``plugin:<id>`` or the
                decision maker).
            object_contains: Substring filter on the audited object (ex. a
                capability reference).
            limit: Maximum number of entries returned.

        Returns:
            The matching :class:`~orbit.core.permissions.audit.AuditEntry`
            list, most recent last.
        """
        entries = self._audit_log.query(
            principal=consumer,
            action=None,
            limit=limit,
        )
        if object_contains is None:
            return [
                entry
                for entry in entries
                if entry.action
                in (
                    AuditAction.GRANT_CREATED.value,
                    AuditAction.GRANT_REVOKED.value,
                    AuditAction.GRANT_SUSPENDED.value,
                    AuditAction.GRANT_RESTORED.value,
                )
            ]
        return [
            entry
            for entry in entries
            if entry.action
            in (
                AuditAction.GRANT_CREATED.value,
                AuditAction.GRANT_REVOKED.value,
                AuditAction.GRANT_SUSPENDED.value,
                AuditAction.GRANT_RESTORED.value,
            )
            and object_contains in entry.object
        ]

    # ------------------------------------------------------------ internals --

    @staticmethod
    def _consumer_principal(consumer: str) -> str:
        """Accept both the bare plugin id (pipeline hook) and the full
        principal (``plugin:<id>``)."""
        return consumer if consumer.startswith("plugin:") else f"plugin:{consumer}"

    def _transition_consumer_grants(
        self,
        *,
        consumer: str,
        from_state: GrantState,
        to_state: GrantState,
        timestamp_field: str,
        action: AuditAction,
        label: str,
    ) -> int:
        rows = self._execute(
            f"SELECT grant_id FROM {_REGISTRY_TABLE} "
            "WHERE consumer = ? AND state = ? ORDER BY granted_at, grant_id",
            (consumer, from_state.value),
        ).fetchall()
        now = _utc_now_iso()
        for (grant_id,) in rows:
            self._execute(
                f"UPDATE {_REGISTRY_TABLE} SET state = ?, {timestamp_field} = ?, "
                "updated_at = ? WHERE grant_id = ?",
                (to_state.value, now, now, grant_id),
            )
            grant = self.get(grant_id)
            logger.info("Grant %s %s (consumer %s)", grant_id, label, consumer)
            self._record_change(grant, action, label)
        return len(rows)

    def _mutate_state(
        self,
        grant_id: str,
        to_state: GrantState,
        *,
        allowed_from: frozenset[GrantState],
        timestamp_field: str,
    ) -> Grant:
        grant = self.get(grant_id)
        if grant.state not in allowed_from:
            msg = (
                f"Grant {grant_id!r} is {grant.state.value!r}: the transition to "
                f"{to_state.value!r} is illegal (arch. 12 §6)"
            )
            raise GrantStateError(msg)
        now = _utc_now_iso()
        self._execute(
            f"UPDATE {_REGISTRY_TABLE} SET state = ?, {timestamp_field} = ?, "
            "updated_at = ? WHERE grant_id = ?",
            (to_state.value, now, now, grant_id),
        )
        updated = self.get(grant_id)
        return updated

    def _record_change(self, grant: Grant, action: AuditAction, label: str) -> None:
        """Audit the change (arch. 12 §7: who, what, when) and notify the
        optional change publisher (the bootstrap wires it to the
        ``core.grant.changed`` EventBus publication — no EventBus import
        here, CORE-003)."""
        self._audit_log.append(
            principal=grant.granted_by,
            object=grant.capability,
            action=action,
            result="committed",
            details={
                "grant_id": grant.grant_id,
                "consumer": grant.consumer,
                "provider": grant.provider,
                "state": grant.state.value,
            },
        )
        if self._on_change is not None:
            try:
                self._on_change(grant, label)
            except Exception:
                logger.exception(
                    "The core.grant.changed publisher failed for grant %s "
                    "(the change is persisted and audited anyway)",
                    grant.grant_id,
                )

    @staticmethod
    def _grant_params(grant: Grant) -> tuple[Any, ...]:
        return (
            grant.grant_id,
            grant.consumer,
            grant.provider,
            grant.capability,
            json.dumps(grant.scope),
            grant.state.value,
            grant.granted_by,
            grant.granted_at,
            grant.reason,
            grant.suspended_at,
            grant.restored_at,
            grant.revoked_at,
            grant.updated_at,
        )

    def _grant_from_row(self, row: tuple[Any, ...]) -> Grant:
        (
            grant_id,
            consumer,
            provider,
            capability,
            scope_raw,
            state,
            granted_by,
            granted_at,
            reason,
            suspended_at,
            restored_at,
            revoked_at,
            updated_at,
        ) = row
        return Grant(
            grant_id=grant_id,
            consumer=consumer,
            provider=provider,
            capability=capability,
            scope=json.loads(scope_raw),
            state=GrantState(state),
            granted_by=granted_by,
            granted_at=granted_at,
            reason=reason,
            suspended_at=suspended_at,
            restored_at=restored_at,
            revoked_at=revoked_at,
            updated_at=updated_at,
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
            msg = f"AuthorizationRegistry storage operation failed: {error}"
            raise PermissionLayerError(msg) from error


def _new_grant_id() -> str:
    return uuid.uuid4().hex
