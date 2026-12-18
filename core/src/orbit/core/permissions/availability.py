"""Capability availability wiring (prompt 05-01 task 2, arch. 11 §6).

A small **adapter** — not one of the registries — that drives the
CapabilityRegistry availability from the plugin state events published by
the LifecycleManager (prompt 02-04):

- ``paused`` → the plugin's capabilities become ``paused`` (inventoried,
  not invokable — arch. 11 §6: ``CapabilityUnavailable`` with cause
  ``paused``);
- ``active`` (start **and** resume) → back to ``available``;
- ``pausing``/``stopping`` → the transient ``stopping`` status (the
  withdrawal itself is performed by the activation ledger **before**
  ``on_stop``, LC-006);
- every other state (``failed``, ``installed``...) needs no status change:
  the compensation already withdrew the registrations.

The adapter keeps the CORE-003 discipline of the registries: the registry
imports no component; the adapter (which subscribes to the bus) lives
outside the registry modules and is wired by the application bootstrap.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from orbit.core.permissions.capabilities import CapabilityRegistry, CapabilityStatus
from orbit.core.services import Service, ServiceState

if TYPE_CHECKING:
    from orbit.core.events.bus import EventBus
    from orbit.core.events.model import OrbitEvent

__all__ = ["CapabilityAvailabilityWatcher"]

logger = logging.getLogger("orbit.core.permissions.availability")

_STATE_TO_STATUS: dict[str, CapabilityStatus] = {
    "active": CapabilityStatus.AVAILABLE,
    "paused": CapabilityStatus.PAUSED,
    "pausing": CapabilityStatus.STOPPING,
    "stopping": CapabilityStatus.STOPPING,
}


class CapabilityAvailabilityWatcher(Service):
    """Adapter: plugin state events → capability availability (arch. 11 §6).

    As a Core component it registers on the service registry of prompt
    01-02 (name ``capability-availability``, after ``event_bus`` and
    ``capability-registry``).
    """

    def __init__(self, event_bus: EventBus, registry: CapabilityRegistry) -> None:
        super().__init__(
            name="capability-availability",
            dependencies=("event_bus", "capability-registry"),
        )
        self._event_bus = event_bus
        self._registry = registry
        self._unsubscribe: Callable[[], None] | None = None

    async def start(self) -> None:
        self._unsubscribe = self._event_bus.subscribe(
            "plugin.*.state.changed",
            self._on_state_changed,
            consumer="core.capability-availability",
        )
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        """Unsubscribe from the bus (idempotent)."""
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        self._set_state(ServiceState.STOPPED)

    async def _on_state_changed(self, event: OrbitEvent) -> None:
        # Async handler: the bus runs async handlers on the Core loop, where
        # the registry's SQLite connection lives (sync handlers are deferred
        # to worker threads, which the connection refuses by design).
        status = _STATE_TO_STATUS.get(str(event.data.get("new_state")))
        if status is None:
            return
        plugin_id = str(event.data.get("plugin_id"))
        for record in self._registry.list(provider=plugin_id):
            if record.status is status:
                continue
            try:
                self._registry.set_status(record.ref, status)
            except Exception:
                logger.debug("Availability update of %s skipped (already withdrawn)", record.ref)
