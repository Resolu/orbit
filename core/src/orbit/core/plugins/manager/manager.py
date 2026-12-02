"""PluginManager — the administration facade of the plugin system (prompt
02-06, arch. 03 §1 ``IPluginManager``, arch. 03 §8, arch. 02 §6).

The PluginManager is the **single administration entry point** for the UI
and the CLI (arch. 03 §8): one surface to stabilise. It holds **no
transition logic whatsoever** (LC-002, CORE-002 — the LifecycleManager of
prompt 02-04 is the only state mutator) and never becomes a second
LifecycleManager (prompt 02-06 §12): every operation either

- **delegates a transition** — ``activate``/``deactivate`` go to the
  LifecycleManager (arch. 06 §3.3 sequence: the facade just relays the
  request and reports the outcome), ``uninstall``/purge go to the
  installation pipeline of prompt 02-05 (arch. 08 §6 sequence: stop +
  unload, registry withdrawal, folder removal, data kept);
- **reads the truth** — ``list_plugins``/``get_state``/``diagnostics`` read
  the PluginRegistry (prompt 02-02), the LifecycleManager's registration
  ledger, the PluginLoader's load bookkeeping (prompt 02-03) and the bounded
  EventBus journal (prompt 01-03).

Plugins never see this facade (ARCH-002: they go through the SDK only;
nothing here is exported to the SDK) and the facade never talks to a plugin
instance directly (ARCH-003 — the Core intermediates everything).

Uninstallation semantics (arch. 06 §5, arch. 08 §6, LC-008/DATA-001):

- ``uninstall(plugin_id)`` (default ``purge_data=False``) → stop if running,
  unload, remove the folder, withdraw from the registry, **keep**
  ``data/plugins/<id>/`` — tombstone ``UninstalledData`` with the explicit
  "data kept" message;
- ``uninstall(plugin_id, purge_data=True)`` **refuses** unless the explicit
  ``confirmed=True`` flag is carried by the API call (the double UX
  confirmation arrives with the Core UI, phase 04): the purge is an
  additional, irreversible StorageManager action (prompt 01-06), never part
  of the uninstallation automatism.

Concurrency: the facade is only a relay — a request on a plugin already in
transition is rejected by the LifecycleManager itself (LC-001, immediate
rejection without queuing, prompt 02-04) and surfaced as a
``refused-transition-in-progress`` result; the observable behaviour is the
LifecycleManager's, as required.
"""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Any, Final

from orbit.core.events.bus import EventBus
from orbit.core.plugins.installation.pipeline import (
    KIND_FAILED,
    InstallationPipeline,
)
from orbit.core.plugins.lifecycle.machine import IllegalTransitionError
from orbit.core.plugins.lifecycle.manager import (
    LifecycleManager,
    LifecycleTransitionFailed,
    TransitionInProgressError,
    TransitionRefusedWhileStopping,
)
from orbit.core.plugins.manager.results import (
    EventDigest,
    PluginDiagnostics,
    Result,
    ResultCode,
    TransitionSnapshot,
)
from orbit.core.plugins.registry.registry import (
    PluginNotFoundError,
    PluginRecord,
    PluginRegistry,
)
from orbit.core.plugins.registry.states import PluginState
from orbit.core.plugins.registry.summary import PluginSummary
from orbit.core.services import Service

__all__ = [
    "DEFAULT_OPERATION_TIMEOUT_SECONDS",
    "IPluginManager",
    "PluginManager",
]

logger = logging.getLogger("orbit.core.plugins.manager")

_SERVICE_NAME: Final[str] = "plugin-manager"

#: Facade-level guard of the administration operations (arch. 03 §1:
#: ``activate`` async, with a timeout). The transitions themselves are
#: already bounded by the LifecycleManager's timeouts (arch. 06 §4, worst
#: case ≈ 2 min); this guard covers the delegation as a whole and always
#: leaves the transition task running (it is never cancelled from here —
#: the LifecycleManager owns it).
DEFAULT_OPERATION_TIMEOUT_SECONDS: Final[float] = 180.0

_EVENT_PREFIX_TEMPLATE: Final[str] = "plugin.{plugin_id}."

#: Loaded-state marker of a partial unload (arch. 06 §3.2, prompt 02-03).
_PARTIAL_UNLOAD_MARKER: Final[str] = "partially-unloaded"

_OPERATION_ACTIVATE: Final[str] = "activate"
_OPERATION_DEACTIVATE: Final[str] = "deactivate"
_OPERATION_STOP: Final[str] = "stop"
_OPERATION_UNINSTALL: Final[str] = "uninstall"


class IPluginManager(ABC):
    """Administration facade contract (arch. 03 §1 pseudo-code, UI/CLI only
    — never a plugin: ARCH-002, the SDK surface will not expose it)."""

    @abstractmethod
    def list_plugins(self) -> list[PluginSummary]:
        """Summaries of every registered plugin (arch. 03 §1)."""

    @abstractmethod
    def get_state(self, plugin_id: str) -> PluginState:
        """Current registry state of one plugin.

        Raises:
            PluginNotFoundError: The plugin is not registered (``Absent``).
        """

    @abstractmethod
    async def activate(self, plugin_id: str) -> Result:
        """Activate a plugin (delegates to the LifecycleManager, arch. 06 §3.3)."""

    @abstractmethod
    async def deactivate(self, plugin_id: str) -> Result:
        """Deactivate a plugin (Stop + Unload + durable ``Disabled``)."""

    @abstractmethod
    async def stop_plugin(self, plugin_id: str) -> Result:
        """Stop a plugin (Stop → ``Installed``, no durable decision).

        Added by prompt 04-04: the Core admin API exposes
        ``POST /api/core/plugins/{id}/stop`` and must delegate it to this
        facade (never directly to the LifecycleManager, arch. 03 §1). Stop
        is a lifecycle operation back to the chargeable ``Installed`` state
        (arch. 06 §1.3) — unlike ``deactivate`` it is **not** a durable
        administration decision. Named ``stop_plugin`` because
        :meth:`orbit.core.services.Service.stop` is already taken by the
        component lifecycle."""

    @abstractmethod
    async def uninstall(
        self, plugin_id: str, *, purge_data: bool = False, confirmed: bool = False
    ) -> Result:
        """Uninstall a plugin, keeping its data unless a confirmed purge is
        requested (arch. 08 §6, LC-008/DATA-001)."""

    @abstractmethod
    def diagnostics(self, plugin_id: str) -> PluginDiagnostics:
        """Read-only diagnostic snapshot of one plugin.

        Raises:
            PluginNotFoundError: The plugin is not registered (``Absent``).
        """


class PluginManager(Service, IPluginManager):
    """The administration facade of the plugin system (arch. 03 §8).

    As a Core component it registers on the service registry of prompt 01-02
    (name ``plugin-manager``) after the plugin-system components it reads
    through (registry, loader, lifecycle, event bus); the installation
    pipeline is handed in directly (it is the watcher's handler, not a
    service). ``start``/``stop`` carry no background work: the facade owns
    nothing that runs — it relays and reports.
    """

    def __init__(
        self,
        registry: PluginRegistry,
        lifecycle: LifecycleManager,
        pipeline: InstallationPipeline,
        event_bus: EventBus,
        *,
        operation_timeout_seconds: float = DEFAULT_OPERATION_TIMEOUT_SECONDS,
    ) -> None:
        """Wire the facade.

        Args:
            registry: The PluginRegistry (prompt 02-02) — read-only here.
            lifecycle: The LifecycleManager (prompt 02-04) — the only
                transition driver (LC-002).
            pipeline: The installation pipeline (prompt 02-05) — explicit
                uninstallation/purge sequences (arch. 08 §6).
            event_bus: The EventBus (prompt 01-03) — bounded journal read
                for the diagnostics.
            operation_timeout_seconds: Facade-level guard of the delegated
                operations (arch. 03 §1: async, with a timeout).
        """
        super().__init__(
            name=_SERVICE_NAME,
            dependencies=("plugin-registry", "plugin-loader", "lifecycle-manager", "event_bus"),
        )
        self._registry = registry
        self._lifecycle = lifecycle
        self._pipeline = pipeline
        self._event_bus = event_bus
        self._operation_timeout = operation_timeout_seconds

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Start the facade (no background work: operations are explicit)."""

    async def stop(self) -> None:
        """Stop the facade (delegated operations are owned by the
        LifecycleManager, which the shutdown stops first)."""

    # -------------------------------------------------------------- reads ---

    def list_plugins(self) -> list[PluginSummary]:
        """Summaries of every registered plugin, sorted by identifier.

        This is the administration listing of arch. 03 §1: a projection of
        the registry (prompt 02-02) — no state decision is taken here.
        """
        return self._registry.list_summaries()

    def get_state(self, plugin_id: str) -> PluginState:
        """Current registry state of one plugin.

        Raises:
            PluginNotFoundError: The plugin is not registered (``Absent``).
        """
        record = self._registry.get(plugin_id)
        if record is None:
            raise PluginNotFoundError(f"Unknown plugin {plugin_id!r}: it is not registered")
        return record.state

    # --------------------------------------------------------- transitions ---

    async def activate(self, plugin_id: str) -> Result:
        """Activate a plugin (Load → Initialize → Start, arch. 06 §3.3).

        Pure delegation to the LifecycleManager (LC-002): the facade relays
        the request, applies its timeout guard and translates the outcome
        into a :class:`Result` — it never mutates a state itself.
        """
        record = self._registry.get(plugin_id)
        if record is None:
            return self._unknown(plugin_id, _OPERATION_ACTIVATE)
        return await self._run_transition(plugin_id, _OPERATION_ACTIVATE, PluginState.ACTIVE)

    async def deactivate(self, plugin_id: str) -> Result:
        """Deactivate a plugin (Stop + Unload + durable ``Disabled``,
        arch. 06 §5).

        Deactivation on an already-``Disabled`` plugin is **documented as
        idempotent** (prompt 02-06 §8): the durable administration decision
        is already in place, the result is ``ok`` without a new transition.
        Any other illegal source state is refused by the LifecycleManager
        and surfaced as a refusal — the state is never mutated by a refused
        request (LC-003).
        """
        record = self._registry.get(plugin_id)
        if record is None:
            return self._unknown(plugin_id, _OPERATION_DEACTIVATE)
        if record.state is PluginState.DISABLED:
            return Result(
                ok=True,
                code=ResultCode.OK,
                plugin_id=plugin_id,
                operation=_OPERATION_DEACTIVATE,
                state=PluginState.DISABLED,
                message=(
                    f"Plugin {plugin_id!r} is already disabled (idempotent "
                    "deactivation, arch. 06 §5)"
                ),
            )
        return await self._run_transition(plugin_id, _OPERATION_DEACTIVATE, PluginState.DISABLED)

    async def stop_plugin(self, plugin_id: str) -> Result:
        """Stop a plugin (Stop → ``Installed``, arch. 06 §1.3).

        Added by prompt 04-04 for the Core admin API (``POST …/stop``):
        pure delegation to the LifecycleManager with target ``Installed``
        (the operation table maps it to ``_stop(deactivate=False)``), like
        every other transition — the facade never mutates a state (LC-002).
        Stop on an already-``Installed`` plugin is documented as idempotent
        (the requested situation is already reached, no unload is run);
        any other illegal source state is refused by the LifecycleManager.
        """
        record = self._registry.get(plugin_id)
        if record is None:
            return self._unknown(plugin_id, _OPERATION_STOP)
        if record.state is PluginState.INSTALLED:
            return Result(
                ok=True,
                code=ResultCode.NOOP,
                plugin_id=plugin_id,
                operation=_OPERATION_STOP,
                state=PluginState.INSTALLED,
                message=f"Plugin {plugin_id!r} is already stopped ('installed')",
            )
        return await self._run_transition(plugin_id, _OPERATION_STOP, PluginState.INSTALLED)

    async def uninstall(
        self, plugin_id: str, *, purge_data: bool = False, confirmed: bool = False
    ) -> Result:
        """Uninstall a plugin (arch. 08 §6 sequence, arch. 06 §5 semantics).

        Default (``purge_data=False``): stop if running, unload, remove the
        folder, withdraw from the registry, **keep the data space**
        (``data/plugins/<id>/`` untouched — LC-008/DATA-001, GLOB-005) and
        leave the ``UninstalledData`` tombstone with the explicit
        "data kept" message.

        ``purge_data=True`` adds the irreversible data purge **only** when
        the explicit ``confirmed=True`` flag is carried by the API call
        (LC-008/DATA-001; the double UX confirmation arrives with the Core
        UI, phase 04). A purge request without the confirmation is refused
        and nothing is changed.
        """
        record = self._registry.get(plugin_id)
        if record is None:
            return self._unknown(plugin_id, _OPERATION_UNINSTALL)
        if purge_data and not confirmed:
            return Result(
                ok=False,
                code=ResultCode.REFUSED_PURGE_NOT_CONFIRMED,
                plugin_id=plugin_id,
                operation=_OPERATION_UNINSTALL,
                state=record.state,
                message=(
                    f"Data purge of plugin {plugin_id!r} refused: it is irreversible "
                    "(LC-008/DATA-001) and requires the explicit confirmed=True flag "
                    "carried by the API call (the double UX confirmation arrives "
                    "with the Core UI, phase 04)"
                ),
            )
        if record.state is PluginState.UNINSTALLED_DATA and not purge_data:
            return Result(
                ok=True,
                code=ResultCode.NOOP,
                plugin_id=plugin_id,
                operation=_OPERATION_UNINSTALL,
                state=PluginState.UNINSTALLED_DATA,
                message=(
                    f"Plugin {plugin_id!r} is already uninstalled — its data space "
                    "is kept (LC-008/DATA-001)"
                ),
            )
        outcome = await self._guarded(
            lambda: self._pipeline.uninstall(plugin_id),
            plugin_id,
            _OPERATION_UNINSTALL,
        )
        if isinstance(outcome, Result):
            return outcome
        if outcome.kind == KIND_FAILED:
            return Result(
                ok=False,
                code=ResultCode.FAILED_OPERATION,
                plugin_id=plugin_id,
                operation=_OPERATION_UNINSTALL,
                state=self._current_state(plugin_id),
                message=outcome.message,
                details={"outcome": outcome.kind},
            )
        state = self._current_state(plugin_id)
        message = outcome.message
        if purge_data and confirmed:
            purge_outcome = await self._guarded(
                lambda: self._pipeline.purge_data(plugin_id, confirmed=True),
                plugin_id,
                _OPERATION_UNINSTALL,
            )
            if isinstance(purge_outcome, Result):
                return purge_outcome
            state = self._current_state(plugin_id)
            if purge_outcome.kind == KIND_FAILED:
                return Result(
                    ok=False,
                    code=ResultCode.FAILED_OPERATION,
                    plugin_id=plugin_id,
                    operation=_OPERATION_UNINSTALL,
                    state=state,
                    message=purge_outcome.message,
                )
            message = (
                f"Plugin {plugin_id!r} uninstalled and its data space purged "
                "(irreversible, LC-008/DATA-001)"
            )
        return Result(
            ok=True,
            code=ResultCode.OK,
            plugin_id=plugin_id,
            operation=_OPERATION_UNINSTALL,
            state=state,
            message=message,
            details={"purge_data": purge_data, "outcome": outcome.kind},
        )

    # ---------------------------------------------------------- diagnostics ---

    def diagnostics(self, plugin_id: str) -> PluginDiagnostics:
        """Read-only diagnostic snapshot of one plugin (prompt 02-06 task 3).

        Assembled from the components of truth only: the registry (state,
        error cause, last transition timestamp), the LifecycleManager
        (transition in progress, active registrations), the PluginLoader
        (import side-effect warnings, partial-unload marker) and the bounded
        EventBus journal (the plugin's last events). No decision, no state.

        Raises:
            PluginNotFoundError: The plugin is not registered (``Absent``).
        """
        record = self._registry.get(plugin_id)
        if record is None:
            raise PluginNotFoundError(f"Unknown plugin {plugin_id!r}: it is not registered")
        prefix = _EVENT_PREFIX_TEMPLATE.format(plugin_id=plugin_id)
        events = tuple(
            EventDigest(
                type=event.type,
                timestamp=event.meta.timestamp.isoformat(),
                producer=event.meta.producer,
                data=dict(event.data),
            )
            for event in self._event_bus.recent_events()
            if event.type.startswith(prefix)
        )
        loaded = self._pipeline.loader.get_loaded(plugin_id)
        unloaded = self._pipeline.loader.get_unloaded(plugin_id)
        load_source = loaded if loaded is not None else unloaded
        load_warnings = (
            tuple(effect.detail for effect in load_source.side_effects)
            if load_source is not None
            else ()
        )
        partial_unload = (
            load_source is not None and load_source.state.value == _PARTIAL_UNLOAD_MARKER
        )
        return PluginDiagnostics(
            plugin_id=plugin_id,
            state=record.state,
            transition_in_progress=self._lifecycle.is_transition_in_progress(plugin_id),
            last_transition=self._last_transition(record),
            error_cause=record.error_cause,
            active_registrations=self._lifecycle.active_registrations(plugin_id),
            recent_events=events,
            load_warnings=load_warnings,
            partial_unload=partial_unload,
            partial_unload_message=(
                self._partial_unload_message(plugin_id) if partial_unload else None
            ),
        )

    # ------------------------------------------------------------- helpers ---

    async def _guarded(
        self, call: Callable[[], Awaitable[Any]], plugin_id: str, operation: str
    ) -> Any:
        """Run a pipeline delegation under the facade timeout guard.

        Returns:
            The delegation's outcome — or a :class:`Result` refusal/failure
            (timeout, unexpected exception), which the caller returns as-is.
        """
        try:
            return await asyncio.wait_for(call(), self._operation_timeout)
        except TimeoutError:
            return self._timeout_result(plugin_id, operation)
        except Exception as error:  # defensive: the pipeline reports, the facade never crashes
            logger.exception(
                "Administration operation %r on %r failed unexpectedly", operation, plugin_id
            )
            return Result(
                ok=False,
                code=ResultCode.FAILED_OPERATION,
                plugin_id=plugin_id,
                operation=operation,
                state=self._current_state(plugin_id),
                message=f"The {operation!r} operation on plugin {plugin_id!r} failed "
                f"unexpectedly: {error}",
            )

    @staticmethod
    def _last_transition(record: PluginRecord) -> TransitionSnapshot:
        """The last transition as persisted by the registry (LC-004)."""
        return TransitionSnapshot(
            at=record.state_changed_at,
            state=record.state,
            ok=record.state is not PluginState.FAILED,
            cause=record.error_cause.message if record.error_cause is not None else None,
        )

    def _partial_unload_message(self, plugin_id: str) -> str | None:
        """Readable partial-unload recommendation from the loader's
        last unload (arch. 06 §3.2; the loader already journalised it)."""
        unloaded = self._pipeline.loader.get_unloaded(plugin_id)
        if unloaded is None or unloaded.state.value != _PARTIAL_UNLOAD_MARKER:
            return None
        return (
            f"Partial unload of plugin {plugin_id!r} (arch. 06 §3.2): residual "
            "references remain — restart Orbit, or run this plugin in subprocess "
            "mode (prompt 03-05)"
        )

    def _current_state(self, plugin_id: str) -> PluginState | None:
        record = self._registry.get(plugin_id)
        return record.state if record is not None else None

    def _unknown(self, plugin_id: str, operation: str) -> Result:
        """Explicit refusal for an unregistered plugin (prompt 02-06 §8)."""
        return Result(
            ok=False,
            code=ResultCode.UNKNOWN_PLUGIN,
            plugin_id=plugin_id,
            operation=operation,
            message=f"Unknown plugin {plugin_id!r}: it is not registered (state 'absent')",
        )

    def _timeout_result(self, plugin_id: str, operation: str) -> Result:
        """Facade-level timeout: reported, with the transition left to the
        LifecycleManager's own bounded execution (prompt 02-04)."""
        logger.warning(
            "Administration operation %r on plugin %r exceeded the facade timeout "
            "(%.0fs); the transition, if still running, remains owned by the "
            "LifecycleManager",
            operation,
            plugin_id,
            self._operation_timeout,
        )
        return Result(
            ok=False,
            code=ResultCode.TIMEOUT,
            plugin_id=plugin_id,
            operation=operation,
            state=self._current_state(plugin_id),
            message=(
                f"The {operation!r} operation on plugin {plugin_id!r} exceeded the "
                f"facade timeout ({self._operation_timeout:.0f}s); the underlying "
                "transition remains owned by the LifecycleManager"
            ),
        )

    async def _run_transition(self, plugin_id: str, operation: str, target: PluginState) -> Result:
        """Relay one transition request to the LifecycleManager and translate
        the outcome (LC-002: the facade never mutates a state itself)."""
        try:
            handle = self._lifecycle.request_transition(plugin_id, target)
        except TransitionInProgressError as error:
            return Result(
                ok=False,
                code=ResultCode.REFUSED_TRANSITION_IN_PROGRESS,
                plugin_id=plugin_id,
                operation=operation,
                state=self._current_state(plugin_id),
                message=str(error),
            )
        except TransitionRefusedWhileStopping as error:
            return Result(
                ok=False,
                code=ResultCode.REFUSED_WHILE_STOPPING,
                plugin_id=plugin_id,
                operation=operation,
                state=self._current_state(plugin_id),
                message=str(error),
            )
        except IllegalTransitionError as error:
            return Result(
                ok=False,
                code=ResultCode.REFUSED_ILLEGAL_TRANSITION,
                plugin_id=plugin_id,
                operation=operation,
                state=self._current_state(plugin_id),
                message=str(error),
            )
        except Exception as error:  # defensive: an unexpected request failure
            logger.exception("Transition request %r failed unexpectedly", operation)
            return Result(
                ok=False,
                code=ResultCode.FAILED_OPERATION,
                plugin_id=plugin_id,
                operation=operation,
                state=self._current_state(plugin_id),
                message=f"The {operation!r} request on plugin {plugin_id!r} failed "
                f"unexpectedly: {error}",
            )
        try:
            # shield: a facade-level timeout must never cancel the
            # LifecycleManager's transition task (it owns it, prompt 02-04).
            reached = await asyncio.wait_for(
                asyncio.shield(handle.result()), self._operation_timeout
            )
        except TimeoutError:
            return self._timeout_result(plugin_id, operation)
        except LifecycleTransitionFailed as error:
            return self._failed_transition_result(plugin_id, operation, error)
        return Result(
            ok=True,
            code=ResultCode.OK,
            plugin_id=plugin_id,
            operation=operation,
            state=reached,
            message=f"Plugin {plugin_id!r} is now {reached.value!r}",
        )

    def _failed_transition_result(
        self, plugin_id: str, operation: str, error: LifecycleTransitionFailed
    ) -> Result:
        """A failed transition: the plugin sits in the stable ``Failed``
        state with a readable cause (arch. 06 §6) — surfaced, never hidden."""
        record = self._registry.get(plugin_id)
        return Result(
            ok=False,
            code=ResultCode.FAILED_TRANSITION,
            plugin_id=plugin_id,
            operation=operation,
            state=record.state if record is not None else None,
            message=error.failure_cause.message,
            details={"cause": error.failure_cause.model_dump(mode="json")},
        )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"PluginManager(timeout={self._operation_timeout}s)"
