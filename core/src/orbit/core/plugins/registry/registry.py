"""PluginRegistry — persistent inventory of the installed plugins
(prompt 02-02, arch. 03 §1 ``IPluginRegistry``, arch. 11 §1).

The registry answers the question **"who exists?"**: it is the persistent
inventory of the installed plugins and of their state (arch. 11 §1), stored
in the internal Core database ``data/core/orbit.db`` (DEC-P09) exclusively
through the storage layer of prompt 01-06 (CORE-003: its ``plugin_registry``
table, created/evolved only by the versioned migrations of
:mod:`orbit.core.storage.core_db`). It **never loads plugin code and never
reads plugin folders** (that is the PluginLoader's role, prompt 02-03): it
only keeps what the installation pipeline (prompt 02-05) transmits to it —
identity, state and summaries, never the full manifest (§12).

Responsibilities and bounds:

- **registration** (arch. 08 §3): a validated folder is registered
  ``Installed``; an invalid one ``InstalledInvalid`` with the structured,
  readable cause of the 02-01 manifest validation. A corrected folder is
  promoted back ``InstalledInvalid`` → ``Installed`` (re-validation).
- **identifier unicity** (MANIFEST-002): a second registration of an already
  registered ``id`` is refused with the cause *identifiant en conflit* — the
  registry is the persistent guarantee, the 02-01 check the local one.
- **state mutations** (CORE-002, LC-002): reserved to the LifecycleManager
  (prompt 02-04). The mutation API requires the
  :data:`LIFECYCLE_AUTHORITY` token issued by this module; any other caller
  is refused at the API. Every change is timestamped and persisted (LC-004,
  persistence half — the EventBus publication is done by prompt 02-04).
- **startup recovery** (arch. 06 §1.2): at start, every residual transient
  (or ``Degraded``) state left by a crash is resolved to its documented
  stable state with a journalised cause — Orbit never starts with a plugin
  "being started" ghost.
- **removal** (arch. 08 §6): :meth:`PluginRegistry.unregister` removes a
  plugin from the registry at uninstallation (called by prompt 02-05, which
  also writes the ``UninstalledData`` state where applicable).

Not implemented here (later prompts): the transition state machine (02-04),
capability registrations (CapabilityRegistry, phase 05) and authorization
grants (AuthorizationRegistry, 05-01).
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from pydantic import BaseModel, ConfigDict

from orbit.core.manifest.validation import InstalledInvalidCause
from orbit.core.plugins.registry.states import (
    RESIDUAL_TRANSIENT_RESOLUTION,
    TRANSIENT_STATES,
    PluginState,
)
from orbit.core.plugins.registry.summary import PluginSummary
from orbit.core.services import Service
from orbit.core.storage.manager import StorageManager

__all__ = [
    "EXECUTION_MODES",
    "LIFECYCLE_AUTHORITY",
    "PIPELINE_AUTHORITY",
    "InstallationPipelineAuthority",
    "LifecycleManagerAuthority",
    "PipelineIdentity",
    "PluginErrorCause",
    "PluginIdConflictError",
    "PluginNotFoundError",
    "PluginRecord",
    "PluginRegistry",
    "PluginRegistryError",
    "PluginStateMutationError",
]

logger = logging.getLogger("orbit.core.plugins.registry")

#: Execution modes accepted at registration (manifest ``runtime.mode``,
#: arch. 09; the pipeline transmits the value, the registry validates it).
EXECUTION_MODES: Final[frozenset[str]] = frozenset({"in-process", "subprocess"})

#: Name of the registry table (created by the versioned migrations of the
#: storage layer — never by this module).
_REGISTRY_TABLE: Final[str] = "plugin_registry"

_SERVICE_NAME: Final[str] = "plugin-registry"


# --- Errors -------------------------------------------------------------------


class PluginRegistryError(RuntimeError):
    """Base class of the PluginRegistry errors."""


class PluginIdConflictError(PluginRegistryError):
    """A plugin with this ``id`` is already registered (MANIFEST-002)."""


class PluginNotFoundError(PluginRegistryError):
    """The requested plugin is not registered (state ``Absent``)."""


class PluginStateMutationError(PluginRegistryError):
    """A state mutation was attempted outside the LifecycleManager bound
    (CORE-002, LC-002) or with an invalid target."""


# --- Reserved mutation authority (CORE-002, LC-002) ----------------------------


class _AuthorityToken:
    """Private module token: only this module can issue authorities."""

    __slots__ = ()


_PRIVATE_TOKEN: Final[_AuthorityToken] = _AuthorityToken()


class LifecycleManagerAuthority:
    """Caller token proving that a state mutation comes from the
    LifecycleManager (CORE-002, LC-002).

    Instances can only be created inside this module; the LifecycleManager
    (prompt 02-04) will receive :data:`LIFECYCLE_AUTHORITY` and pass it to
    :meth:`PluginRegistry.apply_state_change`. Any other component calling
    the mutation API — with ``None``, a foreign object or a self-made
    authority — is refused by the registry itself.
    """

    __slots__ = ()

    def __init__(self, token: _AuthorityToken = _PRIVATE_TOKEN) -> None:
        if type(token) is not _AuthorityToken:
            msg = (
                "LifecycleManagerAuthority cannot be constructed outside "
                "orbit.core.plugins.registry: state mutations are reserved to "
                "the LifecycleManager (CORE-002, LC-002)"
            )
            raise PluginStateMutationError(msg)


#: The authority instance handed to the LifecycleManager in prompt 02-04.
LIFECYCLE_AUTHORITY: Final[LifecycleManagerAuthority] = LifecycleManagerAuthority()


class InstallationPipelineAuthority:
    """Caller token proving that a registry change comes from the installation
    pipeline (prompt 02-05, arch. 08 §3/§6/§7).

    Mirrors :class:`LifecycleManagerAuthority`: instances can only be created
    inside this module; the pipeline of prompt 02-05 receives
    :data:`PIPELINE_AUTHORITY` for its own, machine-documented edges —
    ``→ InstalledInvalid`` (folder re-validated as invalid), ``→
    UninstalledData`` (folder removed, data kept, DEC-V17) and the identity
    refresh of an update by replacement (arch. 08 §7). Any other caller is
    refused by the registry itself.
    """

    __slots__ = ()

    def __init__(self, token: _AuthorityToken = _PRIVATE_TOKEN) -> None:
        if type(token) is not _AuthorityToken:
            msg = (
                "InstallationPipelineAuthority cannot be constructed outside "
                "orbit.core.plugins.registry: these registry changes are "
                "reserved to the installation pipeline (prompt 02-05)"
            )
            raise PluginStateMutationError(msg)


#: The authority instance handed to the installation pipeline in prompt 02-05.
PIPELINE_AUTHORITY: Final[InstallationPipelineAuthority] = InstallationPipelineAuthority()


@dataclass(frozen=True)
class PipelineIdentity:
    """Identity fields refreshed by the pipeline on an update by replacement
    (arch. 08 §7): the corrected/new folder may carry a new version, name or
    fingerprint while the state itself is unchanged."""

    name: str | None
    version: str | None
    execution_mode: str
    folder_path: str | None
    folder_fingerprint: str | None


# --- Persistable models ---------------------------------------------------------


class PluginErrorCause(BaseModel):
    """Persistable cause of an error state (``InstalledInvalid``, ``Failed``,
    or a startup-resolved residual state).

    For ``InstalledInvalid`` the structured cause of the 02-01 manifest
    validation (control, field, message) is preserved readable
    (``kind="manifest-validation"``); lifecycle failures (prompt 02-04) use
    ``kind="lifecycle"``; the startup recovery uses ``kind="startup"``.
    """

    model_config = ConfigDict(frozen=True)

    kind: str
    message: str
    control: str | None = None
    field: str | None = None
    details: dict[str, Any] = {}
    detected_at: str

    @classmethod
    def from_manifest_cause(cls, cause: InstalledInvalidCause) -> PluginErrorCause:
        """Wrap the structured 02-01 cause (readable round-trip)."""
        return cls(
            kind="manifest-validation",
            control=cause.control,
            field=cause.field,
            message=cause.message,
            details=cause.details,
            detected_at=cause.detected_at,
        )

    @classmethod
    def for_failure(
        cls,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        detected_at: datetime | None = None,
    ) -> PluginErrorCause:
        """Build a lifecycle failure cause (used by prompt 02-04)."""
        return cls(
            kind="lifecycle",
            message=message,
            details=details or {},
            detected_at=(detected_at or datetime.now(UTC)).isoformat(),
        )


@dataclass(frozen=True)
class PluginRecord:
    """Full persisted record of one registered plugin (registry read API).

    The identity fields are set at registration and refreshed by
    :meth:`PluginRegistry.record_revalidated`; ``state``, ``error_cause`` and
    ``state_changed_at`` evolve through the (LifecycleManager-reserved)
    mutations and the startup recovery.
    """

    plugin_id: str
    state: PluginState
    name: str | None
    version: str | None
    execution_mode: str
    folder_path: str | None
    folder_fingerprint: str | None
    error_cause: PluginErrorCause | None
    installed_at: str | None
    state_changed_at: str | None

    def to_summary(self) -> PluginSummary:
        """Project the record onto its administration view."""
        return PluginSummary(
            plugin_id=self.plugin_id,
            name=self.name,
            version=self.version,
            state=self.state,
            cause=self.error_cause.message if self.error_cause is not None else None,
            execution_mode=self.execution_mode,
            installed_at=self.installed_at,
            state_changed_at=self.state_changed_at,
            folder_path=self.folder_path,
        )


# --- Registry -------------------------------------------------------------------


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _validate_plugin_id(plugin_id: str) -> str:
    if not isinstance(plugin_id, str) or not plugin_id.strip():
        msg = "The plugin identifier must be a non-empty string"
        raise PluginRegistryError(msg)
    return plugin_id


def _validate_execution_mode(execution_mode: str) -> str:
    if execution_mode not in EXECUTION_MODES:
        msg = (
            f"Invalid execution mode {execution_mode!r}: expected one of "
            f"{sorted(EXECUTION_MODES)} (manifest runtime.mode, arch. 09)"
        )
        raise PluginRegistryError(msg)
    return execution_mode


def _require_pipeline_authority(authority: InstallationPipelineAuthority | None) -> None:
    """Refuse a pipeline mutation that does not carry the reserved token."""
    if not isinstance(authority, InstallationPipelineAuthority):
        msg = (
            "This registry change belongs to the installation pipeline "
            "(arch. 08 §3/§6/§7, prompt 02-05): it requires the reserved "
            "InstallationPipelineAuthority token issued by this module"
        )
        raise PluginStateMutationError(msg)


class PluginRegistry(Service):
    """Persistent inventory of the installed plugins and of their state.

    Depends on the storage layer only (CORE-003): the ``plugin_registry``
    table of ``data/core/orbit.db`` through the :class:`StorageManager`. As a
    Core component it registers on the service registry of prompt 01-02
    (name ``plugin-registry``, after ``storage``); its startup resolves the
    residual transient states left by a crash (arch. 06 §1.2).
    """

    def __init__(self, storage: StorageManager) -> None:
        super().__init__(name=_SERVICE_NAME, dependencies=("storage",))
        self._storage = storage
        self._database: sqlite3.Connection | None = None

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Start the registry: bind to the open internal database and resolve
        the residual transient states of a previous run (arch. 06 §1.2).

        The database itself is opened and migrated by the StorageManager
        (started before this component): a missing base is created by the
        migrations and a previous-schema base is migrated forward — the
        registry never creates nor alters tables itself.
        """
        self._database = self._storage.core_database.connection()
        self._resolve_residual_states()

    async def stop(self) -> None:
        """Stop the registry: release the storage-layer connection reference
        (the connection itself stays owned by the StorageManager)."""
        self._database = None

    # ------------------------------------------------------- registration ---

    def register_installed(
        self,
        *,
        plugin_id: str,
        name: str | None,
        version: str | None,
        execution_mode: str,
        folder_path: str | None,
        folder_fingerprint: str | None,
    ) -> PluginSummary:
        """Register a validated plugin in the ``Installed`` state (arch. 08 §3).

        Args:
            plugin_id: Immutable plugin identifier (MANIFEST-002).
            name: Display name from the manifest.
            version: Plugin version (SemVer string).
            execution_mode: ``in-process`` or ``subprocess`` (arch. 09).
            folder_path: Plugin folder transmitted by the pipeline (kept
                informational; never read by the registry).
            folder_fingerprint: Folder fingerprint transmitted by the
                pipeline (e.g. SHA-256, DEC-V22); never computed here.

        Returns:
            The summary of the registered plugin.

        Raises:
            PluginIdConflictError: A plugin with this ``id`` is already
                registered (MANIFEST-002, cause *identifiant en conflit*);
                the first registration is left intact.
            PluginRegistryError: On an invalid identifier or execution mode.
        """
        return self._insert(
            state=PluginState.INSTALLED,
            plugin_id=plugin_id,
            name=name,
            version=version,
            execution_mode=execution_mode,
            folder_path=folder_path,
            folder_fingerprint=folder_fingerprint,
            error_cause=None,
        )

    def register_installed_invalid(
        self,
        *,
        plugin_id: str,
        name: str | None,
        version: str | None,
        execution_mode: str,
        folder_path: str | None,
        folder_fingerprint: str | None,
        cause: InstalledInvalidCause,
    ) -> PluginSummary:
        """Register an invalid plugin in the ``InstalledInvalid`` state
        (arch. 08 §3) with the structured 02-01 validation cause.

        The identifier may be unknown when the manifest itself is unreadable;
        the pipeline then transmits a folder-derived identifier.

        Raises:
            PluginIdConflictError: A plugin with this ``id`` is already
                registered (MANIFEST-002); the first registration wins and
                the conflicting folder is the pipeline's business.
            PluginRegistryError: On an invalid identifier or execution mode.
        """
        return self._insert(
            state=PluginState.INSTALLED_INVALID,
            plugin_id=plugin_id,
            name=name,
            version=version,
            execution_mode=execution_mode,
            folder_path=folder_path,
            folder_fingerprint=folder_fingerprint,
            error_cause=PluginErrorCause.from_manifest_cause(cause),
        )

    def record_revalidated(
        self,
        plugin_id: str,
        *,
        name: str | None,
        version: str | None,
        execution_mode: str,
        folder_path: str | None,
        folder_fingerprint: str | None,
    ) -> PluginSummary:
        """Record a successful re-validation: ``InstalledInvalid`` →
        ``Installed`` (corrected folder, prompt 02-02 §5.2).

        The identity fields are refreshed (the corrected folder may carry a
        new version/fingerprint) and the error cause is cleared.

        Raises:
            PluginNotFoundError: The plugin is not registered.
            PluginRegistryError: The plugin is not in ``InstalledInvalid``.
        """
        _validate_plugin_id(plugin_id)
        _validate_execution_mode(execution_mode)
        now = _utc_now_iso()
        with self._write() as connection:
            record = self._read_record(connection, plugin_id)
            if record is None:
                msg = f"Cannot re-validate unknown plugin {plugin_id!r}"
                raise PluginNotFoundError(msg)
            if record.state is not PluginState.INSTALLED_INVALID:
                msg = (
                    f"Plugin {plugin_id!r} is {record.state.value!r}, not "
                    "'installed_invalid': re-validation applies to invalid plugins only"
                )
                raise PluginRegistryError(msg)
            connection.execute(
                f"""
                UPDATE {_REGISTRY_TABLE}
                SET state = ?, name = ?, version = ?, execution_mode = ?,
                    folder_path = ?, folder_fingerprint = ?, error_cause = NULL,
                    state_changed_at = ?, updated_at = ?
                WHERE plugin_id = ?
                """,
                (
                    PluginState.INSTALLED.value,
                    name,
                    version,
                    execution_mode,
                    folder_path,
                    folder_fingerprint,
                    now,
                    now,
                    plugin_id,
                ),
            )
        logger.info("Plugin %r re-validated: installed_invalid -> installed", plugin_id)
        updated = self._read_record(self._database, plugin_id)
        assert updated is not None  # written above, same transaction scope
        return updated.to_summary()

    def record_invalidated(
        self,
        plugin_id: str,
        *,
        authority: InstallationPipelineAuthority,
        cause: InstalledInvalidCause,
    ) -> PluginSummary:
        """Record a validation failure discovered by the pipeline on an
        already-registered plugin: ``Installed``/``Disabled`` →
        ``InstalledInvalid`` (arch. 08 §2.2/§7/§8 — e.g. a folder replaced by
        an invalid or incompatible version, or a corrupted manifest).

        This is one of the machine-documented pipeline-owned edges
        (arch. 06 §2, prompt 02-05); the mutation requires the
        :data:`PIPELINE_AUTHORITY` token.

        Raises:
            PluginStateMutationError: ``authority`` is not the reserved
                pipeline authority, or the current state is not one of
                ``Installed``/``Disabled`` (a plugin in another state is the
                LifecycleManager's business).
            PluginNotFoundError: The plugin is not registered.
        """
        _require_pipeline_authority(authority)
        _validate_plugin_id(plugin_id)
        with self._write() as connection:
            record = self._read_record(connection, plugin_id)
            if record is None:
                msg = f"Cannot invalidate unknown plugin {plugin_id!r}"
                raise PluginNotFoundError(msg)
            if record.state not in (PluginState.INSTALLED, PluginState.DISABLED):
                msg = (
                    f"Plugin {plugin_id!r} is {record.state.value!r}: the pipeline "
                    "invalidation edge applies to 'installed'/'disabled' plugins only"
                )
                raise PluginStateMutationError(msg)
            now = _utc_now_iso()
            connection.execute(
                f"""
                UPDATE {_REGISTRY_TABLE}
                SET state = ?, error_cause = ?, state_changed_at = ?, updated_at = ?
                WHERE plugin_id = ?
                """,
                (
                    PluginState.INSTALLED_INVALID.value,
                    self._encode_cause(PluginErrorCause.from_manifest_cause(cause)),
                    now,
                    now,
                    plugin_id,
                ),
            )
        logger.warning(
            "Plugin %r invalidated by the installation pipeline: %s", plugin_id, cause.message
        )
        updated = self._read_record(self._database, plugin_id)
        assert updated is not None  # written above, same transaction scope
        return updated.to_summary()

    def register_uninstalled_data(
        self,
        *,
        plugin_id: str,
        name: str | None,
        version: str | None,
        execution_mode: str,
        cause: PluginErrorCause | None = None,
        authority: InstallationPipelineAuthority | None = None,
    ) -> PluginSummary:
        """Insert the ``UninstalledData`` tombstone row of an uninstalled
        plugin (arch. 06 §1.1, DEC-V17: folder removed, data kept; written by
        prompt 02-05 — the pipeline first removed the live row with
        :meth:`unregister`).

        The row keeps the plugin administratively visible ("data retained")
        and is cleared again by a re-installation of the same identifier.

        Args:
            plugin_id: Identifier of the uninstalled plugin.
            name: Last known display name.
            version: Last known version.
            execution_mode: Last known execution mode.
            cause: Optional readable cause (e.g. folder removed while active).
            authority: Reserved pipeline authority.

        Raises:
            PluginStateMutationError: ``authority`` is not the reserved
                pipeline authority.
            PluginIdConflictError: A live row still exists for this id
                (call :meth:`unregister` first).
            PluginRegistryError: On an invalid identifier or execution mode.
        """
        _require_pipeline_authority(authority)
        return self._insert(
            state=PluginState.UNINSTALLED_DATA,
            plugin_id=plugin_id,
            name=name,
            version=version,
            execution_mode=execution_mode,
            folder_path=None,
            folder_fingerprint=None,
            error_cause=cause,
        )

    def record_refreshed(
        self,
        plugin_id: str,
        *,
        authority: InstallationPipelineAuthority,
        identity: PipelineIdentity,
    ) -> PluginSummary:
        """Refresh the identity fields of a registered plugin after an update
        by replacement (arch. 08 §7): new version/name/fingerprint, **state
        unchanged** (``Installed`` or ``Disabled`` — a replaced folder does
        not silently reactivate a disabled plugin).

        Raises:
            PluginStateMutationError: ``authority`` is not the reserved
                pipeline authority, or the current state is neither
                ``Installed`` nor ``Disabled``.
            PluginNotFoundError: The plugin is not registered.
        """
        _require_pipeline_authority(authority)
        _validate_plugin_id(plugin_id)
        _validate_execution_mode(identity.execution_mode)
        with self._write() as connection:
            record = self._read_record(connection, plugin_id)
            if record is None:
                msg = f"Cannot refresh unknown plugin {plugin_id!r}"
                raise PluginNotFoundError(msg)
            if record.state not in (PluginState.INSTALLED, PluginState.DISABLED):
                msg = (
                    f"Plugin {plugin_id!r} is {record.state.value!r}: the pipeline "
                    "identity refresh applies to 'installed'/'disabled' plugins only"
                )
                raise PluginStateMutationError(msg)
            now = _utc_now_iso()
            connection.execute(
                f"""
                UPDATE {_REGISTRY_TABLE}
                SET name = ?, version = ?, execution_mode = ?, folder_path = ?,
                    folder_fingerprint = ?, updated_at = ?
                WHERE plugin_id = ?
                """,
                (
                    identity.name,
                    identity.version,
                    identity.execution_mode,
                    identity.folder_path,
                    identity.folder_fingerprint,
                    now,
                    plugin_id,
                ),
            )
        logger.info(
            "Plugin %r identity refreshed by the installation pipeline (version %s)",
            plugin_id,
            identity.version,
        )
        updated = self._read_record(self._database, plugin_id)
        assert updated is not None  # written above, same transaction scope
        return updated.to_summary()

    # ----------------------------------------------------- state mutations ---

    def apply_state_change(
        self,
        plugin_id: str,
        target: PluginState,
        *,
        authority: LifecycleManagerAuthority,
        cause: PluginErrorCause | None = None,
    ) -> PluginSummary:
        """Apply a lifecycle state change — **reserved to the LifecycleManager**
        (CORE-002, LC-002; the LifecycleManager arrives in prompt 02-04).

        The transition legality rules are the LifecycleManager's state
        machine (prompt 02-04) and are not checked here; the registry only
        enforces its own bounds (registered plugin, target not ``Absent``)
        and persists the change, timestamped (LC-004, persistence half — the
        EventBus publication is done by prompt 02-04).

        Args:
            plugin_id: Registered plugin identifier.
            target: Target state; ``Absent`` is refused (removal from the
                registry goes through :meth:`unregister`).
            authority: The :data:`LIFECYCLE_AUTHORITY` token of this module;
                any other value is refused.
            cause: Error cause to persist with the state (``Failed``,
                ``InstalledInvalid``); when omitted, a previous cause is
                cleared — the cause is kept only until the next action.

        Returns:
            The summary of the plugin after the change.

        Raises:
            PluginStateMutationError: ``authority`` is not the reserved
                LifecycleManager authority, or ``target`` is ``Absent``.
            PluginNotFoundError: The plugin is not registered.
        """
        if not isinstance(authority, LifecycleManagerAuthority):
            msg = (
                "State mutations are reserved to the LifecycleManager "
                "(CORE-002, LC-002): the mutation API requires the reserved "
                "LifecycleManagerAuthority token issued by this module"
            )
            raise PluginStateMutationError(msg)
        _validate_plugin_id(plugin_id)
        if not isinstance(target, PluginState):  # pragma: no cover - defensive
            msg = f"Invalid target state: {target!r}"
            raise PluginStateMutationError(msg)
        if target is PluginState.ABSENT:
            msg = (
                "'absent' is not a mutable state: removing a plugin from the "
                "registry goes through unregister() (arch. 08 §6)"
            )
            raise PluginStateMutationError(msg)
        return self._apply_transition(plugin_id, target, cause)

    # ------------------------------------------------------------- queries ---

    def get(self, plugin_id: str) -> PluginRecord | None:
        """Return the full record of a registered plugin, or ``None``."""
        _validate_plugin_id(plugin_id)
        return self._read_record(self._database, plugin_id)

    def get_summary(self, plugin_id: str) -> PluginSummary | None:
        """Return the administration view of a registered plugin, or ``None``."""
        record = self.get(plugin_id)
        return record.to_summary() if record is not None else None

    def list_summaries(self) -> list[PluginSummary]:
        """Summaries of every registered plugin, sorted by identifier."""
        assert self._database is not None, "registry not started"
        rows = self._database.execute(
            f"SELECT {self._COLUMNS} FROM {_REGISTRY_TABLE} ORDER BY plugin_id"
        ).fetchall()
        return [self._row_to_record(row).to_summary() for row in rows]

    def exists(self, plugin_id: str) -> bool:
        """Whether a plugin with this identifier is registered."""
        _validate_plugin_id(plugin_id)
        assert self._database is not None, "registry not started"
        row = self._database.execute(
            f"SELECT 1 FROM {_REGISTRY_TABLE} WHERE plugin_id = ?", (plugin_id,)
        ).fetchone()
        return row is not None

    def unregister(self, plugin_id: str) -> bool:
        """Remove a plugin from the registry (uninstallation, arch. 08 §6).

        Called by the installation pipeline (prompt 02-05), which also writes
        the ``UninstalledData`` state where applicable; the plugin data space
        is kept by the StorageManager (DEC-V17).

        Returns:
            ``True`` when a row was removed, ``False`` for an unknown plugin.
        """
        _validate_plugin_id(plugin_id)
        assert self._database is not None, "registry not started"
        with self._write() as connection:
            cursor = connection.execute(
                f"DELETE FROM {_REGISTRY_TABLE} WHERE plugin_id = ?", (plugin_id,)
            )
            removed = cursor.rowcount > 0
        if removed:
            logger.info("Plugin %r removed from the registry (uninstalled)", plugin_id)
        return removed

    # ------------------------------------------------------------ internals ---

    _COLUMNS: Final[str] = (
        "plugin_id, state, name, version, execution_mode, folder_path, "
        "folder_fingerprint, error_cause, installed_at, state_changed_at"
    )

    def _insert(
        self,
        *,
        state: PluginState,
        plugin_id: str,
        name: str | None,
        version: str | None,
        execution_mode: str,
        folder_path: str | None,
        folder_fingerprint: str | None,
        error_cause: PluginErrorCause | None,
    ) -> PluginSummary:
        """Insert one registration row, enforcing the identifier unicity."""
        _validate_plugin_id(plugin_id)
        _validate_execution_mode(execution_mode)
        now = _utc_now_iso()
        with self._write() as connection:
            if (
                connection.execute(
                    f"SELECT 1 FROM {_REGISTRY_TABLE} WHERE plugin_id = ?", (plugin_id,)
                ).fetchone()
                is not None
            ):
                msg = (
                    f"Plugin id {plugin_id!r} is already registered by another "
                    "plugin (identifiant en conflit — MANIFEST-002); the first "
                    "registration is kept intact"
                )
                raise PluginIdConflictError(msg)
            connection.execute(
                f"""
                INSERT INTO {_REGISTRY_TABLE}
                    (plugin_id, state, name, version, execution_mode, folder_path,
                     folder_fingerprint, error_cause, installed_at, state_changed_at,
                     updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    plugin_id,
                    state.value,
                    name,
                    version,
                    execution_mode,
                    folder_path,
                    folder_fingerprint,
                    self._encode_cause(error_cause),
                    now,
                    now,
                    now,
                ),
            )
        logger.info("Plugin %r registered with state '%s'", plugin_id, state.value)
        record = self._read_record(self._database, plugin_id)
        assert record is not None  # inserted above, same transaction scope
        return record.to_summary()

    def _apply_transition(
        self, plugin_id: str, target: PluginState, cause: PluginErrorCause | None
    ) -> PluginSummary:
        """Persist one LifecycleManager state change, timestamped (LC-004)."""
        now = _utc_now_iso()
        with self._write() as connection:
            record = self._read_record(connection, plugin_id)
            if record is None:
                msg = f"Cannot change the state of unknown plugin {plugin_id!r}"
                raise PluginNotFoundError(msg)
            connection.execute(
                f"""
                UPDATE {_REGISTRY_TABLE}
                SET state = ?, error_cause = ?, state_changed_at = ?, updated_at = ?
                WHERE plugin_id = ?
                """,
                (target.value, self._encode_cause(cause), now, now, plugin_id),
            )
        logger.info(
            "Plugin %r state change: %s -> %s (LifecycleManager)",
            plugin_id,
            record.state.value,
            target.value,
        )
        updated = self._read_record(self._database, plugin_id)
        assert updated is not None  # written above, same transaction scope
        return updated.to_summary()

    def _resolve_residual_states(self) -> None:
        """Resolve every residual transient/``Degraded`` state left by a
        crash of a previous run (arch. 06 §1.2, prompt 02-02 §12): each one
        is moved to its documented stable state with a journalised cause —
        Orbit never starts with a plugin "being started" ghost."""
        assert self._database is not None, "registry not started"
        rows = self._database.execute(f"SELECT plugin_id, state FROM {_REGISTRY_TABLE}").fetchall()
        for plugin_id, raw_state in rows:
            try:
                state = PluginState(raw_state)
            except ValueError:
                logger.error(
                    "Plugin %r carries unknown state %r in the registry; resolving to 'installed'",
                    plugin_id,
                    raw_state,
                )
                self._apply_residual(plugin_id, PluginState.INSTALLED, raw_state)
                continue
            if state in TRANSIENT_STATES or state in RESIDUAL_TRANSIENT_RESOLUTION:
                target, reason = RESIDUAL_TRANSIENT_RESOLUTION[state]
                logger.warning("Plugin %r: %s", plugin_id, reason)
                self._apply_residual(plugin_id, target, reason)

    def _apply_residual(self, plugin_id: str, target: PluginState, reason: str) -> None:
        """Persist one startup resolution with its journalised cause."""
        cause = PluginErrorCause(
            kind="startup",
            message=reason,
            details={},
            detected_at=_utc_now_iso(),
        )
        now = _utc_now_iso()
        with self._write() as connection:
            connection.execute(
                f"""
                UPDATE {_REGISTRY_TABLE}
                SET state = ?, error_cause = ?, state_changed_at = ?, updated_at = ?
                WHERE plugin_id = ?
                """,
                (target.value, self._encode_cause(cause), now, now, plugin_id),
            )

    # ------------------------------------------------------------- helpers ---

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        """Run a write atomically on the storage-layer connection."""
        assert self._database is not None, "registry not started"
        self._database.execute("BEGIN IMMEDIATE")
        try:
            yield self._database
        except BaseException:
            self._database.execute("ROLLBACK")
            raise
        self._database.execute("COMMIT")

    def _read_record(
        self, connection: sqlite3.Connection | None, plugin_id: str
    ) -> PluginRecord | None:
        if connection is None:
            msg = "The PluginRegistry is not started"
            raise PluginRegistryError(msg)
        row = connection.execute(
            f"SELECT {self._COLUMNS} FROM {_REGISTRY_TABLE} WHERE plugin_id = ?",
            (plugin_id,),
        ).fetchone()
        return self._row_to_record(row) if row is not None else None

    @staticmethod
    def _row_to_record(row: tuple[Any, ...]) -> PluginRecord:
        (
            plugin_id,
            raw_state,
            name,
            version,
            execution_mode,
            folder_path,
            folder_fingerprint,
            raw_cause,
            installed_at,
            state_changed_at,
        ) = row
        return PluginRecord(
            plugin_id=str(plugin_id),
            state=PluginState(str(raw_state)),
            name=name if name is None else str(name),
            version=version if version is None else str(version),
            execution_mode=str(execution_mode),
            folder_path=folder_path if folder_path is None else str(folder_path),
            folder_fingerprint=(
                folder_fingerprint if folder_fingerprint is None else str(folder_fingerprint)
            ),
            error_cause=PluginRegistry._decode_cause(raw_cause),
            installed_at=installed_at if installed_at is None else str(installed_at),
            state_changed_at=(
                state_changed_at if state_changed_at is None else str(state_changed_at)
            ),
        )

    @staticmethod
    def _encode_cause(cause: PluginErrorCause | None) -> str | None:
        if cause is None:
            return None
        return json.dumps(cause.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":"))

    @staticmethod
    def _decode_cause(raw: str | bytes | None) -> PluginErrorCause | None:
        if raw is None:
            return None
        try:
            return PluginErrorCause.model_validate(json.loads(raw))
        except (ValueError, TypeError) as error:
            # A corrupted cause never blocks the registry reads; it is
            # surfaced as a readable placeholder instead of an exception.
            logger.error("Corrupted error cause in the registry: %s", error)
            return PluginErrorCause(
                kind="registry",
                message=f"Unreadable persisted error cause: {error}",
                detected_at=_utc_now_iso(),
            )
