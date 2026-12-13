"""ToolRegistry — the inventory of the active tools (prompt 06-01, arch. 14
§3, arch. 03 ``IToolRegistry``).

The registry answers **"which tools are available, and with which
contract?"** for the *tool-specific* fields of arch. 14 §2 (risk, forced
audit, default timeout), keyed by the canonical capability reference. It
**never authorizes** (that is the PermissionManager's role, arch. 03 §1)
and it consumes the storage layer only (CORE-003).

Design boundary (justified in the 06-01 report): the declared contract and
the availability (``available``/``paused``/``stopping``) stay in the
:class:`~orbit.core.permissions.capabilities.CapabilityRegistry` — one
truth for one lifecycle — while this registry stores the tool-specific
metadata and mirrors the active set: a tool is registered during the
provider's Initialize, withdrawn **before** ``on_stop`` (LC-006) and on any
activation compensation, and the table is cleared at Core start (nothing is
active before the plugins are activated, arch. 06 §1.2).
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import UTC, datetime
from typing import Any

from orbit.core.permissions.refs import CapabilityRef
from orbit.core.services import Service, ServiceState
from orbit.core.storage.manager import StorageManager
from orbit.core.tools.models import ToolMetadata, ToolRecord, ToolRegistryError, ToolRisk

__all__ = ["ToolRegistry"]

logger = logging.getLogger("orbit.core.tools.registry")

_TABLE = "tool_registry"

_COLUMNS = (
    "capability_ref, provider_id, name, major, version, description, "
    "input_schema, output_schema, idempotent, risk, audited, timeout_default, "
    "registered_at, updated_at"
)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class ToolRegistry(Service):
    """Persistent inventory of the tool-specific contract fields (CORE-003)."""

    def __init__(self, storage: StorageManager) -> None:
        super().__init__(name="tool-registry", dependencies=("storage",))
        self._storage = storage

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Reconcile the table to the empty active set (arch. 06 §1.2)."""
        self._set_state(ServiceState.RUNNING)
        self._execute(f"DELETE FROM {_TABLE}")
        logger.debug("ToolRegistry reconciled to the empty active set")

    async def stop(self) -> None:
        """No resource of its own (the storage layer owns the connection)."""
        self._set_state(ServiceState.STOPPED)

    # ----------------------------------------------------------- mutations ---

    def register(self, metadata: ToolMetadata) -> ToolRecord:
        """Register the metadata of one tool of the verified provider.

        Raises:
            ToolRegistryError: The tool is already registered (the
                CapabilityRegistry duplicate check normally fires first), the
                reference is not a ``tool`` reference, or the storage write
                failed.
        """
        if metadata.ref.kind != "tool":
            msg = f"The tool registry only accepts kind 'tool' references, got {metadata.ref}"
            raise ToolRegistryError(msg)
        if not metadata.input_schema:
            msg = (
                f"Tool {metadata.ref} has no input schema (TOOL-001: refused at registration, "
                "never validated lazily at invocation)"
            )
            raise ToolRegistryError(msg)
        now = _utc_now_iso()
        record = ToolRecord(metadata=metadata, registered_at=now, updated_at=now)
        try:
            self._execute(
                f"""
                INSERT INTO {_TABLE} ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(metadata.ref),
                    metadata.provider_id,
                    metadata.ref.name,
                    metadata.ref.major,
                    metadata.version,
                    metadata.description,
                    json.dumps(metadata.input_schema),
                    json.dumps(metadata.output_schema),
                    int(metadata.idempotent),
                    metadata.risk.value,
                    int(metadata.audited),
                    metadata.timeout_default,
                    record.registered_at,
                    record.updated_at,
                ),
            )
        except ToolRegistryError as error:
            # ``_execute`` wraps every sqlite failure (the integrity
            # violation of the PRIMARY KEY included): unwrap it to tell the
            # double registration apart from a genuine storage failure.
            if isinstance(error.__cause__, sqlite3.IntegrityError):
                msg = f"Tool {metadata.ref} is already registered (double registration)"
                raise ToolRegistryError(msg) from error.__cause__
            raise
        logger.info("Tool %s registered (provider %s)", metadata.ref, metadata.provider_id)
        return record

    def withdraw(self, ref: CapabilityRef) -> None:
        """Remove one tool from the active inventory (LC-006: **before**
        ``on_stop``, and on activation compensation). Idempotent."""
        deleted = self._execute(
            f"DELETE FROM {_TABLE} WHERE capability_ref = ?",
            (str(ref),),
        ).rowcount
        if deleted:
            logger.info("Tool %s withdrawn", ref)

    # ------------------------------------------------------------ queries ---

    def get(self, ref: CapabilityRef) -> ToolRecord:
        """Return the record of ``ref``.

        Raises:
            ToolRegistryError: The tool is not registered.
        """
        row = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE} WHERE capability_ref = ?",
            (str(ref),),
        ).fetchone()
        if row is None:
            msg = f"Tool {ref} is not registered (never exposed or withdrawn)"
            raise ToolRegistryError(msg)
        return self._record_from_row(row)

    def get_optional(self, ref: CapabilityRef) -> ToolRecord | None:
        """Return the record of ``ref``, or ``None`` when it is not
        registered (the availability check stays with the caller)."""
        row = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE} WHERE capability_ref = ?",
            (str(ref),),
        ).fetchone()
        return None if row is None else self._record_from_row(row)

    def list(self, *, provider: str | None = None) -> list[ToolRecord]:
        """List the active tools, optionally filtered by provider."""
        if provider is None:
            rows = self._execute(
                f"SELECT {_COLUMNS} FROM {_TABLE} ORDER BY capability_ref"
            ).fetchall()
        else:
            rows = self._execute(
                f"SELECT {_COLUMNS} FROM {_TABLE} WHERE provider_id = ? ORDER BY capability_ref",
                (provider,),
            ).fetchall()
        return [self._record_from_row(row) for row in rows]

    # ------------------------------------------------------------ storage ---

    def _record_from_row(self, row: tuple[Any, ...]) -> ToolRecord:
        (
            _capability_ref,
            provider_id,
            name,
            major,
            version,
            description,
            input_raw,
            output_raw,
            idempotent,
            risk,
            audited,
            timeout_default,
            registered_at,
            updated_at,
        ) = row
        metadata = ToolMetadata(
            # Rebuilt from the stored identity columns: the canonical form
            # is derived, never trusted from the raw string.
            ref=CapabilityRef.from_parts("tool", provider_id, name, major),
            provider_id=provider_id,
            version=version,
            description=description,
            input_schema=json.loads(input_raw),
            output_schema=json.loads(output_raw),
            idempotent=bool(idempotent),
            risk=ToolRisk(risk),
            audited=bool(audited),
            timeout_default=float(timeout_default),
        )
        return ToolRecord(metadata=metadata, registered_at=registered_at, updated_at=updated_at)

    def _execute(self, statement: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        """Run one statement on the Core database connection (CORE-003).

        Raises:
            ToolRegistryError: The storage operation failed.
        """
        connection = self._storage.core_database.connection()
        try:
            return connection.execute(statement, params)
        except sqlite3.Error as error:
            msg = f"ToolRegistry storage operation failed: {error}"
            raise ToolRegistryError(msg) from error
