"""AccessRequestRegistry — the persisted access requests (prompt 05-03,
arch. 11 §4, arch. 12 §2/§5).

The registry answers the question **"who asked for access to what, and what
was decided?"**. It extends the permission truth layer of prompt 05-01
without touching the interfaces of its registers (rule "Ne pas modifier" of
the prompt): the grants keep living in the
:class:`~orbit.core.permissions.authorization.AuthorizationRegistry` — the
request only *precedes* a possible grant, it never is one (PERM-002: only a
human decision creates a grant).

Bounds and rules:

- **CAP-003**: creating a request is **asynchronous and non-blocking** by
  contract — :meth:`AccessRequestRegistry.create` persists a ``pending``
  request and returns immediately; nobody waits for the decision (the
  consumer keeps running in degraded mode);
- **CAP-004 / PERM-002**: a decision (``granted``/``rejected``) is a human
  decision taken through the administration API (arch. 12 §6); the SDK can
  never call :meth:`decide`;
- **CUI-804**: both outcomes are audited (``access_request.granted`` /
  ``access_request.rejected``) and a decided request is **never removed** —
  a rejection stays consultable in state ``rejected``; deciding twice is an
  explicit :class:`AccessRequestStateError` (idempotence of the human
  decision);
- **arch. 12 §5 (DEC-V11)**: a request may target a capability the consumer
  never declared (the manifest does not bound the requests); it must target
  an **active** capability — an unknown reference is a typed error, never a
  ``pending`` request;
- **arch. 11 §4**: the request state lives **here** (persisted in
  ``orbit.db``), never in the notification system — the notification
  (degraded variant of prompt 05-03: the ``core.access.request.created``
  EventBus publication, wired by the bootstrap) is only an information
  channel; the NotificationCenter of phase 09 will consume the same events
  without becoming the source of truth;
- **CORE-003**: the registry depends on the storage layer only (its table
  ``access_requests`` is created by the versioned migration v5 of
  :mod:`orbit.core.storage.core_db`) and never imports the EventBus — the
  publications go through the injected ``on_created``/``on_decided``
  callbacks, like the ``core.grant.changed`` wiring of 05-01.

Duplicate-request policy (documented choice of prompt 05-03 task 1): a
second ``create`` for the same (consumer, capability) while a request is
still ``pending`` does **not** duplicate it and does **not** reject — the
existing request is returned with its ``reason`` **updated** (and
``updated_at`` stamped). Rationale: a plugin running in degraded mode
re-issues the request on every degraded cycle; updating the reason keeps the
latest intent in front of the human decision without multiplying pending
cards (CUI-1307 anti-spam spirit) and without inventing a new error for a
normal, idempotent retry.
"""

from __future__ import annotations

import logging
import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry, GrantRequest
from orbit.core.permissions.capabilities import CapabilityRegistry
from orbit.core.permissions.errors import (
    AccessRequestNotFoundError,
    AccessRequestStateError,
    CapabilityNotFoundError,
    PermissionLayerError,
)
from orbit.core.permissions.refs import CapabilityRef, parse_capability_ref
from orbit.core.services import Service, ServiceState
from orbit.core.storage.manager import StorageManager

__all__ = [
    "AccessRequest",
    "AccessRequestRegistry",
    "AccessRequestState",
]

logger = logging.getLogger("orbit.core.permissions.requests")

_REQUESTS_TABLE = "access_requests"

_COLUMNS = (
    "request_id, consumer, capability, reason, state, created_at, updated_at, "
    "decided_at, decided_by, grant_id"
)


class AccessRequestState(StrEnum):
    """The three documented states of an access request (prompt 05-03,
    arch. 11 §4, CUI-804)."""

    #: Created, awaiting the human decision (CAP-003).
    PENDING = "pending"
    #: Granted by a human decision (an ``active`` grant was created).
    GRANTED = "granted"
    #: Rejected by a human decision — consultable, never removed (CUI-804).
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class AccessRequest:
    """One persisted access request (arch. 11 §4 shape)."""

    request_id: str
    consumer: str
    capability: str
    reason: str
    state: AccessRequestState
    created_at: str
    updated_at: str
    decided_at: str | None = None
    decided_by: str | None = None
    grant_id: str | None = None


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class AccessRequestRegistry(Service):
    """The persistent source of truth of the access requests (CORE-003).

    As a Core component it registers on the service registry (name
    ``access-request-registry``, after ``authorization-registry``). The
    ``on_created``/``on_decided`` callbacks are wired by the bootstrap to
    the ``core.access.request.created`` / ``core.access.request.decided``
    EventBus publications (degraded notification variant of prompt 05-03
    task 4 — the NotificationCenter of phase 09 will replace the provisional
    path; the request state stays here in any case).
    """

    def __init__(
        self,
        storage: StorageManager,
        audit_log: AuditLog,
        capability_registry: CapabilityRegistry,
        authorization_registry: AuthorizationRegistry,
        *,
        on_created: Callable[[AccessRequest], None] | None = None,
        on_decided: Callable[[AccessRequest], None] | None = None,
    ) -> None:
        super().__init__(
            name="access-request-registry",
            dependencies=("storage", "audit-log", "capability-registry", "authorization-registry"),
        )
        self._storage = storage
        self._audit_log = audit_log
        self._capability_registry = capability_registry
        self._authorization_registry = authorization_registry
        self._on_created = on_created
        self._on_decided = on_decided

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Bind to the open internal database (opened and migrated by the
        StorageManager, started before this component)."""
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        """Release nothing: the connection stays owned by the storage layer."""
        self._set_state(ServiceState.STOPPED)

    # ------------------------------------------------------------- create ---

    def create(
        self,
        consumer: str,
        capability: str | CapabilityRef,
        reason: str,
    ) -> AccessRequest:
        """Create (or refresh) one access request — **non-blocking**
        (CAP-003): the call returns the ``pending`` request immediately and
        nobody waits for the decision.

        Args:
            consumer: The verified principal of the requester
                (``plugin:<id>`` — injected by the Core, PERM-004).
            capability: The targeted canonical capability reference. It
                must be an **active** capability; the manifest of the
                consumer never bounds the request (arch. 12 §5, DEC-V11).
            reason: The English, human-readable rationale shown to the user
                in the decision UI (I18N-001).

        Returns:
            The persisted request — a freshly created one, or the still
            ``pending`` one with its ``reason`` refreshed (documented
            duplicate policy of the module docstring).

        Raises:
            CapabilityRefError: The reference is malformed.
            CapabilityNotFoundError: The capability is not in the active
                inventory — a typed error, never a ``pending`` request
                (prompt 05-03 §8 test 4).
            PermissionLayerError: The storage write failed.
        """
        ref = (
            capability
            if isinstance(capability, CapabilityRef)
            else parse_capability_ref(capability)
        )
        self._require_active_capability(ref)
        existing = self._find_pending(consumer, str(ref))
        if existing is not None:
            return self._refresh_reason(existing, reason)
        now = _utc_now_iso()
        request = AccessRequest(
            request_id=_new_request_id(),
            consumer=consumer,
            capability=str(ref),
            reason=reason,
            state=AccessRequestState.PENDING,
            created_at=now,
            updated_at=now,
        )
        self._execute(
            f"INSERT INTO {_REQUESTS_TABLE} ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            self._request_params(request),
        )
        logger.info(
            "Access request %s created: %s -> %s",
            request.request_id,
            request.consumer,
            request.capability,
        )
        self._audit_log.append(
            principal=request.consumer,
            object=request.capability,
            action=AuditAction.ACCESS_REQUEST_CREATED,
            result="pending",
            details={"request_id": request.request_id, "reason": request.reason},
        )
        self._notify(self._on_created, request)
        return request

    # ------------------------------------------------------------ decide ---

    def decide(
        self,
        request_id: str,
        *,
        granted: bool,
        decided_by: str,
    ) -> AccessRequest:
        """Apply the **human** decision on one pending request (CAP-004,
        PERM-002, CUI-804).

        A grant decision creates an ``active`` grant through the
        AuthorizationRegistry, naming ``decided_by`` and carrying the
        request reason (arch. 12 §6); a rejection leaves the request in the
        consultable ``rejected`` state. Both outcomes are audited and
        notified through the ``on_decided`` callback (the plugin is informed
        of the decision — ``core.grant.changed`` for a grant,
        ``core.access.request.decided`` for both outcomes).

        Args:
            request_id: The request identifier.
            granted: ``True`` to grant, ``False`` to reject.
            decided_by: The principal who took the decision (``user`` for
                the local administration — never a plugin, PERM-002).

        Returns:
            The updated, frozen request.

        Raises:
            AccessRequestNotFoundError: The identifier does not exist.
            AccessRequestStateError: The request is not ``pending`` anymore
                (explicit rejection of a double decision, CUI-804).
            DuplicateGrantError: An active or suspended grant already
                covers the pair — the request stays ``pending``.
            PermissionLayerError: The storage write failed.
        """
        request = self.get(request_id)
        if request.state is not AccessRequestState.PENDING:
            msg = (
                f"Access request {request_id!r} is {request.state.value!r}: the decision "
                "is already taken and is final (CUI-804) — the request stays consultable"
            )
            raise AccessRequestStateError(msg)
        grant_id: str | None = None
        if granted:
            grant = self._authorization_registry.grant(
                GrantRequest(
                    consumer=request.consumer,
                    capability=parse_capability_ref(request.capability),
                    granted_by=decided_by,
                    reason=request.reason,
                )
            )
            grant_id = grant.grant_id
        now = _utc_now_iso()
        state = AccessRequestState.GRANTED if granted else AccessRequestState.REJECTED
        self._execute(
            f"UPDATE {_REQUESTS_TABLE} SET state = ?, decided_at = ?, decided_by = ?, "
            "grant_id = ?, updated_at = ? WHERE request_id = ?",
            (state.value, now, decided_by, grant_id, now, request_id),
        )
        decided = self.get(request_id)
        logger.info(
            "Access request %s %s (by %s, capability %s, consumer %s)",
            request_id,
            state.value,
            decided_by,
            decided.capability,
            decided.consumer,
        )
        self._audit_log.append(
            principal=decided_by,
            object=decided.capability,
            action=(
                AuditAction.ACCESS_REQUEST_GRANTED
                if granted
                else AuditAction.ACCESS_REQUEST_REJECTED
            ),
            result="granted" if granted else "rejected",
            details={
                "request_id": decided.request_id,
                "consumer": decided.consumer,
                "grant_id": grant_id,
            },
        )
        self._notify(self._on_decided, decided)
        return decided

    # ------------------------------------------------------------ queries ---

    def get(self, request_id: str) -> AccessRequest:
        """Return one request.

        Raises:
            AccessRequestNotFoundError: The identifier does not exist.
        """
        row = self._execute(
            f"SELECT {_COLUMNS} FROM {_REQUESTS_TABLE} WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if row is None:
            msg = f"Access request {request_id!r} does not exist"
            raise AccessRequestNotFoundError(msg)
        return self._request_from_row(row)

    def list(
        self,
        *,
        consumer: str | None = None,
        capability: str | None = None,
        state: AccessRequestState | None = None,
    ) -> list[AccessRequest]:
        """List the requests with optional filters (the administration
        listing of arch. 11 §4 / ui 08 §4 "Demandes en attente").

        Listing never raises on an absent capability: a decided request
        stays consultable even after its capability left the inventory
        (CUI-804: no silent disappearance).
        """
        clauses: list[str] = []
        params: list[Any] = []
        if consumer is not None:
            clauses.append("consumer = ?")
            params.append(consumer)
        if capability is not None:
            clauses.append("capability = ?")
            params.append(capability)
        if state is not None:
            clauses.append("state = ?")
            params.append(state.value)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_REQUESTS_TABLE}{where} ORDER BY created_at, request_id",
            tuple(params),
        ).fetchall()
        return [self._request_from_row(row) for row in rows]

    def pending_request(self, consumer: str, capability: str) -> AccessRequest | None:
        """The still-pending request of ``(consumer, capability)``, if any
        (used by the discovery state computation, prompt 05-03 task 2)."""
        return self._find_pending(consumer, capability)

    def latest_request(
        self, consumer: str, capability: str, state: AccessRequestState
    ) -> AccessRequest | None:
        """The most recent request of ``(consumer, capability)`` in the
        given state (used by the discovery ``rejected`` state — the refusal
        stays consultable, CUI-804)."""
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_REQUESTS_TABLE} "
            "WHERE consumer = ? AND capability = ? AND state = ? "
            "ORDER BY created_at DESC, request_id DESC LIMIT 1",
            (consumer, capability, state.value),
        ).fetchall()
        return self._request_from_row(rows[0]) if rows else None

    # ---------------------------------------------------------- internals --

    def _require_active_capability(self, ref: CapabilityRef) -> None:
        """A request must target an active capability (arch. 11 §2: the
        active inventory is what can be requested) — an unknown reference
        is a typed error, never a ``pending`` request."""
        try:
            self._capability_registry.get(ref)
        except CapabilityNotFoundError as error:
            msg = (
                f"Cannot request access: capability {ref} is not active "
                "(never exposed or withdrawn) — a request targets an active "
                "capability (arch. 11 §4)"
            )
            raise CapabilityNotFoundError(msg) from error

    def _find_pending(self, consumer: str, capability: str) -> AccessRequest | None:
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_REQUESTS_TABLE} "
            "WHERE consumer = ? AND capability = ? AND state = ? "
            "ORDER BY created_at, request_id LIMIT 1",
            (consumer, capability, AccessRequestState.PENDING.value),
        ).fetchall()
        return self._request_from_row(rows[0]) if rows else None

    def _refresh_reason(self, existing: AccessRequest, reason: str) -> AccessRequest:
        """Duplicate policy: refresh the ``reason`` of the still-pending
        request instead of duplicating it (documented in the module
        docstring)."""
        now = _utc_now_iso()
        self._execute(
            f"UPDATE {_REQUESTS_TABLE} SET reason = ?, updated_at = ? WHERE request_id = ?",
            (reason, now, existing.request_id),
        )
        refreshed = self.get(existing.request_id)
        logger.debug(
            "Access request %s reason refreshed (still pending, no duplication)",
            refreshed.request_id,
        )
        return refreshed

    def _notify(
        self, callback: Callable[[AccessRequest], None] | None, request: AccessRequest
    ) -> None:
        """Invoke the optional publication callback; a failure of the
        notification channel never affects the persisted truth (GLOB-004 —
        the request state lives here, not in the notification system)."""
        if callback is None:
            return
        try:
            callback(request)
        except Exception:
            logger.exception(
                "The access-request publication callback failed for request %s "
                "(the request is persisted and audited anyway)",
                request.request_id,
            )

    @staticmethod
    def _request_params(request: AccessRequest) -> tuple[Any, ...]:
        return (
            request.request_id,
            request.consumer,
            request.capability,
            request.reason,
            request.state.value,
            request.created_at,
            request.updated_at,
            request.decided_at,
            request.decided_by,
            request.grant_id,
        )

    def _request_from_row(self, row: tuple[Any, ...]) -> AccessRequest:
        (
            request_id,
            consumer,
            capability,
            reason,
            state,
            created_at,
            updated_at,
            decided_at,
            decided_by,
            grant_id,
        ) = row
        return AccessRequest(
            request_id=request_id,
            consumer=consumer,
            capability=capability,
            reason=reason,
            state=AccessRequestState(state),
            created_at=created_at,
            updated_at=updated_at,
            decided_at=decided_at,
            decided_by=decided_by,
            grant_id=grant_id,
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
            msg = f"AccessRequestRegistry storage operation failed: {error}"
            raise PermissionLayerError(msg) from error


def _new_request_id() -> str:
    return uuid.uuid4().hex
