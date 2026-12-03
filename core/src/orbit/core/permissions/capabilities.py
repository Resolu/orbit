"""CapabilityRegistry — the inventory of the **active** capabilities
(prompt 05-01 task 2, arch. 11 §1/§2/§6).

The registry answers the question **"what is exposed?"**: for every active
capability, the provider (verified identity, PERM-004), the type, the major
version, the declared contract (schemas, idempotence, description) and the
availability (``available`` / ``paused`` / ``stopping``). It is one of the
three decoupled registries of the DEC-V13 model: it **describes, it never
judges** — the authorization evaluation belongs to the PermissionManager
(prompt 05-02) and the grants live in the AuthorizationRegistry.

Bounds (CORE-003, CAP-006, LC-006):

- the registry depends on the **storage layer only** — its table
  ``capability_registry`` is created and evolved exclusively by the
  versioned migrations of :mod:`orbit.core.storage.core_db`;
- a capability has **one provider, one kind, one major version** (CAP-006);
  the provider is always the Core-verified identity, never a
  plugin-declared one (PERM-004);
- the table mirrors the **active set only**: the Core clears it at start
  (nothing is active before the plugins are activated — arch. 06 §1.2) and
  registrations are reconciled at each activation; the withdrawal is
  performed by the Core **before** ``on_stop`` (LC-006) through the
  activation-ledger undo callbacks.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from orbit.core.permissions.errors import (
    CapabilityNotFoundError,
    CapabilityRegistryError,
    CapabilityUnavailableError,
    DuplicateCapabilityError,
)
from orbit.core.permissions.refs import CAPABILITY_KINDS, CapabilityRef
from orbit.core.services import Service, ServiceState
from orbit.core.storage.manager import StorageManager

__all__ = [
    "CapabilityDefinition",
    "CapabilityNotFoundError",
    "CapabilityRecord",
    "CapabilityRegistry",
    "CapabilityStatus",
    "CapabilityUnavailableError",
]

logger = logging.getLogger("orbit.core.permissions.capabilities")

_REGISTRY_TABLE = "capability_registry"

_COLUMNS = (
    "capability_ref, provider_id, kind, name, major, version, description, "
    "input_schema, output_schema, idempotent, status, registered_at, updated_at"
)


class CapabilityStatus(StrEnum):
    """Availability of an active capability (arch. 11 §1/§6)."""

    #: Registered and invokable.
    AVAILABLE = "available"
    #: Provider paused: still inventoried, not invokable (``CapabilityUnavailable``).
    PAUSED = "paused"
    #: Provider stopping: withdrawn by LC-006 momentarily; the transient
    #: status keeps the inventory honest during the Stop sequence.
    STOPPING = "stopping"


@dataclass(frozen=True, slots=True)
class CapabilityDefinition:
    """The declared contract of one capability (arch. 11 §2 pseudo-code).

    Plain, JSON-ready value object handed by the provider through
    ``ctx.capabilities.expose`` (SDK 1.1). The provider identity is **not**
    part of the definition (PERM-004): the Core stamps it from the verified
    plugin identity.

    Attributes:
        kind: One of the versioned kinds (``api``/``tool``/``mcp``/``generic``).
            The ``event`` kind is a manifest-level grant object
            (``event:publish|subscribe:<pattern>``, arch. 12 §1) and is not
            exposed through ``expose``.
        name: The capability name (lowercase, dots/dashes allowed).
        version: Full SemVer of the capability; its major is part of the
            reference identity (COMPAT-001/003).
        description: Human-readable, English text shown for the access
            request (I18N-001); never HTML.
        input_schema: Declared JSON Schema of the payload (draft 2020-12).
        output_schema: Declared JSON Schema of the result.
        idempotent: Safety hint for retries (arch. 11 §2).
        provider: Must stay ``None`` — an attempt to declare a provider is
            rejected (PERM-004: the plugin never transmits its identity).
    """

    kind: str
    name: str
    version: str
    description: str = ""
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    idempotent: bool = False
    provider: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in CAPABILITY_KINDS - {"event"}:
            msg = (
                "CapabilityDefinition.kind must be one of "
                f"{sorted(CAPABILITY_KINDS - {'event'})} (the 'event' kind is a "
                f"manifest-level grant object, arch. 12 §1), got {self.kind!r}"
            )
            raise ValueError(msg)
        if not self.name or self.name.strip() != self.name:
            msg = "CapabilityDefinition.name must be a non-blank, trimmed string"
            raise ValueError(msg)
        if not self.version or self.version.strip() != self.version:
            msg = "CapabilityDefinition.version must be a non-blank SemVer string"
            raise ValueError(msg)
        if self.provider is not None:
            msg = (
                "CapabilityDefinition must not declare a provider (PERM-004: the "
                "Core stamps the verified plugin identity, the plugin never "
                "transmits it)"
            )
            raise ValueError(msg)

    @property
    def major(self) -> int:
        """The major part of ``version`` (part of the identity, COMPAT-003)."""
        head = self.version.split(".")[0]
        if not head.isdigit():
            msg = f"CapabilityDefinition.version {self.version!r} is not a SemVer string"
            raise ValueError(msg)
        return int(head)


@dataclass(frozen=True, slots=True)
class CapabilityRecord:
    """One inventoried active capability (arch. 11 §1)."""

    ref: CapabilityRef
    provider_id: str
    version: str | None
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    idempotent: bool
    status: CapabilityStatus
    registered_at: str
    updated_at: str


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class CapabilityRegistry(Service):
    """The persistent inventory of the active capabilities (CORE-003).

    As a Core component it registers on the service registry of prompt
    01-02 (name ``capability-registry``, after ``storage``).
    """

    def __init__(self, storage: StorageManager) -> None:
        super().__init__(name="capability-registry", dependencies=("storage",))
        self._storage = storage

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Reconcile the table to the **empty active set** (arch. 11 §1:
        rebuilt at each activation; nothing is active at Core start — arch.
        06 §1.2)."""
        self._set_state(ServiceState.RUNNING)
        self._execute(f"DELETE FROM {_REGISTRY_TABLE}")
        logger.debug("CapabilityRegistry reconciled to the empty active set")

    async def stop(self) -> None:
        """No resource of its own to release (the storage layer owns the
        connection); the active set is meaningless after shutdown."""
        self._set_state(ServiceState.STOPPED)

    # ----------------------------------------------------------- mutations ---

    def register(self, *, provider_id: str, definition: CapabilityDefinition) -> CapabilityRecord:
        """Register one capability of the **verified** provider (PERM-004).

        Args:
            provider_id: The Core-verified plugin identifier (never
                plugin-declared).
            definition: The declared contract of the capability.

        Returns:
            The immutable record as stored.

        Raises:
            DuplicateCapabilityError: The same reference is already active
                (double registration, arch. 06 §3.1).
            CapabilityRegistryError: The definition is malformed or the
                storage write failed.
        """
        if definition.provider is not None:
            msg = (
                "A capability definition must not declare a provider (PERM-004); "
                f"got {definition.provider!r} for the verified provider {provider_id!r}"
            )
            raise CapabilityRegistryError(msg)
        try:
            ref = CapabilityRef.from_parts(
                definition.kind, provider_id, definition.name, definition.major
            )
        except Exception as error:
            msg = f"Invalid capability definition for provider {provider_id!r}: {error}"
            raise CapabilityRegistryError(msg) from error
        now = _utc_now_iso()
        record = CapabilityRecord(
            ref=ref,
            provider_id=provider_id,
            version=definition.version,
            description=definition.description,
            input_schema=dict(definition.input_schema or {}),
            output_schema=dict(definition.output_schema or {}),
            idempotent=definition.idempotent,
            status=CapabilityStatus.AVAILABLE,
            registered_at=now,
            updated_at=now,
        )
        try:
            self._execute(
                f"""
                INSERT INTO {_REGISTRY_TABLE} (
                    capability_ref, provider_id, kind, name, major, version,
                    description, input_schema, output_schema, idempotent,
                    status, registered_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(record.ref),
                    record.provider_id,
                    record.ref.kind,
                    record.ref.name,
                    record.ref.major,
                    record.version,
                    record.description,
                    json.dumps(record.input_schema),
                    json.dumps(record.output_schema),
                    int(record.idempotent),
                    record.status.value,
                    record.registered_at,
                    record.updated_at,
                ),
            )
        except sqlite3.IntegrityError as error:
            msg = f"Capability {record.ref} is already registered (double registration)"
            raise DuplicateCapabilityError(msg) from error
        except CapabilityRegistryError as error:
            if isinstance(error.__cause__, sqlite3.IntegrityError):
                msg = f"Capability {record.ref} is already registered (double registration)"
                raise DuplicateCapabilityError(msg) from error.__cause__
            raise
        logger.info("Capability %s registered (provider %s)", ref, provider_id)
        return record

    def withdraw(self, ref: CapabilityRef) -> None:
        """Remove one capability from the active inventory (LC-006: the Core
        performs the withdrawal **before** ``on_stop``).

        Idempotent by contract: the compensation may run the undo callback
        of an already-withdrawn registration.
        """
        deleted = self._execute(
            f"DELETE FROM {_REGISTRY_TABLE} WHERE capability_ref = ?",
            (str(ref),),
        ).rowcount
        if deleted:
            logger.info("Capability %s withdrawn", ref)

    def set_status(self, ref: CapabilityRef, status: CapabilityStatus) -> None:
        """Update the availability of one capability (arch. 11 §6: Pause →
        inventoried but not invokable; the plugin state wiring drives this).

        Raises:
            CapabilityNotFoundError: The capability is not registered.
        """
        updated = self._execute(
            f"UPDATE {_REGISTRY_TABLE} SET status = ?, updated_at = ? WHERE capability_ref = ?",
            (status.value, _utc_now_iso(), str(ref)),
        ).rowcount
        if not updated:
            msg = f"Cannot set {status.value!r}: capability {ref} is not registered"
            raise CapabilityNotFoundError(msg)

    # ------------------------------------------------------------ queries ---

    def get(self, ref: CapabilityRef) -> CapabilityRecord:
        """Return the record of ``ref``.

        Raises:
            CapabilityNotFoundError: The capability is not active.
        """
        row = self._execute(
            f"SELECT {_COLUMNS} FROM {_REGISTRY_TABLE} WHERE capability_ref = ?",
            (str(ref),),
        ).fetchone()
        if row is None:
            msg = f"Capability {ref} is not registered (never exposed or withdrawn)"
            raise CapabilityNotFoundError(msg)
        return self._record_from_row(row)

    def list(
        self, *, kind: str | None = None, provider: str | None = None
    ) -> list[CapabilityRecord]:
        """List the active capabilities, optionally filtered (CAP-001: the
        discovery lists everything — authorization is a separate layer)."""
        clauses: list[str] = []
        params: list[Any] = []
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        if provider is not None:
            clauses.append("provider_id = ?")
            params.append(provider)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_REGISTRY_TABLE}{where} ORDER BY capability_ref",
            tuple(params),
        ).fetchall()
        return [self._record_from_row(row) for row in rows]

    def ensure_invokable(self, ref: CapabilityRef) -> CapabilityRecord:
        """Return the record only if the capability is invokable right now
        (the caller-facing liveness check used by the invocation proxies).

        Raises:
            CapabilityNotFoundError: Not in the active inventory.
            CapabilityUnavailableError: Present but paused/stopping
                (arch. 11 §6).
        """
        record = self.get(ref)
        if record.status is not CapabilityStatus.AVAILABLE:
            msg = (
                f"Capability {ref} is not invokable: its provider is "
                f"{record.status.value!r} (arch. 11 §6)"
            )
            raise CapabilityUnavailableError(msg)
        return record

    # ------------------------------------------------------------ storage ---

    def _record_from_row(self, row: tuple[Any, ...]) -> CapabilityRecord:
        (
            _ref_raw,
            provider_id,
            kind,
            name,
            major,
            version,
            description,
            input_raw,
            output_raw,
            idempotent,
            status,
            registered_at,
            updated_at,
        ) = row
        return CapabilityRecord(
            ref=CapabilityRef.from_parts(kind, provider_id, name, major),
            provider_id=provider_id,
            version=version,
            description=description,
            input_schema=json.loads(input_raw),
            output_schema=json.loads(output_raw),
            idempotent=bool(idempotent),
            status=CapabilityStatus(status),
            registered_at=registered_at,
            updated_at=updated_at,
        )

    def _execute(self, statement: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        """Run one statement on the Core database connection (CORE-003: the
        storage layer only — never a private SQLite connection).

        Raises:
            CapabilityRegistryError: The storage operation failed.
        """
        connection = self._storage.core_database.connection()
        try:
            return connection.execute(statement, params)
        except sqlite3.Error as error:
            msg = f"CapabilityRegistry storage operation failed: {error}"
            raise CapabilityRegistryError(msg) from error
