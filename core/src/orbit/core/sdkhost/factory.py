"""SdkContextFactory — the Core-side construction of ``orbit.sdk`` contexts
(prompt 03-01, ARCH-002: the Core imports the SDK, never the opposite).

The factory assembles, for one activation, the provider bundle that wires
the SDK services onto the Core components (EventBus 01-03,
ConfigurationManager 01-04, LoggingSystem 01-05, StorageManager 01-06). The
LifecycleManager (02-04) calls it at the Initialize step; a ``None`` factory
(the default when the bootstrap does not wire one) yields a context whose
services raise :class:`~orbit.sdk.errors.CapabilityUnavailable` — the
identity and the generic registration mechanism stay fully functional.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

from orbit.core.permissions.audit import AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.quotas import QuotaEnforcer, QuotaOptions
from orbit.core.permissions.requests import AccessRequestRegistry
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.sdkhost.invocation import InvocationOptions
from orbit.core.sdkhost.providers import (
    SdkConfigProvider,
    SdkEventProvider,
    SdkLifecycleProvider,
    SdkLoggerProvider,
    SdkPermissionsProvider,
    SdkResourceProvider,
    SdkStorageProvider,
    SdkUiProvider,
)
from orbit.core.ui.bridge import UiBridge
from orbit.sdk._host import SdkProviders

if TYPE_CHECKING:
    from orbit.core.config.manager import ConfigurationManager
    from orbit.core.events.bus import EventBus
    from orbit.core.logging.system import LoggingSystem
    from orbit.core.manifest.model import PluginManifest
    from orbit.core.permissions.capabilities import CapabilityRegistry
    from orbit.core.storage.manager import StorageManager

__all__ = ["SdkContextFactory"]


class SdkContextFactory:
    """Builds the :class:`~orbit.sdk._host.SdkProviders` bundle of one
    activation from the Core components available to it."""

    def __init__(
        self,
        *,
        event_bus: EventBus | None = None,
        configuration: ConfigurationManager | None = None,
        storage: StorageManager | None = None,
        logging_system: LoggingSystem | None = None,
        ui_bridge: UiBridge | None = None,
        capability_registry: CapabilityRegistry | None = None,
        permission_manager: PermissionManager | None = None,
        audit_log: AuditLog | None = None,
        authorization_registry: AuthorizationRegistry | None = None,
        access_request_registry: AccessRequestRegistry | None = None,
        quota_options: QuotaOptions | None = None,
        invocation_options: InvocationOptions | None = None,
    ) -> None:
        self._event_bus = event_bus
        self._configuration = configuration
        self._storage = storage
        self._logging_system = logging_system
        self._storage_provider = SdkStorageProvider(storage)
        self._ui_bridge = ui_bridge
        if self._ui_bridge is None and event_bus is not None:
            self._ui_bridge = UiBridge(event_bus)
        # Prompt 05-01: the Core-side capability exposure (PERM-004) is
        # wired when the CapabilityRegistry is provided; without it the
        # SDK proxy raises CapabilityUnavailable (not wired deployment).
        # Prompt 05-02: the invocation side (CORE-006 pipeline) is wired
        # only when the PermissionManager is provided too — the invocation
        # surface stays closed rather than bypassing the authorization.
        # Prompt 05-03: the discovery/request/consultation surface is wired
        # only when the authorization truth (grants + requests) is provided
        # as well — the read surface stays closed rather than answering
        # without the checks (ARCH-004).
        self._capabilities_provider = (
            SdkCapabilitiesProvider(
                capability_registry,
                event_bus,
                permission_manager=permission_manager,
                audit_log=audit_log,
                invocation_options=invocation_options,
                authorization_registry=authorization_registry,
                request_registry=access_request_registry,
            )
            if capability_registry is not None
            else None
        )
        # Prompt 05-03: the consultation-only ``ctx.permissions`` view
        # (arch. 07 §3.9, SDK-004) is wired only with the full truth layer.
        self._permissions_provider = (
            SdkPermissionsProvider(
                authorization_registry=authorization_registry,
                permission_manager=permission_manager,
                request_registry=access_request_registry,
            )
            if (
                authorization_registry is not None
                and permission_manager is not None
                and access_request_registry is not None
            )
            else None
        )
        self._permission_manager = permission_manager
        self._quota_enforcer = (
            QuotaEnforcer(quota_options) if quota_options is not None else QuotaEnforcer()
        )

    @property
    def ui_bridge(self) -> UiBridge | None:
        """The Core navigation registry used by this factory."""
        return self._ui_bridge

    @property
    def capabilities_provider(self) -> SdkCapabilitiesProvider | None:
        """The Core-side capability provider (runtime handlers of the
        exposed capabilities; invocation pipeline of prompt 05-02)."""
        return self._capabilities_provider

    @property
    def permission_manager(self) -> PermissionManager | None:
        """The PermissionManager wired into the providers (prompt 05-02)."""
        return self._permission_manager

    @property
    def permissions_provider(self) -> SdkPermissionsProvider | None:
        """The Core-side consultation provider of ``ctx.permissions``
        (prompt 05-03, arch. 07 §3.9)."""
        return self._permissions_provider

    @property
    def quota_enforcer(self) -> QuotaEnforcer:
        """The quota enforcer used by the event publication encadrement."""
        return self._quota_enforcer

    def create_providers(
        self, *, plugin_id: str, manifest: PluginManifest, folder: Path
    ) -> SdkProviders:
        """Assemble the providers of one activation (identity comes from the
        LifecycleManager; the config metadata comes from the manifest).

        Args:
            plugin_id: Immutable plugin identifier (manifest ``id``).
            manifest: The validated manifest of this activation.
            folder: The plugin source folder (``assets/`` lives inside).
        """
        schema_path: Path | None = None
        if manifest.config_schema_path:
            candidate = folder / manifest.config_schema_path
            if candidate.is_file():
                schema_path = candidate
        ui_provider = None
        if self._ui_bridge is not None:
            self._ui_bridge.prepare_plugin(plugin_id, manifest)
            ui_provider = SdkUiProvider(self._ui_bridge)
        # Prompt 05-02: the handlers of the capability invocations run on the
        # Core loop (DEC-P02); the loop is running here (activation assembly).
        if self._capabilities_provider is not None:
            self._capabilities_provider.set_host_loop(asyncio.get_running_loop())
        # Authorization of the event surfaces: the PermissionManager wired by
        # the bootstrap (prompt 05-02). Without it the events provider is not
        # handed to the context at all: no event surface may exist without
        # its authorization check (ARCH-004).
        events_provider = (
            SdkEventProvider(self._event_bus, self._permission_manager)
            if self._permission_manager is not None
            else None
        )
        return SdkProviders(
            logger=SdkLoggerProvider(self._logging_system),
            config=SdkConfigProvider(
                self._configuration,
                defaults=manifest.config_defaults or {},
                schema_path=schema_path,
                plugin_id=plugin_id,
                host_loop=asyncio.get_running_loop(),
            ),
            storage=self._storage_provider,
            events=events_provider,
            resources=SdkResourceProvider(folder),
            lifecycle=SdkLifecycleProvider(self._event_bus),
            ui=ui_provider,
            capabilities=self._capabilities_provider,
            permissions=self._permissions_provider,
        )

    def reconcile_ui(self, plugin_id: str) -> None:
        """Run the manifest ↔ registration check after ``on_initialize``."""
        if self._ui_bridge is None:
            return
        self._ui_bridge.reconcile(plugin_id)
