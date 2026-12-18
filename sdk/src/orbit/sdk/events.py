"""``ctx.events`` — publication/subscription through the Core bus
(arch. 07 §3.6, CORE-005, ARCH-004).

**Authorization (prompt 05-02, arch. 12 §3/§5).** Every publication and
every subscription is checked Core-side by the PermissionManager, at every
call and without cache (PERM-003, CAP-005). The default policy (refus par
défaut) allows — without a grant — only the plugin's **own event space**
(``event.<plugin_id>.*`` types, the PERM-001 documented exception);
publishing into the space of another plugin or subscribing to the events of
others is refused by default (:class:`~orbit.sdk.errors.PermissionDenied`)
unless a human grant covers the event object. Every decision is audited in
the append-only AuditLog (PERM-007). This replaces the TEMPORARY
namespace-only perimeter delivered by prompt 03-01.

Delivery (CORE-005): a subscriber never blocks a producer — the Core bus
buffers per subscriber (drop-oldest on saturation) and isolates handler
failures. In SDK 1.0 both ``buffered=True`` (default) and
``buffered=False`` therefore go through the same Core-side buffering; the
flag is kept for API stability (a future unbuffered delivery could not
violate CORE-005 anyway).
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from typing import TYPE_CHECKING, Any

from orbit.sdk.contracts import Event, EventHandler, Unsubscribe
from orbit.sdk.errors import CapabilityUnavailable

if TYPE_CHECKING:
    from orbit.sdk._host import EventProvider
    from orbit.sdk._state import ContextState

__all__ = ["EventBusAccess"]

_HANDLER_EXECUTOR = ThreadPoolExecutor(
    max_workers=8, thread_name_prefix="orbit-sdk-event-handler"
)


class EventBusAccess:
    """The ``ctx.events`` service (arch. 07 §3.6)."""

    __slots__ = ("_provider", "_state", "_subscriptions")

    def __init__(self, state: ContextState, provider: EventProvider | None) -> None:
        self._state = state
        self._provider = provider
        self._subscriptions: list[Unsubscribe] = []

    def _require_provider(self) -> EventProvider:
        self._state.require_alive()
        if self._provider is None:
            msg = "The events service is not wired in this deployment"
            raise CapabilityUnavailable(msg)
        return self._provider

    def publish(self, event_type: str, data: dict[str, Any] | None = None) -> Event:
        """Publish one event (payload must be JSON-ready).

        The event type must be authorized by the Core PermissionManager:
        by default only the plugin's own space (``event.<plugin_id>.*``,
        the PERM-001 exception); a foreign type requires a human grant
        (arch. 12 §3). The Core stamps producer identity and timestamp,
        never the caller.

        Returns:
            The Core-stamped event (its ``event_id``/``timestamp``/``producer``
            are authoritative).

        Raises:
            PermissionDenied: Type refused by the default policy and not
                covered by a grant (audited Core-side, PERM-007).
            PluginUnloadedError: Context invalidated (SDK-002).
            ValueError: Malformed type or non-JSON-ready payload.
        """
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return provider.publish(plugin_id, event_type, data if data is not None else {})

    def subscribe(
        self, pattern: str, handler: EventHandler, *, buffered: bool = True
    ) -> Unsubscribe:
        """Subscribe ``handler`` to ``pattern`` inside the plugin namespace.

        The pattern must be authorized by the Core PermissionManager: by
        default only inside the plugin's own space (``event.<id>.*``) —
        subscribing to the events of others is refused by default
        (arch. 12 §3) unless a grant covers the object. Sync and async
        handlers are accepted; a failing handler affects neither the
        producer nor the other subscribers (CORE-005, isolated Core-side).
        Returns an idempotent unsubscription callable.

        Raises:
            PermissionDenied: Pattern refused by the default policy and not
                covered by a grant (audited Core-side, PERM-007).
            PluginUnloadedError: Context invalidated (SDK-002).
            ValueError: Malformed pattern.
        """
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        state = self._state

        async def dispatcher(event: Event) -> None:
            if state.invalidated:
                return  # SDK-002: no ghost delivery after Destroy
            if asyncio.iscoroutinefunction(handler):
                await handler(event)
                return
            pending = _HANDLER_EXECUTOR.submit(handler, event)
            try:
                while not pending.done():
                    await asyncio.sleep(0.001)
                result = pending.result()
                if asyncio.iscoroutine(result):
                    await result
            except asyncio.CancelledError:
                pending.cancel()
                raise

        unsubscribe = provider.subscribe(
            plugin_id, pattern, dispatcher, buffered=buffered
        )
        self._subscriptions.append(unsubscribe)
        return unsubscribe

    def _withdraw_subscriptions(self) -> None:
        """Stop step (Core-side): withdraw every subscription the plugin
        never cancelled (SDK-002: no ghost callback after unload)."""
        for unsubscribe in list(self._subscriptions):
            with suppress(Exception):
                unsubscribe()
        self._subscriptions.clear()
