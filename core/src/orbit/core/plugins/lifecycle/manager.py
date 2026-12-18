"""LifecycleManager — the plugin state machine in action (prompt 02-04,
arch. 03 §1 ``ILifecycle``, arch. 06 §3).

The LifecycleManager is the **only** component that executes lifecycle
transitions and mutates plugin states (LC-002, CORE-002): it persists every
change through the PluginRegistry's LifecycleManager-reserved mutation API
(prompt 02-02) and publishes every change on the EventBus as
``plugin.<id>.state.changed`` (LC-004, payload: old state, new state, optional
cause). It orchestrates generic callbacks (``on_initialize``, ``on_start``,
``on_stop``, ``on_pause``, ``on_resume``) and never knows the business
content of the plugins (arch. 03 §1).

Sequences implemented (arch. 06 §3.3/§3.4, §3.1):

- **Activate**: Load (via the PluginLoader, prompt 02-03) → plugin context
  (the ``orbit.sdk.PluginContext`` contract, prompt 03-01, providers wired
  by the SdkContextFactory) → ``on_initialize`` with timeout →
  MANIFEST-001 reconciliation of the
  declared capabilities against the effective registrations →
  ``on_start`` with timeout → ``Active`` + ``plugin.started``. Any failure
  at any point triggers the **Core-side compensation** (undo of the
  registrations, context invalidation, code unload — never a plugin hook,
  arch. 06 §6) then the stable ``Failed`` state with a readable cause: a
  plugin is never "half active".
- **Stop**: ``plugin.stopping`` → withdrawal of the registrations **before**
  ``on_stop`` (LC-006) → ``on_stop`` with timeout (timeout or exception →
  forced stop: incident journalised, ``graceful: false``) → context
  invalidation (Destroy: every later SDK-style operation raises
  :class:`PluginUnloadedError`) → Unload (prompt 02-03) → ``Installed``, or
  ``Failed`` when the stop failed (arch. 06 §2/§6), or ``Disabled`` for a
  deactivation.
- **Pause / Resume**, **reset** (``Failed`` → ``Installed``), **force
  disable** (``Failed`` → ``Disabled``), **unload** of a residual instance.

Concurrency policy (LC-001, documented choice — see the prompt report): a
transition requested while another one is running for the same plugin is
**rejected immediately** with :class:`TransitionInProgressError` (no
queuing): transitions are bounded by timeouts (up to ~2 min in the worst
case), and a silently queued administrative action would be more surprising
than an explicit rejection the caller can retry. Per-plugin transitions run
as independent tasks so the rejection is observable from any coroutine.

Shutdown behaviour (prompt 02-04 §12): :meth:`LifecycleManager.stop` refuses
new transitions and **waits for the in-flight transitions to complete or
compensate** before returning — the Core never stops with a transition
underway, so the registry is never stopped behind a mutating manager.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final

from orbit.core.config.manager import ConfigurationManager
from orbit.core.events.bus import EventBus
from orbit.core.manifest.model import PluginManifest
from orbit.core.plugins.lifecycle.machine import IllegalTransitionError, assert_transition
from orbit.core.plugins.lifecycle.registrations import ActivationLedger
from orbit.core.plugins.lifecycle.timeouts import LifecycleTimeouts, TimeoutPolicy
from orbit.core.plugins.loader.folder import PluginFolder, RawFolderState
from orbit.core.plugins.loader.loader import PluginLoader
from orbit.core.plugins.registry.registry import (
    LIFECYCLE_AUTHORITY,
    PluginErrorCause,
    PluginNotFoundError,
    PluginRegistry,
)
from orbit.core.plugins.registry.states import PluginState
from orbit.core.runtime.manager import RuntimeManager
from orbit.core.runtime.model import PluginIdentity, ProcessExit, SubprocessHandle
from orbit.core.sdkhost.factory import SdkContextFactory
from orbit.core.security.identity import IdentityClaim, IdentityTokenRegistry
from orbit.core.services import Service, ServiceState
from orbit.core.storage.manager import StorageManager
from orbit.sdk._host import SdkProviders
from orbit.sdk.context import PluginContext as SdkPluginContext

__all__ = [
    "IllegalTransitionError",
    "IllegalTransitionRefused",
    "LifecycleError",
    "LifecycleManager",
    "LifecycleReconciliationGap",
    "LifecycleTransitionFailed",
    "PluginLifecycleContext",
    "PluginUnloadedError",
    "TransitionHandle",
    "TransitionInProgressError",
    "TransitionRefusedWhileStopping",
]

logger = logging.getLogger("orbit.core.plugins.lifecycle")

_SERVICE_NAME: Final[str] = "lifecycle-manager"

#: Failure-cause kinds recorded in a :class:`PluginErrorCause` ``details``
#: (``kind="lifecycle"``): timeout, hook exception, MANIFEST-001 gap, and a
#: missing folder reference.
_KIND_TIMEOUT: Final[str] = "timeout"
_KIND_HOOK: Final[str] = "hook-exception"
_KIND_MANIFEST_GAP: Final[str] = "manifest-reconciliation"
_KIND_FOLDER_MISSING: Final[str] = "folder-missing"
_KIND_PROCESS: Final[str] = "process-exit"


# --- Errors -------------------------------------------------------------------


class LifecycleError(RuntimeError):
    """Base class of the LifecycleManager errors."""


class TransitionInProgressError(LifecycleError):
    """A transition was requested while another one is running for the same
    plugin (LC-001; documented policy: immediate rejection, no queuing)."""

    def __init__(self, plugin_id: str, target: PluginState) -> None:
        super().__init__(
            f"A transition is already in progress for plugin {plugin_id!r} "
            f"(LC-001): the request {target.value!r} is rejected — retry later"
        )
        self.plugin_id = plugin_id
        self.target = target


class TransitionRefusedWhileStopping(LifecycleError):
    """A transition was requested while the LifecycleManager is stopping (the
    Core shutdown waits for the in-flight transitions, prompt 02-04 §12)."""


class LifecycleTransitionFailed(LifecycleError):
    """A transition failed; the plugin is in a documented stable state
    (``Failed`` or compensated previous state) and the readable cause is
    carried by :attr:`failure_cause`."""

    def __init__(self, plugin_id: str, cause: PluginErrorCause) -> None:
        super().__init__(f"Lifecycle transition failed for plugin {plugin_id!r}: {cause.message}")
        self.plugin_id = plugin_id
        self.failure_cause = cause


class LifecycleReconciliationGap(LifecycleError):
    """MANIFEST-001 gap: a declared capability was not registered during
    Initialize (blocking gap, arch. 05 §3)."""


class IllegalTransitionRefused(LifecycleError):
    """A transition target outside the LifecycleManager's operations was
    requested (transient or pipeline-owned target)."""


class PluginUnloadedError(LifecycleError):
    """A plugin-context operation was attempted after the context was
    invalidated by the Destroy step (arch. 06 §3.1: every later SDK-style
    operation fails with ``PluginUnloaded``)."""


# --- Plugin context (the orbit.sdk contract, prompt 03-01, ARCH-002) ---------


class PluginLifecycleContext(SdkPluginContext):
    """The context handed to the lifecycle hooks: the public
    :class:`orbit.sdk.PluginContext` contract (prompt 03-01) plus the
    Core-side generic reversible-registration mechanism (prompt 02-04
    task 5).

    The identity (``plugin_id``, ``plugin_version``, ``instance_id``,
    ``sdk_version``) and the six v1 services (``logger``, ``config``,
    ``storage``, ``resources``, ``events``, ``lifecycle``) come from the SDK
    contract; the service providers are assembled by the
    :class:`~orbit.core.sdkhost.factory.SdkContextFactory` when one is wired
    (otherwise the services raise ``CapabilityUnavailable``). The
    ``register``/``registrations`` methods are the plugin-facing end of the
    generic reversible-registration mechanism — Core-side bookkeeping, kept
    here (and not in the SDK) because it manipulates the activation ledger.

    The context is **created at Initialize** and **invalidated at Destroy**
    (SDK-002, arch. 06 §3.1): afterwards every SDK service call raises
    :class:`orbit.sdk.PluginUnloadedError` and no further registration is
    possible. A hook whose timeout fired but whose thread still runs cannot
    leak a late registration (closed ledger or invalidated context).
    """

    __slots__ = ("_ledger",)

    def __init__(
        self,
        ledger: ActivationLedger,
        *,
        plugin_id: str,
        version: str,
        providers: SdkProviders | None = None,
        instance_id: str | None = None,
    ) -> None:
        super().__init__(
            plugin_id=plugin_id,
            plugin_version=version,
            instance_id=instance_id or uuid.uuid4().hex,
            providers=providers if providers is not None else SdkProviders(),
            registration_recorder=self.register,
        )
        self._ledger = ledger

    @property
    def version(self) -> str:
        """Plugin version (SemVer string) — the phase-02 name of the
        ``plugin_version`` identity field (kept for compatibility)."""
        return self.plugin_version

    # --- generic reversible registration (prompt 02-04 task 5) ---------------

    def register(self, key: str, undo: Any) -> None:
        """Record one reversible registration in this activation's ledger.

        This is the plugin-facing end of the generic mechanism (prompt 02-04
        task 5); the registries of the later phases (views 03-02, tools
        06-01, routes 07-01, capabilities 05-01) will call it on the plugin's
        behalf during Initialize. The ``undo`` callback is Core-side code:
        the compensation runs it, never a plugin hook (arch. 06 §6).

        Raises:
            PluginUnloadedError: The context was invalidated (Destroy).
            LedgerClosedError: The ledger is closed (late registration after
                a compensation started) — the late registration fails
                cleanly instead of leaking.
            DuplicateRegistrationError: ``key`` is already registered.
            ActivationLedgerError: Invalid key or undo callback.
        """
        if self._state.invalidated:
            msg = (
                f"The plugin context of {self.plugin_id!r} is invalidated "
                "(PluginUnloaded): no further registration is possible"
            )
            raise PluginUnloadedError(msg)
        self._ledger.register(key, undo)

    def registrations(self) -> tuple[str, ...]:
        """The registration keys currently visible in this activation.

        Used by hooks (and tests) to observe the LC-006 withdrawal: during a
        stop, the registrations are gone **before** ``on_stop`` runs.
        """
        if self._state.invalidated:
            msg = (
                f"The plugin context of {self.plugin_id!r} is invalidated "
                "(PluginUnloaded): no registration is visible anymore"
            )
            raise PluginUnloadedError(msg)
        return self._ledger.keys()

    # --- internals (LifecycleManager only) -----------------------------------

    def _invalidate(self) -> None:
        """Destroy step: every further context/SDK operation fails
        (arch. 06 §3.1, SDK-002)."""
        self._state.invalidate()


# --- Transition handle ----------------------------------------------------------


@dataclass(frozen=True)
class TransitionHandle:
    """Handle of a running lifecycle transition (arch. 03 §3 pseudo-code).

    Attributes:
        plugin_id: The plugin concerned.
        target: The requested target state.
        task: The asyncio task running the transition (LC-001: exactly one
            per plugin at any time).
    """

    plugin_id: str
    target: PluginState
    task: asyncio.Task[PluginState]

    @property
    def done(self) -> bool:
        """Whether the transition task finished."""
        return self.task.done()

    async def result(self) -> PluginState:
        """Await the transition and return the reached state.

        Raises:
            LifecycleTransitionFailed: The transition failed; the plugin is
                in a documented stable state with a readable cause.
        """
        return await self.task


# --- Operations of the LifecycleManager ------------------------------------------


@dataclass(frozen=True)
class _Operation:
    """One lifecycle operation: the coroutine method to run, the (current
    state → first transient state) entry edges it accepts, and its keyword
    arguments. Entry validation happens at request time — a refused request
    never mutates any state (LC-003)."""

    method_name: str
    entry_edges: dict[PluginState, PluginState]
    kwargs: dict[str, Any] = field(default_factory=dict)


def _operations() -> dict[PluginState, _Operation]:
    """The operation table, keyed by target state."""
    return {
        PluginState.ACTIVE: _Operation(
            "_activate",
            {PluginState.INSTALLED: PluginState.LOADING, PluginState.DISABLED: PluginState.LOADING},
        ),
        PluginState.PAUSED: _Operation("_pause", {PluginState.ACTIVE: PluginState.PAUSING}),
        PluginState.INSTALLED: _Operation(
            "_stop",
            {PluginState.ACTIVE: PluginState.STOPPING, PluginState.PAUSED: PluginState.STOPPING},
            {"deactivate": False},
        ),
        PluginState.DISABLED: _Operation(
            "_stop",
            {PluginState.ACTIVE: PluginState.STOPPING, PluginState.PAUSED: PluginState.STOPPING},
            {"deactivate": True},
        ),
    }


#: Additional (current state, target) entries handled by dedicated methods.
_SPECIAL_OPERATIONS: Final[dict[tuple[PluginState, PluginState], _Operation]] = {
    (PluginState.PAUSED, PluginState.ACTIVE): _Operation(
        "_resume", {PluginState.PAUSED: PluginState.RESUMING}
    ),
    (PluginState.FAILED, PluginState.INSTALLED): _Operation(
        "_reset", {PluginState.FAILED: PluginState.INSTALLED}
    ),
    (PluginState.INSTALLED, PluginState.INSTALLED): _Operation(
        "_unload", {PluginState.INSTALLED: PluginState.UNLOADING}
    ),
    (PluginState.FAILED, PluginState.DISABLED): _Operation(
        "_force_disable", {PluginState.FAILED: PluginState.DISABLED}
    ),
    (PluginState.INSTALLED, PluginState.DISABLED): _Operation(
        "_disable_installed", {PluginState.INSTALLED: PluginState.DISABLED}
    ),
}


# --- Manager ----------------------------------------------------------------------


class LifecycleManager(Service):
    """Machine à états des plugins : transitions, timeouts, compensation.

    As a Core component it registers on the service registry of prompt 01-02
    (name ``lifecycle-manager``) after ``plugin-registry``, ``plugin-loader``
    and ``event_bus``. The bootstrap wiring itself arrives with the
    installation pipeline (prompt 02-05) / the PluginManager (02-06).
    """

    def __init__(
        self,
        registry: PluginRegistry,
        loader: PluginLoader,
        event_bus: EventBus,
        *,
        timeout_policy: TimeoutPolicy | None = None,
        configuration: ConfigurationManager | None = None,
        context_factory: SdkContextFactory | None = None,
        runtime_manager: RuntimeManager | None = None,
        storage: StorageManager | None = None,
        mcp_consumption: Any = None,
        identity_registry: IdentityTokenRegistry | None = None,
    ) -> None:
        """Wire the manager.

        Args:
            registry: The PluginRegistry (prompt 02-02) — states are
                persisted through its LifecycleManager-reserved API only.
            loader: The PluginLoader (prompt 02-03) — Load/Unload mechanics.
            event_bus: The EventBus (prompt 01-03) — ``plugin.*`` events.
            timeout_policy: Optional programmatic timeouts (defaults: arch.
                06 §4 reference table).
            configuration: Optional ConfigurationManager (prompt 01-04);
                when wired, the global ``[plugins] stop_timeout_seconds`` and
                the per-plugin reserved override keys refine the timeouts.
            context_factory: Optional SdkContextFactory (prompt 03-01) —
                assembles the ``orbit.sdk`` service providers of each
                activation (ARCH-002). When ``None``, the hooks receive a
                context whose services raise ``CapabilityUnavailable`` (the
                identity and the registration mechanism stay functional).
            runtime_manager: Optional Core RuntimeManager (prompt 03-05).
                When wired, a manifest declaring ``runtime.mode: subprocess``
                drives the same transitions over ``orbit.ipc/1`` instead of
                in-process hooks (RT-001). Without it, a subprocess manifest
                is refused with an explicit cause.
            storage: Optional StorageManager used to derive the durable
                ``data_dir`` handed to a subprocess Host Agent.
            mcp_consumption: Optional McpConsumptionManager (prompt 08-02):
                its external server sessions are terminated at Stop, even
                when the plugin never closed them itself (LC-006).
            identity_registry: Optional per-activation identity token
                registry (prompt 11-01, DEC-P08). A private one is created
                when omitted; the bootstrap shares a single instance so the
                IPC layer and the lifecycle verify the same claims.
        """
        super().__init__(
            name=_SERVICE_NAME,
            dependencies=("plugin-registry", "plugin-loader", "event_bus"),
        )
        self._registry = registry
        self._loader = loader
        self._event_bus = event_bus
        self._timeout_policy = timeout_policy if timeout_policy is not None else TimeoutPolicy()
        self._configuration = configuration
        self._context_factory = context_factory
        self._runtime_manager = runtime_manager
        self._storage = storage
        self._mcp_consumption = mcp_consumption
        # Prompt 11-01 (DEC-P08): one identity claim per activation. The
        # token never reaches the SDK context; a subprocess receives it
        # only through the authenticated IPC channel (arch. 09 §4.1).
        self._identity_registry = (
            identity_registry if identity_registry is not None else IdentityTokenRegistry()
        )
        self._producer = event_bus.create_producer("lifecycle-manager")
        self._transitions: dict[str, TransitionHandle] = {}
        self._ledgers: dict[str, ActivationLedger] = {}
        self._contexts: dict[str, PluginLifecycleContext] = {}
        self._satellites: dict[str, SubprocessHandle] = {}
        self._stopping = False

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Start the manager (transitions are explicit requests)."""
        self._stopping = False

    async def stop(self) -> None:
        """Stop the manager: new transitions are refused and the in-flight
        transitions are **awaited until they complete or compensate**
        (prompt 02-04 §12: the Core never stops with a transition underway)."""
        self._stopping = True
        in_flight = [handle.task for handle in list(self._transitions.values())]
        if in_flight:
            logger.info(
                "Lifecycle manager stopping: waiting for %d in-flight transition(s)",
                len(in_flight),
            )
            await asyncio.gather(*in_flight, return_exceptions=True)
        if self._runtime_manager is not None:
            for plugin_id, handle in list(self._satellites.items()):
                try:
                    await self._runtime_manager.terminate(
                        handle, grace=self._timeouts_for(plugin_id).stop
                    )
                except Exception:  # pragma: no cover - shutdown backstop
                    logger.exception("Residual satellite of %r could not be stopped", plugin_id)
                self._satellites.pop(plugin_id, None)
        logger.info("Lifecycle manager stopped")

    # ------------------------------------------------------- public API -----

    def request_transition(self, plugin_id: str, target: PluginState) -> TransitionHandle:
        """Request a lifecycle transition (arch. 03 §3 ``ILifecycle``).

        This is the single entry point of the plugin state machine (LC-002):
        every operation — activate, stop, deactivate, pause, resume, reset,
        unload — goes through here. The request is validated synchronously
        (LC-001) and executed as an independent task.

        Args:
            plugin_id: Registered plugin identifier.
            target: Target state among ``Active`` (activate, or resume from
                ``Paused``), ``Installed`` (stop from ``Active``/``Paused``,
                reset from ``Failed``, unload of a residual instance),
                ``Disabled`` (deactivate, or force-disable from ``Failed``)
                and ``Paused`` (pause). Transient targets and pipeline-owned
                targets (``Absent``, ``InstalledInvalid``,
                ``UninstalledData``) are refused.

        Returns:
            The transition handle (await ``.result()`` for the reached state).

        Raises:
            TransitionInProgressError: LC-001 — a transition is already
                running for this plugin (documented policy: immediate
                rejection, no queuing).
            TransitionRefusedWhileStopping: The manager is stopping.
            IllegalTransitionRefused: The target is not a LifecycleManager
                operation (transient or pipeline-owned).
            PluginNotFoundError: The plugin is not registered.
        """
        if self._stopping or self._state is ServiceState.STOPPING:
            msg = (
                f"Transition {target.value!r} refused for plugin {plugin_id!r}: "
                "the LifecycleManager is stopping (Core shutdown)"
            )
            raise TransitionRefusedWhileStopping(msg)
        if plugin_id in self._transitions:
            raise TransitionInProgressError(plugin_id, target)
        record = self._registry.get(plugin_id)
        if record is None:
            raise PluginNotFoundError(f"Unknown plugin {plugin_id!r}: it is not registered")
        operation = _SPECIAL_OPERATIONS.get((record.state, target))
        if operation is None:
            operation = _operations().get(target)
        if operation is None:
            msg = (
                f"Transition to {target.value!r} is not a LifecycleManager operation "
                "(transient or pipeline-owned target): refused"
            )
            raise IllegalTransitionRefused(msg)
        if record.state not in operation.entry_edges:
            # Off-diagram request (e.g. activate an Active plugin, activate an
            # InstalledInvalid one): refused at the request — the state is
            # never mutated by a refused request (LC-003).
            raise IllegalTransitionError(record.state, target)
        first = operation.entry_edges[record.state]
        assert_transition(record.state, first)
        method = getattr(self, operation.method_name)
        coroutine = method(plugin_id, **operation.kwargs)
        return self._spawn(plugin_id, target, coroutine)

    def is_transition_in_progress(self, plugin_id: str) -> bool:
        """LC-009 information: whether a transition is running for the plugin
        (the installation watcher of prompt 02-05 defers folder changes while
        this is true)."""
        return plugin_id in self._transitions

    def active_registrations(self, plugin_id: str) -> tuple[str, ...]:
        """Read-only view of the reversible registrations currently held by
        the plugin's active activation ledger (the generic mechanism of
        prompt 02-04 task 5).

        Branch point for the PluginManager's diagnostics (prompt 02-06, task
        3): a pure accessor over :attr:`_ledgers` — no mutation, no
        transition logic (LC-002 stays here). Empty while no activation is
        in progress or active; the registrations are withdrawn before
        ``on_stop`` (LC-006), so a stopping plugin already reports none.
        """
        ledger = self._ledgers.get(plugin_id)
        if ledger is None:
            return ()
        return ledger.keys()

    def transition_in_progress_ids(self) -> tuple[str, ...]:
        """Identifiers of every plugin with a transition in progress."""
        return tuple(sorted(self._transitions))

    def health_inventory_snapshot(self, plugin_id: str) -> dict[str, Any] | None:
        """Read-only activation inventory of one plugin (prompt 10-01).

        Returns the SDK inventory snapshot (inventoried tasks/threads and the
        last voluntary ``set_health`` report, arch. 07 §4) of the plugin's
        current activation, or ``None`` when it has no context (not active).
        Pure accessor: it mutates nothing and never drives a transition
        (LC-002 stays here).
        """
        context = self._contexts.get(plugin_id)
        if context is None:
            return None
        try:
            snapshot: dict[str, Any] = context.lifecycle.inventory_snapshot()
        except Exception:  # pragma: no cover - invalidated context race
            return None
        return snapshot

    # ------------------------------------------------------ transitions -----

    def _spawn(self, plugin_id: str, target: PluginState, coroutine: Any) -> TransitionHandle:
        """Run one validated transition as a tracked task (LC-001)."""
        task = asyncio.create_task(coroutine, name=f"orbit-lifecycle-{plugin_id}-{target.value}")
        handle = TransitionHandle(plugin_id=plugin_id, target=target, task=task)

        def _forget(_task: asyncio.Task[PluginState]) -> None:
            self._transitions.pop(plugin_id, None)

        task.add_done_callback(_forget)
        self._transitions[plugin_id] = handle
        return handle

    async def _activate(self, plugin_id: str) -> PluginState:
        """Activate sequence: Load → Initialize (+ MANIFEST-001) → Start
        (arch. 06 §3.3). Any failure: Core compensation then ``Failed``."""
        timeouts = self._timeouts_for(plugin_id)
        ledger = ActivationLedger()
        self._ledgers[plugin_id] = ledger
        context: PluginLifecycleContext | None = None
        loaded: Any = None
        # Prompt 11-01 (DEC-P08): the instance identity and its token are
        # emitted at activation, before any plugin code runs. The same
        # instance_id reaches the in-process SDK context and, in
        # subprocess, the Host Agent initialize parameters.
        claim = self._identity_registry.issue(plugin_id)
        try:
            record = self._require_record(plugin_id)
            self._apply_state(plugin_id, PluginState.LOADING)

            manifest, folder = self._resolve_manifest(record)
            if manifest.runtime.mode == "subprocess":
                await self._activate_subprocess(
                    plugin_id, manifest, folder, ledger, timeouts, claim
                )
                return PluginState.ACTIVE
            loaded = self._loader.load(manifest, folder)
            # Prompt 03-01: the hooks receive the orbit.sdk.PluginContext
            # contract; the providers are assembled Core-side (ARCH-002).
            providers = (
                self._context_factory.create_providers(
                    plugin_id=plugin_id, manifest=manifest, folder=folder
                )
                if self._context_factory is not None
                else None
            )
            context = PluginLifecycleContext(
                ledger,
                plugin_id=plugin_id,
                version=loaded.version,
                providers=providers,
                instance_id=claim.instance_id,
            )
            self._contexts[plugin_id] = context

            await self._run_hook(
                plugin_id, loaded.instance, "on_initialize", context, timeouts.initialize
            )
            # CUI-1501: the SDK registration window closes exactly at the
            # Initialize/Start boundary.  The reconciliation runs after the
            # boundary so a late callback cannot make the manifest appear
            # coherent.
            context._end_initialize()
            self._reconcile_declared_capabilities(manifest, ledger)
            if self._context_factory is not None:
                # Prompt 06-01: surface the registered-but-undeclared tools
                # (the declared-but-unregistered half is already blocking
                # through the generic MANIFEST-001 rule above).
                self._context_factory.reconcile_tools(plugin_id, manifest)
                # Prompt 07-01: the version-aware api reconciliation — a
                # declared major never registered is blocking, a registered
                # major without declaration is signalled.
                self._context_factory.reconcile_apis(plugin_id, manifest)
                # Prompt 08-01: same MANIFEST-001 bookkeeping for the MCP
                # entries (declared-but-unregistered is blocking,
                # registered-but-undeclared is signalled).
                self._context_factory.reconcile_mcp(plugin_id, manifest)
            if manifest.ui is not None and manifest.ui.navigation:
                if self._context_factory is None or self._context_factory.ui_bridge is None:
                    raise LifecycleReconciliationGap(
                        "MANIFEST-001 reconciliation failed: plugin declares UI views but "
                        "the Core UiBridge is not wired"
                    )
                self._context_factory.reconcile_ui(plugin_id)

            assert_transition(PluginState.LOADING, PluginState.STARTING)
            self._apply_state(plugin_id, PluginState.STARTING)
            await self._run_hook(plugin_id, loaded.instance, "on_start", context, timeouts.start)
            self._apply_state(plugin_id, PluginState.ACTIVE)
            self._publish(f"plugin.{plugin_id}.started", {"plugin_id": plugin_id})
            if self._context_factory is not None:
                # Prompt 06-01: the manifest ``recommends.tools`` become
                # activation suggestions (no grant — PERM-002/CUI-506).
                self._context_factory.announce_tool_recommendations(plugin_id, manifest)
            logger.info("Plugin %r activated (Load → Initialize → Start)", plugin_id)
            return PluginState.ACTIVE
        except Exception as error:
            # The failed activation leaves no valid identity behind.
            self._identity_registry.revoke(plugin_id, instance_id=claim.instance_id)
            cause = self._failure_cause(plugin_id, "activate", error)
            await self._compensate(plugin_id, loaded, context, ledger)
            self._apply_state(plugin_id, PluginState.FAILED, cause=cause)
            raise LifecycleTransitionFailed(plugin_id, cause) from error

    async def _activate_subprocess(
        self,
        plugin_id: str,
        manifest: PluginManifest,
        folder: Path,
        ledger: ActivationLedger,
        timeouts: LifecycleTimeouts,
        claim: IdentityClaim,
    ) -> None:
        """Activate in subprocess mode: identical transitions, IPC transport.

        The Core keeps its own activation ledger (MANIFEST-001, LC-006) and
        only the transport differs: Initialize/Start are sent to the Host
        Agent over ``orbit.ipc/1``; no plugin code is imported in the Core.
        """
        if self._runtime_manager is None:
            msg = (
                f"Plugin {plugin_id!r} declares runtime.mode 'subprocess' but no "
                "RuntimeManager is wired: activate refused (RT-001)"
            )
            raise LifecycleTransitionFailed(
                plugin_id,
                PluginErrorCause.for_failure(
                    msg, details={"operation": "activate", "kind": _KIND_PROCESS}
                ),
            )
        data_dir = (
            self._storage.provision(plugin_id).root
            if self._storage is not None
            else folder / ".orbit" / "data"
        )
        # Prompt 11-01: the instance id and the identity token come from
        # the registry (the same claim as in-process). The token is handed
        # to the Host Agent CLI/environment and verified on every IPC
        # message (arch. 09 §4.1); it never reaches the SDK context.
        instance_id = claim.instance_id
        identity = PluginIdentity(
            plugin_id=plugin_id,
            instance_id=instance_id,
            token=claim.token,
            session=uuid.uuid4().hex,
            plugin_dir=folder,
            manifest_path=folder / "orbit.plugin.yaml",
        )
        handle = await self._runtime_manager.spawn(manifest, data_dir, identity)
        handle.registration_observer = lambda params: self._record_subprocess_registration(
            ledger, params
        )
        handle.exit_observer = lambda exit_info: self._on_unexpected_exit(plugin_id, exit_info)
        self._satellites[plugin_id] = handle
        await self._ipc_call(
            handle,
            "lifecycle/initialize",
            {
                "plugin_id": plugin_id,
                "plugin_version": str(manifest.version),
                "instance_id": instance_id,
                "manifest": str(identity.effective_manifest),
                "data_dir": str(data_dir),
                "sdk_min": str(manifest.sdk_min),
            },
            timeouts.initialize,
        )
        # CUI-1501: the registration window ends at the Initialize/Start
        # boundary, exactly as in-process (the Host Agent ends its own window).
        self._reconcile_declared_capabilities(manifest, ledger)
        if self._context_factory is not None:
            # Prompt 06-01: same tool reconciliation as in-process (an
            # IPC-exposed tool is refused in v1, so this mostly covers the
            # declared/undeclared bookkeeping of the manifest).
            self._context_factory.reconcile_tools(plugin_id, manifest)
            # Prompt 07-01: same version-aware api reconciliation as
            # in-process — the IPC-registered routes land in the same
            # Core dispatch table (API-IPC-001).
            self._context_factory.reconcile_apis(plugin_id, manifest)
            # Prompt 08-01: same MCP reconciliation as in-process.
            self._context_factory.reconcile_mcp(plugin_id, manifest)
        if manifest.ui is not None and manifest.ui.navigation:
            if self._context_factory is None or self._context_factory.ui_bridge is None:
                raise LifecycleReconciliationGap(
                    "MANIFEST-001 reconciliation failed: plugin declares UI views but "
                    "the Core UiBridge is not wired"
                )
            self._context_factory.reconcile_ui(plugin_id)
        assert_transition(PluginState.LOADING, PluginState.STARTING)
        self._apply_state(plugin_id, PluginState.STARTING)
        await self._ipc_call(
            handle,
            "lifecycle/start",
            {"timeout_ms": max(1, int(timeouts.start * 1000))},
            timeouts.start,
        )
        self._apply_state(plugin_id, PluginState.ACTIVE)
        self._publish(f"plugin.{plugin_id}.started", {"plugin_id": plugin_id})
        if self._context_factory is not None:
            # Prompt 06-01: recommends.tools → activation suggestions, the
            # decision screen of 06-03 consumes them (PERM-002: no grant).
            self._context_factory.announce_tool_recommendations(plugin_id, manifest)
        logger.info("Plugin %r activated in subprocess mode (IPC lifecycle)", plugin_id)

    @staticmethod
    def _record_subprocess_registration(
        ledger: ActivationLedger, params: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Record/withdraw an IPC-relayed registration in the Core ledger."""
        registration_id = str(params["registration_id"])
        if params.get("removed"):
            return {"removed": True}
        ledger.register(registration_id, lambda: None)
        return {"id": registration_id}

    async def _ipc_call(
        self, handle: SubprocessHandle, method: str, params: dict[str, Any], timeout: float
    ) -> Any:
        """Run one bounded Core→Host request off the asyncio loop."""
        return await asyncio.wait_for(
            asyncio.to_thread(
                handle.request, method, params, timeout_ms=max(1, int(timeout * 1000))
            ),
            timeout=timeout + 1.0,
        )

    def _on_unexpected_exit(self, plugin_id: str, exit_info: ProcessExit) -> None:
        """Stable incident transition after an abrupt satellite exit (LC-003)."""
        record = self._registry.get(plugin_id)
        if record is None:
            return
        if plugin_id in self._transitions:
            # The transition that owns this plugin records its own documented
            # failure (arch. 06 §6): applying FAILED here too would be an
            # illegal FAILED → FAILED edge. The incident event is still
            # published by the RuntimeManager.
            self._satellites.pop(plugin_id, None)
            return
        state = record.state
        transient = {
            PluginState.LOADING,
            PluginState.STARTING,
            PluginState.PAUSING,
            PluginState.RESUMING,
        }
        if state not in transient and state not in {PluginState.ACTIVE, PluginState.PAUSED}:
            return
        try:
            if state in {PluginState.ACTIVE, PluginState.PAUSED}:
                self._apply_state(plugin_id, PluginState.STOPPING)
            cause = PluginErrorCause.for_failure(
                f"Subprocess of plugin {plugin_id!r} exited unexpectedly: "
                f"{exit_info.description} (pid={exit_info.pid})",
                details={"operation": "process", "kind": _KIND_PROCESS, **exit_info.to_details()},
            )
            self._apply_state(plugin_id, PluginState.FAILED, cause=cause)
        except Exception:  # pragma: no cover - a concurrent transition wins
            logger.exception("Cannot record the process exit of plugin %r", plugin_id)
        self._satellites.pop(plugin_id, None)
        # Prompt 11-01: a dead satellite leaves no valid identity claim.
        self._identity_registry.revoke(plugin_id)

    async def _stop(self, plugin_id: str, *, deactivate: bool) -> PluginState:
        """Stop sequence with Core compensation (arch. 06 §3.4): registrations
        withdrawn **before** ``on_stop`` (LC-006), Destroy, Unload. Final
        state: ``Installed`` (stop), ``Disabled`` (deactivate), ``Failed``
        when the stop failed (arch. 06 §2/§6)."""
        timeouts = self._timeouts_for(plugin_id)
        record = self._require_record(plugin_id)
        is_subprocess = record.execution_mode == "subprocess"
        satellite = self._satellites.get(plugin_id) if is_subprocess else None
        loaded = None if is_subprocess else self._loader.get_loaded(plugin_id)
        ledger = self._ledgers.pop(plugin_id, None)
        context = self._contexts.pop(plugin_id, None)

        self._apply_state(plugin_id, PluginState.STOPPING)
        self._publish(f"plugin.{plugin_id}.stopping", {"plugin_id": plugin_id})

        # LC-006: the capacities leave the registries BEFORE on_stop — a
        # caller sees "capability unavailable" immediately, never a confusing
        # error on a plugin being stopped.
        if ledger is not None:
            ledger.undo_all()

        graceful = True
        failure: Exception | None = None
        if satellite is not None and self._runtime_manager is not None:
            satellite.expected_exit = True
            try:
                result = await self._ipc_call(
                    satellite,
                    "lifecycle/stop",
                    {
                        "grace_ms": max(0, int(timeouts.stop * 1000)),
                        "timeout_ms": max(1, int(timeouts.stop * 1000)),
                    },
                    timeouts.stop,
                )
                graceful = (
                    bool(result.get("graceful", True)) if isinstance(result, Mapping) else True
                )
            except Exception as error:  # timeout or exception → forced termination
                graceful = False
                failure = error
                self._journal_forced_stop(plugin_id, error)
            try:
                await self._ipc_call(satellite, "lifecycle/destroy", {}, timeouts.stop)
            except Exception:  # pragma: no cover - Destroy is best-effort
                logger.debug("Destroy IPC failed for plugin %r", plugin_id, exc_info=True)
            report = await self._runtime_manager.terminate(satellite, grace=timeouts.stop)
            if report.forced:
                graceful = False
            self._satellites.pop(plugin_id, None)
        elif loaded is not None:
            try:
                await self._run_hook(plugin_id, loaded.instance, "on_stop", context, timeouts.stop)
            except Exception as error:  # timeout or exception → forced stop
                graceful = False
                failure = error
                self._journal_forced_stop(plugin_id, error)

        # Prompt 03-01: release the SDK resources after the plugin had its
        # documented on_stop opportunity. In a forced stop this is the
        # backstop that cancels inventoried tasks, signals inventoried
        # threads and withdraws forgotten SDK subscriptions before Destroy.
        if context is not None:
            await context._teardown()

        # Destroy: the context is invalidated — any later SDK-style operation
        # fails with PluginUnloaded (arch. 06 §3.1).
        if context is not None:
            context._invalidate()
        # Prompt 11-01 (DEC-P08, SDK-002): the identity token of the
        # activation is invalidated with the context. A process relaunched
        # with the old token can no longer be authenticated.
        self._identity_registry.revoke(plugin_id)

        # Prompt 08-02 (MCP-CONS-002, LC-006): no external server session
        # survives its plugin, even after a forced stop or a crashed agent.
        # The termination is bounded (grace then process-group kill) so a
        # misbehaving server can never block the Stop.
        if self._mcp_consumption is not None:
            try:
                await asyncio.to_thread(self._mcp_consumption.stop_plugin, plugin_id)
            except Exception:  # pragma: no cover - Stop must never block
                logger.exception("Cannot stop the external MCP sessions of plugin %r", plugin_id)

        if failure is not None and not deactivate:
            # arch. 06 §6: a failed stop ends on the stable Failed state
            # (after the forced stop); the code may remain residual (§3.2).
            await self._unload_step(plugin_id, loaded)
            cause: PluginErrorCause | None = self._failure_cause(plugin_id, "stop", failure)
            self._apply_state(plugin_id, PluginState.FAILED, cause=cause)
        else:
            if loaded is not None:
                await self._unload_step(plugin_id, loaded)
            cause = self._failure_cause(plugin_id, "stop", failure) if failure is not None else None
            self._apply_state(
                plugin_id,
                PluginState.DISABLED if deactivate else PluginState.INSTALLED,
                cause=cause,
            )
        self._publish(f"plugin.{plugin_id}.stopped", {"plugin_id": plugin_id, "graceful": graceful})
        logger.info(
            "Plugin %r stopped (graceful=%s, deactivate=%s)", plugin_id, graceful, deactivate
        )
        return PluginState.DISABLED if deactivate else PluginState.INSTALLED

    async def _pause(self, plugin_id: str) -> PluginState:
        """Pause sequence: ``on_pause`` with timeout, resources kept
        (arch. 06 §3.1 Pause step). Failure → ``Failed`` (from Pausing)."""
        timeouts = self._timeouts_for(plugin_id)
        record = self._require_record(plugin_id)
        satellite = (
            self._satellites.get(plugin_id) if record.execution_mode == "subprocess" else None
        )
        loaded = None if satellite is not None else self._loader.get_loaded(plugin_id)
        context = self._contexts.get(plugin_id)
        self._apply_state(plugin_id, PluginState.PAUSING)
        try:
            if satellite is not None:
                await self._ipc_call(
                    satellite,
                    "lifecycle/pause",
                    {"timeout_ms": max(1, int(timeouts.pause * 1000))},
                    timeouts.pause,
                )
            elif loaded is not None:
                await self._run_hook(
                    plugin_id, loaded.instance, "on_pause", context, timeouts.pause
                )
            self._apply_state(plugin_id, PluginState.PAUSED)
            logger.info("Plugin %r paused (useful work suspended)", plugin_id)
            return PluginState.PAUSED
        except Exception as error:
            cause = self._failure_cause(plugin_id, "pause", error)
            self._apply_state(plugin_id, PluginState.FAILED, cause=cause)
            raise LifecycleTransitionFailed(plugin_id, cause) from error

    async def _resume(self, plugin_id: str) -> PluginState:
        """Resume sequence: ``on_resume`` with timeout, exposure restored
        (arch. 06 §3.1 Resume step). Failure → ``Failed`` (from Resuming)."""
        timeouts = self._timeouts_for(plugin_id)
        record = self._require_record(plugin_id)
        satellite = (
            self._satellites.get(plugin_id) if record.execution_mode == "subprocess" else None
        )
        loaded = None if satellite is not None else self._loader.get_loaded(plugin_id)
        context = self._contexts.get(plugin_id)
        self._apply_state(plugin_id, PluginState.RESUMING)
        try:
            if satellite is not None:
                await self._ipc_call(
                    satellite,
                    "lifecycle/resume",
                    {"timeout_ms": max(1, int(timeouts.resume * 1000))},
                    timeouts.resume,
                )
            elif loaded is not None:
                await self._run_hook(
                    plugin_id, loaded.instance, "on_resume", context, timeouts.resume
                )
            self._apply_state(plugin_id, PluginState.ACTIVE)
            logger.info("Plugin %r resumed", plugin_id)
            return PluginState.ACTIVE
        except Exception as error:
            cause = self._failure_cause(plugin_id, "resume", error)
            self._apply_state(plugin_id, PluginState.FAILED, cause=cause)
            raise LifecycleTransitionFailed(plugin_id, cause) from error

    async def _reset(self, plugin_id: str) -> PluginState:
        """Reset of a ``Failed`` plugin to ``Installed`` after correction
        (arch. 06 §2) — the next ``activate`` re-runs Load from scratch."""
        self._require_record(plugin_id)
        self._apply_state(plugin_id, PluginState.INSTALLED)
        logger.info("Plugin %r reset: failed -> installed (retry possible)", plugin_id)
        return PluginState.INSTALLED

    async def _disable_installed(self, plugin_id: str) -> PluginState:
        """Disable an ``Installed`` (not loaded) plugin: the durable
        administration decision is persisted directly (arch. 06 §1.3)."""
        self._require_record(plugin_id)
        self._apply_state(plugin_id, PluginState.DISABLED)
        logger.info("Plugin %r disabled (was installed, no code loaded)", plugin_id)
        return PluginState.DISABLED

    async def _force_disable(self, plugin_id: str) -> PluginState:
        """Forced disable of a ``Failed`` plugin (arch. 06 §2: ``Failed →
        Disabled``); the failure cause is kept readable."""
        record = self._require_record(plugin_id)
        cause = record.error_cause
        self._apply_state(plugin_id, PluginState.DISABLED, cause=cause)
        logger.warning("Plugin %r force-disabled from the failed state", plugin_id)
        return PluginState.DISABLED

    async def _unload(self, plugin_id: str) -> PluginState:
        """Unload of a residual loaded instance while ``Installed``
        (arch. 06 §3.1 Unload step) — no hook is ever called."""
        self._require_record(plugin_id)
        await self._unload_step(plugin_id, self._loader.get_loaded(plugin_id))
        self._apply_state(plugin_id, PluginState.INSTALLED)
        return PluginState.INSTALLED

    # ------------------------------------------------------- steps ----------

    async def _unload_step(self, plugin_id: str, loaded: Any) -> None:
        """Run the Unload step when an instance exists (arch. 06 §3.1)."""
        if loaded is None:
            return
        self._apply_state(plugin_id, PluginState.UNLOADING)
        result = self._loader.unload(plugin_id)
        if result.partial:
            logger.error("Unload incident: %s", result.message)

    async def _compensate(
        self,
        plugin_id: str,
        loaded: Any,
        context: PluginLifecycleContext | None,
        ledger: ActivationLedger | None,
    ) -> None:
        """Core-side compensation of a failed activation (arch. 06 §6).

        The failing plugin is **never** asked to clean up: no plugin hook is
        called here. The registrations collected during the partial
        Initialize are undone (retrogradées), the context is invalidated —
        late registrations from a still-running hook fail cleanly — and the
        freshly loaded code is unloaded when the failure reached that step
        (without the ``Unloading`` state churn: the plugin goes straight to
        the stable ``Failed`` state afterwards, arch. 06 §6 table).
        """
        logger.warning("Core compensation for the failed activation of %r", plugin_id)
        if ledger is not None:
            self._ledgers.pop(plugin_id, None)
            ledger.undo_all()
        if context is not None:
            self._contexts.pop(plugin_id, None)
            await context._teardown()
            context._invalidate()
        satellite = self._satellites.pop(plugin_id, None)
        if satellite is not None and self._runtime_manager is not None:
            # Do NOT pre-mark ``expected_exit``: terminate() reports a satellite
            # that had already died before compensation as an unexpected exit
            # (prompt 03-05 §8 crash confiné), while a deliberate stop does.
            try:
                await self._runtime_manager.terminate(satellite, grace=0.2)
            except Exception:  # pragma: no cover - defensive: never mask cause
                logger.exception(
                    "Cannot terminate the satellite of %r during compensation", plugin_id
                )
        if loaded is not None:
            try:
                self._loader.unload(plugin_id)
            except Exception:  # pragma: no cover - defensive: never mask cause
                logger.exception(
                    "Unload during the compensation of %r failed (best effort)",
                    plugin_id,
                )
        # Prompt 11-01: a compensated activation keeps no identity claim.
        self._identity_registry.revoke(plugin_id)

    def _journal_forced_stop(self, plugin_id: str, error: Exception) -> None:
        """Journalise the forced-stop incident (arch. 06 §3.4 alt timeout /
        §6: tasks cancelled, threads signalled, incident journalised — the
        in-process v1 cannot interrupt a thread, the incident is the
        journalised signal; see arch. 06 §3.2)."""
        timed_out = isinstance(error, TimeoutError)
        residual: tuple[str, ...] = ()
        loaded = self._loader.get_loaded(plugin_id)
        if loaded is not None:
            residual = tuple(thread.name for thread in loaded.threads.alive())
        logger.error(
            "Forced stop of plugin %r: on_stop did not %s (%s); residual threads: %s "
            "— incident journalised (arch. 06 §3.4/§6)",
            plugin_id,
            "complete in time" if timed_out else "complete cleanly",
            f"timeout after {self._timeouts_for(plugin_id).stop}s"
            if timed_out
            else f"{type(error).__name__}: {error}",
            list(residual) or "none observed",
        )

    # ------------------------------------------------------- helpers --------

    def _require_record(self, plugin_id: str) -> Any:
        record = self._registry.get(plugin_id)
        if record is None:
            raise PluginNotFoundError(f"Unknown plugin {plugin_id!r}: it is not registered")
        return record

    def _apply_state(
        self,
        plugin_id: str,
        target: PluginState,
        *,
        cause: PluginErrorCause | None = None,
    ) -> None:
        """The single state mutation path (LC-002/CORE-002): the machine
        validates the edge, the registry persists it through its
        LifecycleManager-reserved API and the EventBus publishes it
        (LC-004, payload: old state, new state, optional cause)."""
        record = self._registry.get(plugin_id)
        old_state = record.state if record is not None else None
        if old_state is not None:
            assert_transition(old_state, target)
        self._registry.apply_state_change(
            plugin_id, target, authority=LIFECYCLE_AUTHORITY, cause=cause
        )
        self._publish(
            f"plugin.{plugin_id}.state.changed",
            {
                "plugin_id": plugin_id,
                "old_state": old_state.value if old_state is not None else None,
                "new_state": target.value,
                "cause": cause.message if cause is not None else None,
            },
        )
        logger.debug(
            "Plugin %r state: %s -> %s%s",
            plugin_id,
            old_state.value if old_state is not None else "?",
            target.value,
            f" (cause: {cause.message})" if cause is not None else "",
        )

    def _publish(self, event_type: str, data: dict[str, Any]) -> None:
        """Publish one lifecycle event on the EventBus (best-effort bus)."""
        self._event_bus.publish(event_type, data, producer=self._producer)

    def _resolve_manifest(self, record: Any) -> tuple[PluginManifest, Path]:
        """Re-derive the manifest from the registry's folder reference.

        The registry deliberately stores no manifest (prompt 02-02 §12): the
        manager re-validates the folder through the loader (prompt 02-03
        mechanics) and refuses to activate on any validation failure.

        Raises:
            LifecycleTransitionFailed: Missing folder or invalid manifest —
                the activation is compensated and ends ``Failed``.
        """
        plugin_id = record.plugin_id
        if record.folder_path is None:
            raise LifecycleTransitionFailed(
                plugin_id,
                PluginErrorCause.for_failure(
                    f"Plugin {plugin_id!r} has no folder reference in the registry: "
                    "it cannot be loaded (pipeline bookkeeping error)",
                    details={"operation": "activate", "kind": _KIND_FOLDER_MISSING},
                ),
            )
        folder = Path(record.folder_path)
        plugin_folder = PluginFolder(
            path=folder,
            name=folder.name,
            manifest_present=True,
            install_marker_present=(folder / ".orbit" / "install-state.json").is_file(),
            raw_state=RawFolderState.READY,
            execution_mode=record.execution_mode,
            cause=None,
        )
        validation = self._loader.validate_manifest(plugin_folder, exclude_id=plugin_id)
        if not validation.ok or validation.manifest is None:
            issue = validation.issues[0] if validation.issues else None
            raise LifecycleTransitionFailed(
                plugin_id,
                PluginErrorCause.for_failure(
                    f"Manifest validation failed for plugin {plugin_id!r}: "
                    f"{issue.message if issue is not None else 'unknown issue'}",
                    details={
                        "operation": "activate",
                        "kind": "manifest-validation",
                        "issues": [issue.to_dict() for issue in validation.issues],
                    },
                ),
            )
        return validation.manifest, folder

    def _reconcile_declared_capabilities(
        self, manifest: PluginManifest, ledger: ActivationLedger
    ) -> None:
        """MANIFEST-001 end-of-Initialize reconciliation: every capability
        declared (``kind: api|tool|mcp|generic``) must have been effectively
        registered during Initialize; a blocking gap fails the activation
        (the compensation withdraws the partial registrations).

        Extra registrations (event subscriptions, non-declared entries) are
        not refused by this rule.
        """
        declared = {capability.name for capability in manifest.capabilities}
        if not declared:
            return
        registered = set(ledger.keys())
        missing = sorted(declared - registered)
        if missing:
            msg = (
                "MANIFEST-001 reconciliation failed: the capabilities "
                f"{missing!r} are declared in the manifest but were not "
                "registered during Initialize"
            )
            raise LifecycleReconciliationGap(msg)

    async def _run_hook(
        self,
        plugin_id: str,
        instance: Any,
        name: str,
        context: PluginLifecycleContext | None,
        timeout: float,
    ) -> None:
        """Call one generic lifecycle hook with its timeout (LC-005).

        A missing hook is a no-op (a minimal plugin may implement nothing
        until the SDK contract of phase 03 formalises the surface). Sync
        hooks run off the loop via ``asyncio.to_thread`` (DEC-P02); async
        hooks are awaited on the loop. On timeout the awaiting coroutine is
        cancelled — a still-running sync hook thread cannot leak a late
        registration (closed ledger / invalidated context).
        """
        if instance is None:
            return
        hook = getattr(instance, name, None)
        if hook is None or not callable(hook):
            logger.debug("Plugin %r has no %s hook: skipped", plugin_id, name)
            return
        if asyncio.iscoroutinefunction(hook):
            await asyncio.wait_for(hook(context), timeout)
        else:
            await asyncio.wait_for(asyncio.to_thread(hook, context), timeout)

    def _timeouts_for(self, plugin_id: str) -> LifecycleTimeouts:
        """Resolve the timeouts of one plugin: policy defaults → per-plugin
        policy entry → configuration (mechanism of prompt 01-04): the global
        ``[plugins] stop_timeout_seconds``, then the Core-reserved
        ``[plugins.overrides.<id>]`` timeout keys."""
        resolved = self._timeout_policy.for_plugin(plugin_id)
        if self._configuration is None:
            return resolved
        config = self._configuration.get_global()
        resolved = replace(resolved, stop=config.plugins.stop_timeout_seconds)
        override = config.plugins.overrides.get(plugin_id)
        if override is None:
            return resolved
        if override.initialize_timeout_seconds is not None:
            resolved = replace(resolved, initialize=override.initialize_timeout_seconds)
        if override.start_timeout_seconds is not None:
            resolved = replace(resolved, start=override.start_timeout_seconds)
        if override.pause_timeout_seconds is not None:
            resolved = replace(resolved, pause=override.pause_timeout_seconds)
        if override.resume_timeout_seconds is not None:
            resolved = replace(resolved, resume=override.resume_timeout_seconds)
        if override.stop_timeout_seconds is not None:
            resolved = replace(resolved, stop=override.stop_timeout_seconds)
        return resolved

    @staticmethod
    def _failure_cause(plugin_id: str, operation: str, error: Exception) -> PluginErrorCause:
        """Build the persistable cause of a transition failure (LC-003: the
        cause is kept with the ``Failed`` state)."""
        if isinstance(error, LifecycleTransitionFailed):
            return error.failure_cause
        if isinstance(error, LifecycleReconciliationGap):
            message = f"Plugin {plugin_id!r}: {error}"
            details: dict[str, Any] = {"operation": operation, "kind": _KIND_MANIFEST_GAP}
        elif isinstance(error, TimeoutError):
            message = (
                f"The {operation!r} transition of plugin {plugin_id!r} timed out "
                "(arch. 06 §4): the Core compensated and the plugin is in the "
                "stable 'failed' state"
            )
            details = {"operation": operation, "kind": _KIND_TIMEOUT}
        else:
            message = (
                f"The {operation!r} transition of plugin {plugin_id!r} failed: "
                f"{type(error).__name__}: {error}"
            )
            details = {"operation": operation, "kind": _KIND_HOOK}
        return PluginErrorCause.for_failure(message, details=details)
