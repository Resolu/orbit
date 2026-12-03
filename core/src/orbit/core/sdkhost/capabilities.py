"""SDK host provider of the capability exposure (prompt 05-01, arch. 03 §4,
arch. 11 §2).

The provider is the Core-side half of ``ctx.capabilities.expose``: it
stamps the **verified** plugin identity onto the capability reference
(PERM-004 — the plugin never transmits its identity), registers the
capability in the CapabilityRegistry with its runtime handler, publishes
``plugin.<id>.capability.registered`` / ``.withdrawn`` on the EventBus and
performs the withdrawal (LC-006: before ``on_stop``, and on any activation
compensation — the undo callbacks of the activation ledger).

The handlers are kept in a **runtime** map only: the CapabilityRegistry
stays the declarative truth (CORE-003); the invocation pipeline
(identification → authorization → encadrement → audit, arch. 03 §4) is
built by the PermissionManager (prompt 05-02) on top of
:meth:`SdkCapabilitiesProvider.handler_for`.

Core-internal failures are converted into canonical SDK errors (GLOB-003).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Any

from orbit.core.events.bus import EventBus, EventBusNotRunningError, InvalidEventPayloadError
from orbit.core.events.model import UnknownEventTypeError
from orbit.core.permissions.capabilities import CapabilityDefinition, CapabilityRegistry
from orbit.core.permissions.errors import (
    CapabilityRefError,
    CapabilityRegistryError,
    DuplicateCapabilityError,
)
from orbit.core.permissions.refs import parse_capability_ref
from orbit.sdk._host import CapabilitiesProvider
from orbit.sdk.capabilities import CapabilityDefinition as SdkCapabilityDefinition
from orbit.sdk.errors import CapabilityExposeError

__all__ = ["SdkCapabilitiesProvider"]

logger = logging.getLogger("orbit.core.sdkhost.capabilities")

#: Runtime handler of one exposed capability (sync or async).
CapabilityHandler = Callable[[Mapping[str, Any]], Any]


class SdkCapabilitiesProvider(CapabilitiesProvider):
    """Core-side registration of the plugin capabilities (PERM-004)."""

    def __init__(self, registry: CapabilityRegistry, event_bus: EventBus | None) -> None:
        self._registry = registry
        self._event_bus = event_bus
        self._producer = event_bus.create_producer("core.permissions") if event_bus else None
        # Runtime handlers: (plugin_id, ref) → handler. Cleared on withdrawal.
        self._handlers: dict[tuple[str, str], CapabilityHandler] = {}

    # ------------------------------------------------------------- expose --

    def expose_capability(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        handler: CapabilityHandler,
    ) -> str:
        """Register one capability of the **verified** provider (PERM-004).

        The reference is derived Core-side:
        ``<kind>:<plugin-id>:<name>@<major>``. A definition that attempts to
        declare a provider is rejected before any registration.

        Raises:
            CapabilityExposeError: Malformed definition, double
                registration of the same reference, or a failed event
                publication is tolerated (logged) — the registration itself
                is atomic.
        """
        if not isinstance(definition, SdkCapabilityDefinition):
            msg = (
                "ctx.capabilities.expose expects an orbit.sdk.CapabilityDefinition, "
                f"got {type(definition).__name__}"
            )
            raise CapabilityExposeError(msg)
        if definition.provider is not None:
            msg = (
                "A capability definition must not declare a provider (PERM-004); "
                f"got {definition.provider!r} for the verified plugin {plugin_id!r}"
            )
            raise CapabilityExposeError(msg)
        core_definition = CapabilityDefinition(
            kind=definition.kind,
            name=definition.name,
            version=definition.version,
            description=definition.description,
            input_schema=dict(definition.input_schema) if definition.input_schema else None,
            output_schema=dict(definition.output_schema) if definition.output_schema else None,
            idempotent=definition.idempotent,
        )
        try:
            record = self._registry.register(provider_id=plugin_id, definition=core_definition)
        except DuplicateCapabilityError as error:
            msg = (
                f"The capability {error} is already registered (double registration, arch. 06 §3.1)"
            )
            raise CapabilityExposeError(str(error)) from error
        except CapabilityRegistryError as error:
            msg = f"The capability registration of {plugin_id!r} was refused: {error}"
            raise CapabilityExposeError(msg) from error
        self._handlers[(plugin_id, str(record.ref))] = handler
        self._publish(
            f"plugin.{plugin_id}.capability.registered",
            {
                "plugin_id": plugin_id,
                "capability_ref": str(record.ref),
                "kind": record.ref.kind,
                "name": record.ref.name,
                "major": record.ref.major,
                "version": record.version,
            },
        )
        return str(record.ref)

    # ----------------------------------------------------------- withdraw --

    def withdraw_capability(self, plugin_id: str, ref: str) -> None:
        """Withdraw one capability (LC-006, arch. 06 §6). Idempotent: the
        compensation may run the undo of an already-withdrawn registration."""
        try:
            parsed = parse_capability_ref(ref)
        except CapabilityRefError:
            logger.error("Cannot withdraw malformed capability reference %r", ref)
            return
        self._registry.withdraw(parsed)
        self._handlers.pop((plugin_id, ref), None)
        self._publish(
            f"plugin.{plugin_id}.capability.withdrawn",
            {"plugin_id": plugin_id, "capability_ref": ref},
        )

    def withdraw_plugin(self, plugin_id: str) -> None:
        """Withdraw every capability of one plugin (Core compensation
        helper; the ledger undos normally cover each registration)."""
        for record in self._registry.list(provider=plugin_id):
            self.withdraw_capability(plugin_id, str(record.ref))

    # ------------------------------------------------------------ handlers --

    def handler_for(self, ref: str) -> CapabilityHandler | None:
        """Return the runtime handler of one exposed capability (consumed
        by the invocation pipeline of prompt 05-02)."""
        return self._handlers.get((self._provider_id_of(ref), ref))

    @staticmethod
    def _provider_id_of(ref: str) -> str:
        try:
            return parse_capability_ref(ref).provider
        except CapabilityRefError:  # pragma: no cover - defensive
            return ""

    # ------------------------------------------------------------ publishing --

    def _publish(self, event_type: str, data: dict[str, Any]) -> None:
        """Publish one registry event; a bus failure is logged and never
        blocks the registration truth (GLOB-004)."""
        if self._event_bus is None or self._producer is None:
            return
        try:
            self._event_bus.publish_threadsafe(event_type, data, producer=self._producer)
        except (EventBusNotRunningError, InvalidEventPayloadError, UnknownEventTypeError) as error:
            logger.error("Cannot publish %s: %s", event_type, error)
