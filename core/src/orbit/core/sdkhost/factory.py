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
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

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
    SdkSecretsProvider,
    SdkStorageProvider,
    SdkUiProvider,
)
from orbit.core.ui.bridge import UiBridge
from orbit.sdk._host import SdkProviders

if TYPE_CHECKING:
    # Prompt 07-01: the ApiGateway import is typing-only for the same
    # reason — ``orbit.core.api_gateway.gateway`` imports the lifecycle
    # manager, which imports this module at runtime.
    from orbit.core.api_gateway.gateway import ApiGateway
    from orbit.core.config.manager import ConfigurationManager
    from orbit.core.events.bus import EventBus
    from orbit.core.logging.system import LoggingSystem
    from orbit.core.manifest.model import PluginManifest
    from orbit.core.mcp.gateway import McpGateway
    from orbit.core.permissions.capabilities import CapabilityRegistry
    from orbit.core.secrets.manager import SecretsManager
    from orbit.core.storage.manager import StorageManager

    # Prompt 06-02: the ToolManager import is typing-only. Keeping it out
    # of the runtime imports breaks the latent import cycle
    # ``tools/__init__ → tools.manager → sdkhost/__init__ → factory →
    # tools.manager`` of 06-01: ``orbit.core.tools.manager`` is only ever
    # imported *after* the SDK host layer in the bootstrap import order,
    # but the native tools package (06-02) made ``orbit.core.tools`` a
    # reachable first import, which turned the latent cycle into an
    # ``ImportError`` for that entry order.
    from orbit.core.tools.manager import ToolManager

__all__ = ["SdkContextFactory"]


def _declared_major(version: str | None) -> int:
    """The major of one manifest capability version (arch. 05 §2 shows
    ``version: "1"``; a full SemVer is accepted too). A missing or
    malformed version defaults to major 1 — the same default as the SDK
    registration surface (``version="1.0.0"``)."""
    if version is None:
        return 1
    head = version.strip().split(".")[0]
    return int(head) if head.isdigit() else 1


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
        tool_manager: ToolManager | None = None,
        api_gateway: ApiGateway | None = None,
        mcp_gateway: McpGateway | None = None,
        quota_enforcer: QuotaEnforcer | None = None,
        secrets_manager: SecretsManager | None = None,
        notification_center: Any = None,
        action_requests: Any = None,
        view_action_registry: Any = None,
        view_descriptor_registry: Any = None,
    ) -> None:
        self._event_bus = event_bus
        self._configuration = configuration
        self._storage = storage
        self._logging_system = logging_system
        self._storage_provider = SdkStorageProvider(storage)
        # Prompt 08-02: the encrypted secret store (OQ-07/DEC-V25). Without
        # it ``ctx.secrets`` raises CapabilityUnavailable.
        self._secrets_provider = SdkSecretsProvider(secrets_manager)
        # Prompt 09-01: the NotificationCenter behind ``ctx.ui.notify``. None
        # keeps the surface closed (CapabilityUnavailable at use time).
        self._notification_center = notification_center
        # Prompt 09-02: the action-request lifecycle behind
        # ``ctx.ui.notify.request`` / ``.cancel``.
        self._action_requests = action_requests
        # Prompt 15-06: the Core view-action registry behind
        # ``ctx.ui.register_action`` (None keeps the surface closed).
        self._view_action_registry = view_action_registry
        # Prompt 15-07: the Core descriptor registry behind
        # ``ctx.ui.publish_view``. The bootstrap creates the registry after
        # this factory (it needs the UiBridge), then binds it with
        # :meth:`set_view_descriptor_registry`.
        self._view_descriptor_registry = view_descriptor_registry
        self._ui_bridge = ui_bridge
        if self._ui_bridge is None and event_bus is not None:
            self._ui_bridge = UiBridge(event_bus)
        # Prompt 06-01: the quota enforcer is built **once** here (or
        # received pre-built from the bootstrap) and shared by every
        # invocation pipeline wired below — one counter per (consumer,
        # capability ref), never a double count between
        # ``ctx.capabilities`` and ``ctx.tools``.
        self._quota_enforcer = (
            quota_enforcer if quota_enforcer is not None else QuotaEnforcer(quota_options)
        )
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
                quota_enforcer=self._quota_enforcer,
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
        # Prompt 06-01: the ToolManager is the Core-side ``ctx.tools``
        # provider (arch. 07 §3.5). When wired, it resolves the runtime
        # handlers through the same capabilities provider and shares the
        # quota enforcer above; without it the SDK proxy raises
        # CapabilityUnavailable (not wired deployment).
        self._tool_manager = tool_manager
        if self._tool_manager is not None and self._capabilities_provider is not None:
            self._tool_manager.set_capabilities_provider(self._capabilities_provider)
        # Prompt 07-01: the ApiGateway is the Core-side ``ctx.api``
        # provider (arch. 07 §3.4, arch. 10 §3). When wired, it resolves
        # its capability exposure through the same capabilities provider
        # and shares the quota enforcer above; without it the SDK proxy
        # raises CapabilityUnavailable (not wired deployment).
        self._api_gateway = api_gateway
        if self._api_gateway is not None and self._capabilities_provider is not None:
            self._api_gateway.set_capabilities_provider(self._capabilities_provider)
        # Prompt 08-01: the McpGateway is the Core-side ``ctx.mcp`` provider
        # (arch. 07 §3.7, arch. 13). It shares the same capabilities provider
        # and quota enforcer as every other surface.
        self._mcp_gateway = mcp_gateway
        if self._mcp_gateway is not None and self._capabilities_provider is not None:
            self._mcp_gateway.set_capabilities_provider(self._capabilities_provider)

    @property
    def ui_bridge(self) -> UiBridge | None:
        """The Core navigation registry used by this factory."""
        return self._ui_bridge

    @property
    def view_action_registry(self) -> Any:
        """The Core view-action registry wired into ``ctx.ui`` (15-06)."""
        return self._view_action_registry

    def set_view_descriptor_registry(self, registry: Any) -> None:
        """Bind the Core descriptor registry once the bootstrap created it."""
        self._view_descriptor_registry = registry

    @property
    def view_descriptor_registry(self) -> Any:
        """The Core descriptor registry wired into ``ctx.ui`` (15-07)."""
        return self._view_descriptor_registry

    def set_health_observers(
        self,
        *,
        activity: Callable[[str], None] | None = None,
        failure: Callable[..., None] | None = None,
    ) -> None:
        """Wire the HealthMonitor observation hooks (prompt 10-01).

        Wired after the bootstrap created both the factory and the monitor
        (the monitor needs the LifecycleManager, which needs the factory).
        They observe the capability handler executions and never change
        the canonical error of GLOB-003.
        """
        if self._capabilities_provider is not None:
            self._capabilities_provider.set_observers(activity=activity, failure=failure)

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
    def tool_manager(self) -> ToolManager | None:
        """The ToolManager wired as the ``ctx.tools`` provider (prompt
        06-01, arch. 14 §3) — ``None`` keeps the surface closed
        (``CapabilityUnavailable``)."""
        return self._tool_manager

    @property
    def api_gateway(self) -> ApiGateway | None:
        """The ApiGateway wired as the ``ctx.api`` provider (prompt
        07-01, arch. 10 §3) — ``None`` keeps the surface closed
        (``CapabilityUnavailable``)."""
        return self._api_gateway

    @property
    def mcp_gateway(self) -> McpGateway | None:
        """The McpGateway wired as the ``ctx.mcp`` provider (prompt 08-01,
        arch. 13) — ``None`` keeps the surface closed
        (``CapabilityUnavailable``)."""
        return self._mcp_gateway

    @property
    def quota_enforcer(self) -> QuotaEnforcer:
        """The quota enforcer shared by the invocation pipelines (prompt
        06-01: one counter per (consumer, capability ref) across
        ``ctx.capabilities`` and ``ctx.tools``)."""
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
            ui_provider = SdkUiProvider(
                self._ui_bridge,
                self._notification_center,
                self._action_requests,
                view_actions=self._view_action_registry,
                descriptor_registry=self._view_descriptor_registry,
            )
        # Prompt 05-02: the handlers of the capability invocations run on the
        # Core loop (DEC-P02); the loop is running here (activation assembly).
        if self._capabilities_provider is not None:
            self._capabilities_provider.set_host_loop(asyncio.get_running_loop())
        # Prompt 06-01: the tool invocations marshal their handlers onto the
        # same Core loop through the shared pipeline (DEC-P02).
        if self._tool_manager is not None:
            self._tool_manager.set_host_loop(asyncio.get_running_loop())
        # Prompt 07-01: the route invocations run on the same Core loop
        # through the shared capability pipeline (DEC-P02).
        if self._api_gateway is not None:
            self._api_gateway.set_host_loop(asyncio.get_running_loop())
        # Prompt 08-01: MCP invocations run on the same Core loop.
        if self._mcp_gateway is not None:
            self._mcp_gateway.set_host_loop(asyncio.get_running_loop())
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
                permission_manager=self._permission_manager,
            ),
            storage=self._storage_provider,
            events=events_provider,
            resources=SdkResourceProvider(folder),
            lifecycle=SdkLifecycleProvider(self._event_bus),
            ui=ui_provider,
            capabilities=self._capabilities_provider,
            permissions=self._permissions_provider,
            tools=self._tool_manager,
            api=self._api_gateway,
            mcp=self._mcp_gateway,
            secrets=self._secrets_provider,
        )

    def reconcile_ui(self, plugin_id: str) -> None:
        """Run the manifest ↔ registration check after ``on_initialize``."""
        if self._ui_bridge is None:
            return
        self._ui_bridge.reconcile(plugin_id)

    def reconcile_tools(self, plugin_id: str, manifest: PluginManifest) -> None:
        """Run the MANIFEST-001 tool reconciliation after ``on_initialize``
        (prompt 06-01 §8 test 8).

        The **declared but never registered** half is already blocking
        through the generic lifecycle reconciliation; this call surfaces the
        **registered but undeclared** half (warning + event) without
        refusing the activation. No-op when the ToolManager is not wired.
        """
        if self._tool_manager is None:
            return
        declared = tuple(
            capability.name for capability in manifest.capabilities if capability.kind == "tool"
        )
        self._tool_manager.reconcile_configured_tools(plugin_id, declared)

    def reconcile_apis(self, plugin_id: str, manifest: PluginManifest) -> None:
        """Run the MANIFEST-001 api reconciliation after ``on_initialize``
        (prompt 07-01, version-aware per API-VER-001).

        The generic lifecycle reconciliation matches capability **names**;
        this pass adds the major-version precision: an api major declared
        in the manifest but never registered is a **blocking** gap (the
        activation fails and is compensated), a registered major without
        a declaration is signalled (warning + ``core.api.reconciliation``
        event). No-op when the ApiGateway is not wired.
        """
        if self._api_gateway is None:
            return
        declared = tuple(
            (capability.name, _declared_major(capability.version))
            for capability in manifest.capabilities
            if capability.kind == "api"
        )
        self._api_gateway.reconcile_configured_apis(plugin_id, declared)

    def reconcile_mcp(self, plugin_id: str, manifest: PluginManifest) -> None:
        """Run the MANIFEST-001 MCP reconciliation after ``on_initialize``
        (prompt 08-01, arch. 13 §2).

        The manifest declares every MCP entry as a ``kind: mcp`` capability
        named ``<tool|resource|prompt>.<name>``. A declared entry never
        registered is a **blocking** gap; a registered entry without a
        declaration is signalled (warning + event), the same downgrade policy
        as the tool reconciliation of 06-01. No-op when the McpGateway is not
        wired.
        """
        if self._mcp_gateway is None:
            return
        declared = tuple(
            capability.name for capability in manifest.capabilities if capability.kind == "mcp"
        )
        self._mcp_gateway.reconcile_configured_mcp(plugin_id, declared)

    def announce_tool_recommendations(self, plugin_id: str, manifest: PluginManifest) -> None:
        """Publish the manifest ``recommends.tools`` suggestions once the
        plugin is active (prompt 06-01 task 5, arch. 14 §4, CUI-506).

        A suggestion creates no right (PERM-002, ARCH-004): the event only
        feeds the decision screen of prompt 06-03. No-op when the
        ToolManager is not wired or the manifest recommends nothing.
        """
        if self._tool_manager is None or not manifest.recommended_tools:
            return
        self._tool_manager.announce_recommendations(plugin_id, manifest.recommended_tools)
