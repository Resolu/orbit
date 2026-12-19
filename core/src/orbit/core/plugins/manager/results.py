"""Administration result and diagnostics models of the PluginManager
(prompt 02-06, arch. 03 §1 ``IPluginManager``).

``Result`` is the administration answer of the facade's transition
operations (``activate``, ``deactivate``, ``uninstall``): the facade never
decides a transition (LC-002 — it delegates to the LifecycleManager and the
installation pipeline), it **reports** the outcome with an explicit code so
the UI and the CLI can surface it without re-interpreting exceptions.

``PluginDiagnostics`` is the read-only diagnostic snapshot of one plugin
(prompt 02-06 task 3): current state, cause of the last error
(``InstalledInvalid``/``Failed``), last transition (timestamp, result),
active reversible registrations (prompt 02-04 mechanism), the plugin's last
events (bounded EventBus journal, prompt 01-03), the import side-effect
warnings (PLUGIN-CLS-005, prompt 02-03) and the partial-unload marker
(arch. 06 §3.2, prompt 02-03).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict

from orbit.core.plugins.registry.registry import PluginErrorCause
from orbit.core.plugins.registry.states import PluginState

__all__ = [
    "CapabilityMetadata",
    "EventDigest",
    "PluginConfigDeclaration",
    "PluginDiagnostics",
    "PluginManifestMetadata",
    "Result",
    "ResultCode",
    "TransitionSnapshot",
]


class ResultCode(StrEnum):
    """Explicit outcome codes of the facade's operations.

    The codes are the administration vocabulary (UI + CLI): ``ok``/``noop``
    on success and for the documented idempotence, ``refused-*`` when the
    LifecycleManager or the facade refuses the request (nothing changed),
    ``failed-*`` when a transition or a pipeline sequence ended in the
    documented stable failure state, ``timeout`` when the facade-level
    guard fired (the underlying transition may still complete — the timeout
    is reported, never swallowed silently).
    """

    #: The operation succeeded (or was already in the requested state —
    #: documented idempotence of ``deactivate`` on a ``Disabled`` plugin).
    OK = "ok"
    #: Nothing to do (e.g. uninstalling an already-uninstalled plugin whose
    #: data are kept).
    NOOP = "noop"
    #: ``uninstall(purge_data=True)`` without the explicit ``confirmed``
    #: confirmation — refused (LC-008/DATA-001).
    REFUSED_PURGE_NOT_CONFIRMED = "refused-purge-not-confirmed"
    #: LC-001: a transition is already running for this plugin (documented
    #: policy: immediate rejection, no queuing).
    REFUSED_TRANSITION_IN_PROGRESS = "refused-transition-in-progress"
    #: The requested transition is illegal from the current state (arch. 06 §2).
    REFUSED_ILLEGAL_TRANSITION = "refused-illegal-transition"
    #: An archive installation was blocked by the RT-005 dependency report
    #: (explicit, never a partial installation — CUI-505).
    REFUSED_DEPENDENCY_CONFLICT = "refused-dependency-conflict"
    #: The LifecycleManager is stopping (Core shutdown).
    REFUSED_WHILE_STOPPING = "refused-while-stopping"
    #: Unknown plugin (not registered — state ``Absent``).
    UNKNOWN_PLUGIN = "unknown-plugin"
    #: The transition failed; the plugin is in the stable ``Failed`` state
    #: with a readable cause (arch. 06 §6).
    FAILED_TRANSITION = "failed-transition"
    #: The pipeline sequence (uninstallation) failed; the registry keeps a
    #: documented state.
    FAILED_OPERATION = "failed-operation"
    #: The facade-level timeout fired (arch. 03 §1: ``activate`` async, with
    #: a timeout); the transition itself keeps running under the
    #: LifecycleManager's own timeouts (prompt 02-04).
    TIMEOUT = "timeout"


class Result(BaseModel):
    """Administration answer of one ``IPluginManager`` operation.

    Attributes:
        ok: ``True`` for ``ok``/``noop`` codes — the requested situation is
            reached; ``False`` for every refusal or failure.
        code: Explicit outcome code (see :class:`ResultCode`).
        plugin_id: Plugin the operation targeted.
        operation: Operation name (``activate``, ``deactivate``,
            ``uninstall``).
        state: Registry state after the operation (``None`` when the plugin
            was removed from the registry without a tombstone, or when the
            operation was refused before any change).
        message: Human-readable summary (cause included when relevant).
        details: Structured extras (failure cause, pipeline outcome...).
    """

    model_config = ConfigDict(frozen=True)

    ok: bool
    code: ResultCode
    plugin_id: str
    operation: str
    state: PluginState | None = None
    message: str = ""
    details: dict[str, Any] = {}


class EventDigest(BaseModel):
    """JSON-ready digest of one plugin event (diagnostics, bounded EventBus
    journal — prompt 01-03; diagnostic only, never an audit trail)."""

    model_config = ConfigDict(frozen=True)

    type: str
    timestamp: str
    producer: str
    data: dict[str, Any] = {}


class TransitionSnapshot(BaseModel):
    """Last observed transition of a plugin (diagnostics): the persisted
    ``state_changed_at`` timestamp (LC-004) and the resulting state."""

    model_config = ConfigDict(frozen=True)

    at: str | None = None
    state: PluginState
    ok: bool
    cause: str | None = None


class PluginDiagnostics(BaseModel):
    """Read-only diagnostic snapshot of one plugin (prompt 02-06 task 3).

    Attributes:
        plugin_id: Immutable plugin identifier.
        state: Current registry state.
        transition_in_progress: Whether a lifecycle transition is running
            (LC-001/LC-009 information).
        last_transition: Timestamp + resulting state of the last transition
            observed in the registry (``ok=False`` on ``Failed``).
        error_cause: Structured cause of the last error
            (``InstalledInvalid``/``Failed``, or a startup-resolved residual
            state); ``None`` when the state carries none.
        active_registrations: Keys of the reversible registrations currently
            held by the plugin's active activation (prompt 02-04 mechanism);
            empty when the plugin is not active.
        recent_events: The plugin's last events (bounded EventBus journal,
            oldest first; diagnostic only).
        load_warnings: PLUGIN-CLS-005 side-effect warnings observed at the
            last import (prompt 02-03; diagnostic, never a refusal).
        partial_unload: Whether the last unload left residual references
            (arch. 06 §3.2 marker — restart Orbit or use the subprocess
            mode, prompt 03-05).
        partial_unload_message: Readable incident/recommendation when
            ``partial_unload`` is ``True``.
    """

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    state: PluginState
    transition_in_progress: bool = False
    last_transition: TransitionSnapshot
    error_cause: PluginErrorCause | None = None
    active_registrations: tuple[str, ...] = ()
    recent_events: tuple[EventDigest, ...] = ()
    load_warnings: tuple[str, ...] = ()
    partial_unload: bool = False
    partial_unload_message: str | None = None


class CapabilityMetadata(BaseModel):
    """One declared capability of a plugin manifest (projection, 04-06)."""

    model_config = ConfigDict(frozen=True)

    kind: str
    name: str
    description: str | None = None


class PluginConfigDeclaration(BaseModel):
    """Configuration declaration of one plugin's manifest (prompt 15-10).

    ``schema`` is the parsed JSON Schema (``config.schema``) and
    ``defaults`` the manifest defaults (``config.defaults``); both are empty
    when the manifest declares nothing or cannot be read.
    """

    model_config = ConfigDict(frozen=True)

    json_schema: dict[str, Any] | None = None
    defaults: dict[str, Any] = {}


class PluginManifestMetadata(BaseModel):
    """Read-only projection of the manifest metadata of one plugin (prompt
    04-06 — the missing diagnostics fields of the 04-04 contract, CUI-507:
    the overview answers "what does this plugin expose?" and the "À propos"
    side panel shows author, licence, homepage, mode and version
    constraints).

    The projection is built by the facade from the plugin folder's manifest
    (read-only, never written); it is ``None`` when the manifest cannot be
    read at all (e.g. a syntax-level ``InstalledInvalid``).
    """

    model_config = ConfigDict(frozen=True)

    description: str | None = None
    author: str | None = None
    license: str | None = None
    homepage: str | None = None
    execution_mode: str | None = None
    orbit_min: str | None = None
    orbit_max: str | None = None
    sdk_min: str | None = None
    capabilities: tuple[CapabilityMetadata, ...] = ()
    recommended_permissions: tuple[str, ...] = ()
    recommended_tools: tuple[str, ...] = ()
    config_schema_path: str | None = None
