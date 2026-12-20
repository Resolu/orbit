"""Orbit Core bootstrap: application state machine and startup/shutdown
sequence (prompts 01-02 and 01-04, architecture 02 §4.1).

The bootstrap owns the single asyncio loop usage model (DEC-P02): every
component is a :class:`orbit.core.services.Service` started/stopped by the
service registry. Orbit becomes responsive (``running``) as soon as the Core
HTTP server answers, without waiting for components that do not exist yet or,
later, for plugins (GLOB-004). Blocking failures are the HTTP server itself
and an invalid configuration (CFG-001, prompt 01-04): the configuration is
loaded and validated **before** any component is constructed, so no component
can read an unvalidated configuration.

Since prompt 01-04 the server bind address and the shutdown timeout are no
longer constructor constants: they come from ``<orbit-home>/config/orbit.toml``
(merged defaults < file < overrides, DEC-P06); the constructor only accepts
the ``overrides`` layer (used by tests and tooling).
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable, Mapping
from enum import StrEnum
from pathlib import Path
from typing import Any

from orbit.core.api.keys import ApiKeyStore
from orbit.core.api.service import CoreAdminApi
from orbit.core.api_gateway.gateway import ApiGateway
from orbit.core.config.errors import ConfigurationError
from orbit.core.config.manager import ConfigurationManager
from orbit.core.defaults import (
    DEFAULT_ACTION_REQUEST_EXPIRATION_INTERVAL_SECONDS,
    DEFAULT_HTTP_START_TIMEOUT_SECONDS,
    DEFAULT_PLUGINS_STOP_TIMEOUT_SECONDS,
    DEFAULT_PORT,
)
from orbit.core.events.bus import EventBus
from orbit.core.health import HealthMonitor
from orbit.core.http.server import CoreHttpServer
from orbit.core.http.static_ui import resolve_web_dir
from orbit.core.logging.system import LoggingSystem
from orbit.core.mcp.consumption import McpConsumptionManager
from orbit.core.mcp.gateway import McpGateway
from orbit.core.notifications import ActionRequestManager, NotificationCenter
from orbit.core.paths import OrbitPaths
from orbit.core.permissions.audit import AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry
from orbit.core.permissions.availability import CapabilityAvailabilityWatcher
from orbit.core.permissions.capabilities import CapabilityRegistry
from orbit.core.permissions.manager import PermissionManager, PermissionOptions
from orbit.core.permissions.quotas import QuotaEnforcer
from orbit.core.permissions.requests import AccessRequestRegistry
from orbit.core.plugins.installation.pipeline import InstallationPipeline
from orbit.core.plugins.installation.watcher import InstallationWatcher
from orbit.core.plugins.lifecycle.manager import LifecycleManager
from orbit.core.plugins.loader.loader import PluginLoader
from orbit.core.plugins.manager.manager import PluginManager
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.runtime.manager import RuntimeManager
from orbit.core.sdkhost.factory import SdkContextFactory
from orbit.core.secrets.manager import SecretsManager
from orbit.core.security.identity import IdentityTokenRegistry
from orbit.core.services import ServiceRegistry, ServiceState
from orbit.core.storage.manager import StorageManager
from orbit.core.tools.manager import ToolManager
from orbit.core.tools.native import register_native_tools
from orbit.core.tools.registry import ToolRegistry
from orbit.core.ui.bridge import UiBridge
from orbit.core.ui.descriptors import ViewDescriptorRegistry
from orbit.core.ui.view_actions import ViewActionDispatcher, ViewActionRegistry
from orbit.core.ui.web_assets import WebSessionRegistry, core_public_origin

logger = logging.getLogger("orbit.core.app")

#: Locales served by the plugin i18n catalogue endpoint (I18N-001: the
#: reference locale is ``en``; the descriptor carries its own ``locale``).
_PLUGIN_I18N_FILE = "assets/i18n/{locale}.json"


def _plugin_i18n_catalog_loader(
    plugins_dir: Path,
) -> Callable[[str, str], dict[str, str] | None]:
    """Build the i18n catalogue loader of the plugin-view contract.

    The loader reads ``assets/i18n/<locale>.json`` **from the plugin
    folder** (data only, never imported code — SEC-006) and returns
    ``None`` when the plugin or the locale file does not exist.
    """

    def load(plugin_id: str, locale: str) -> dict[str, str] | None:
        if not plugin_id or any(sep in plugin_id for sep in ("/", "\\", "..")):
            return None
        if not locale or any(sep in locale for sep in ("/", "\\", "..")):
            return None
        catalog_path = plugins_dir / plugin_id / _PLUGIN_I18N_FILE.format(locale=locale)
        try:
            with catalog_path.open("r", encoding="utf-8") as stream:
                catalog = json.load(stream)
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(catalog, dict):
            return None
        return {
            str(key): str(value)
            for key, value in catalog.items()
            if isinstance(key, str) and isinstance(value, str)
        }

    return load


class AppState(StrEnum):
    """Lifecycle state of the whole application, exposed by /api/core/health."""

    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"


_ALLOWED_TRANSITIONS: dict[AppState, frozenset[AppState]] = {
    AppState.STOPPED: frozenset({AppState.STARTING}),
    AppState.STARTING: frozenset({AppState.RUNNING, AppState.FAILED}),
    AppState.RUNNING: frozenset({AppState.STOPPING}),
    AppState.STOPPING: frozenset({AppState.STOPPED, AppState.FAILED}),
    AppState.FAILED: frozenset({AppState.STARTING, AppState.STOPPING}),
}


class OrbitStateError(RuntimeError):
    """Raised on an invalid application state transition (internal error)."""


class OrbitStartupError(RuntimeError):
    """Raised when a blocking failure aborts the startup (e.g. the HTTP server)."""


class ApplicationState:
    """Simple state machine: ``starting → running → stopping → stopped``.

    ``failed`` marks a startup failure; a restart from ``failed`` is allowed.
    Every accepted transition is journaled; an invalid transition raises
    :class:`OrbitStateError`.
    """

    def __init__(self) -> None:
        self._state = AppState.STOPPED

    @property
    def value(self) -> AppState:
        return self._state

    def transition(self, target: AppState) -> None:
        """Move to ``target`` if the transition is allowed, and journal it.

        Raises:
            OrbitStateError: If the transition is not allowed.
        """
        if target not in _ALLOWED_TRANSITIONS[self._state]:
            msg = f"Invalid application state transition: {self._state.value} -> {target.value}"
            raise OrbitStateError(msg)
        logger.info("Application state: %s -> %s", self._state.value, target.value)
        self._state = target


class OrbitApp:
    """The Orbit Core application.

    Owns the resolved paths, the service registry and the startup/shutdown
    sequence. Components register on the registry; the HTTP server is
    registered and started first so that Orbit is responsive before anything
    else (GLOB-004, arch. 02 §4.1).
    """

    def __init__(
        self,
        paths: OrbitPaths,
        *,
        overrides: Mapping[str, Any] | None = None,
        http_start_timeout_seconds: float = DEFAULT_HTTP_START_TIMEOUT_SECONDS,
    ) -> None:
        self._paths = paths
        self._overrides: dict[str, Any] = dict(overrides) if overrides else {}
        self._http_start_timeout = http_start_timeout_seconds
        self._state = ApplicationState()
        self._registry = ServiceRegistry()
        self._pipeline: InstallationPipeline | None = None
        self._admin_api: CoreAdminApi | None = None
        self._sdk_context_factory: SdkContextFactory | None = None
        #: Prompt 04-11: set by the settings page "restart" action; the CLI
        #: waits on it alongside the signal stop event, then re-execs.
        self._restart_requested = asyncio.Event()

    @property
    def state(self) -> AppState:
        return self._state.value

    @property
    def restart_requested(self) -> asyncio.Event:
        """Event set when the administration API asks for a restart (04-11)."""
        return self._restart_requested

    def request_restart(self) -> None:
        """Schedule a graceful restart (prompt 04-11, ui 14 §2).

        The event is set shortly after the API response is written so the
        client receives the acceptance before the HTTP server stops.
        """
        loop = asyncio.get_running_loop()
        loop.call_later(0.5, self._restart_requested.set)

    @property
    def registry(self) -> ServiceRegistry:
        """The service registry; future components register here before start."""
        return self._registry

    @property
    def configuration(self) -> ConfigurationManager:
        """The registered ConfigurationManager (registered by prompt 01-04)."""
        return self._registry.get(ConfigurationManager)

    @property
    def logging_system(self) -> LoggingSystem:
        """The registered LoggingSystem (prompt 01-05, arch. 03 §6)."""
        return self._registry.get(LoggingSystem)

    @property
    def storage(self) -> StorageManager:
        """The registered StorageManager (prompt 01-06, arch. 03 §1)."""
        return self._registry.get(StorageManager)

    @property
    def plugin_registry(self) -> PluginRegistry:
        """The registered PluginRegistry (prompt 02-02, arch. 03 §1/11 §1)."""
        return self._registry.get(PluginRegistry)

    @property
    def plugin_loader(self) -> PluginLoader:
        """The registered PluginLoader (prompt 02-03, arch. 03 §1)."""
        return self._registry.get(PluginLoader)

    @property
    def lifecycle_manager(self) -> LifecycleManager:
        """The registered LifecycleManager (prompt 02-04, arch. 06)."""
        return self._registry.get(LifecycleManager)

    @property
    def installation_pipeline(self) -> InstallationPipeline:
        """The installation pipeline (prompt 02-05, arch. 08) — a collaborator
        of the watcher, not a service (no background work of its own)."""
        assert self._pipeline is not None
        return self._pipeline

    @property
    def installation_watcher(self) -> InstallationWatcher:
        """The registered InstallationWatcher (prompt 02-05, arch. 08 §2)."""
        return self._registry.get(InstallationWatcher)

    @property
    def sdk_context_factory(self) -> SdkContextFactory | None:
        """The SdkContextFactory wired by the bootstrap (prompt 03-01) —
        exposes the UiBridge the admin API projects (prompt 04-04)."""
        return self._sdk_context_factory

    @property
    def admin_api(self) -> CoreAdminApi | None:
        """The registered CoreAdminApi (prompt 04-04), ``None`` before start."""
        return self._admin_api

    @property
    def loopback_token(self) -> str:
        """The loopback token of the admin API (prompt 04-04, DEC-V23).

        Raises:
            ServiceNotFoundError: Before the first successful start.
        """
        admin = self._registry.get(CoreAdminApi)
        return admin.loopback_token

    @property
    def plugin_manager(self) -> PluginManager:
        """The registered PluginManager (prompt 02-06, arch. 03 §8) — the
        single administration entry point of the UI/CLI (never a plugin,
        ARCH-002)."""
        return self._registry.get(PluginManager)

    @property
    def tool_registry(self) -> ToolRegistry:
        """The registered ToolRegistry (prompt 06-01, arch. 14 §3)."""
        return self._registry.get(ToolRegistry)

    @property
    def tool_manager(self) -> ToolManager:
        """The registered ToolManager (prompt 06-01, arch. 14 §3)."""
        return self._registry.get(ToolManager)

    @property
    def api_gateway(self) -> ApiGateway:
        """The registered ApiGateway (prompt 07-01, arch. 10 §3/§4)."""
        return self._registry.get(ApiGateway)

    @property
    def mcp_gateway(self) -> McpGateway:
        """The registered McpGateway (prompt 08-01, arch. 13)."""
        return self._registry.get(McpGateway)

    @property
    def http_app(self) -> object:
        """The FastAPI application served by the Core (for tests and tooling)."""
        return self._registry.get(CoreHttpServer).app

    def current_state(self) -> str:
        """Application state as a plain string (health snapshot provider API)."""
        return self._state.value.value

    def component_states(self) -> dict[str, str]:
        """State of every registered component, keyed by name."""
        return self._registry.states()

    async def start(self) -> None:
        """Run the startup sequence (prompts 01-02 §5.5, 01-04 §5.7, 01-05 §5.9).

        Sequence: path resolution/directories → configuration load/validation
        (CFG-001: an invalid configuration aborts the startup here, before any
        component is constructed) → LoggingSystem (prompt 01-05, registered
        and started **first**: every subsequent log flows through it) → HTTP
        server + event bus + configuration manager → later components
        (storage, plugin system). Orbit turns ``running`` as soon as the HTTP
        server is up, without waiting for the components that do not exist
        yet.

        Raises:
            OrbitPathError: If the Orbit directories cannot be prepared.
            OrbitStartupError: On a blocking failure: the HTTP server itself,
                or an invalid configuration (CFG-001).
        """
        self._state.transition(AppState.STARTING)
        server: CoreHttpServer | None = None
        try:
            self._paths.ensure_directories()
            # --- Configuration first (prompt 01-04, arch. 02 §4.1): validated
            # --- before any component is constructed (CFG-001).
            config_manager = ConfigurationManager(self._paths, overrides=self._overrides)
            config_manager.load()
            config = config_manager.get_global()
            # --- Logging first (prompt 01-05, arch. 02 §4.1: the LoggingSystem
            # --- is initialised before the other components so that every
            # --- startup/shutdown log of 01-02+ flows through it). The config
            # --- is already loaded and validated at this point (CFG-001).
            logging_system = LoggingSystem(
                self._paths,
                level=config.logs.level,
                retention_days=config.logs.retention_days,
            )
            event_bus = EventBus(subscriber_queue_size=config.events.subscriber_buffer)
            config_manager.set_event_bus(event_bus)
            server = CoreHttpServer(
                self,
                host=config.server.host,
                port=config.server.port,
                start_timeout=self._http_start_timeout,
                # Static web UI build served by the Core (prompt 13-01,
                # DEC-T04): <orbit-home>/web by default, ORBIT_WEB_DIR wins.
                ui_web_dir=resolve_web_dir(self._paths.home),
            )
            self._registry.register(logging_system)  # prompt 01-05 (arch. 03 §6)
            self._registry.register(server)
            self._registry.register(event_bus)  # prompt 01-03 (DEC-P04)
            self._registry.register(config_manager)  # prompt 01-04 (DEC-P06)
            # --- Component anchor points (registered here by later prompts,
            # --- in the documented startup order of arch. 02 §4.1) ---------
            # 1. storage        — prompt 01-06 (StorageManager, DEC-P05):
            #    registered last, i.e. started after configuration and logs
            #    and before the consumer components/plugins. Its failure is
            #    **blocking** (checked after start_all below): the internal
            #    base is the single source of truth (DEC-P09) — a failed or
            #    ambiguous migration must never let the Core run.
            # 2. plugin-registry — prompt 02-02 (PluginRegistry, arch. 11 §1):
            #    persistent inventory of the installed plugins and of their
            #    states (DEC-P09), consuming the storage layer only (CORE-003);
            #    its startup resolves the residual transient states left by a
            #    crash (arch. 06 §1.2).
            # 3. plugin-loader — prompt 02-03 (PluginLoader, arch. 03 §1):
            #    scan of the plugins directory, manifest validation, controlled
            #    import, single factory call, unload (arch. 06 §3.1/§3.2); it
            #    never runs the lifecycle transitions (prompt 02-04).
            # 4. lifecycle-manager — prompt 02-04 (LifecycleManager, arch. 06):
            #    the only driver of the plugin state transitions (LC-002),
            #    started before the installation watcher (prompt 02-05, arch.
            #    02 §4.1) so the LC-009 gate is in place when the watcher
            #    triggers the initial inventory.
            # 5. installation-watcher — prompt 02-05 (InstallationWatcher,
            #    arch. 08 §2): detection + normalisation + anti-rebond +
            #    LC-009 deferral; its start triggers the initial inventory of
            #    the folders present (same pipeline, no FS event), in the
            #    background — Orbit stays responsive before the plugins are
            #    active (GLOB-004).
            storage = StorageManager(self._paths.home)
            self._registry.register(storage)
            # Prompt 05-01 (phase 05): the permission truth layer — the
            # append-only AuditLog, the CapabilityRegistry (active
            # inventory) and the AuthorizationRegistry (grants), the three
            # decoupled registers of DEC-V13, each consuming the storage
            # layer only (CORE-003). The grant changes are published on the
            # bus (``core.grant.changed``) through an injected callback: the
            # registry itself never imports the EventBus (CORE-003).
            audit_log = AuditLog(storage)
            self._registry.register(audit_log)
            # 15-10: plugin configuration saves are audited (principal, plugin,
            # changed keys, outcome) in the same append-only journal.
            config_manager.set_audit_log(audit_log)
            capability_registry = CapabilityRegistry(storage)
            self._registry.register(capability_registry)
            grant_producer = event_bus.create_producer("core.authorization")

            def _publish_grant_change(grant: Any, action: str) -> None:
                event_bus.publish_threadsafe(
                    "core.grant.changed",
                    {
                        "grant_id": grant.grant_id,
                        "consumer": grant.consumer,
                        "provider": grant.provider,
                        "capability": grant.capability,
                        "state": grant.state.value,
                        "action": action,
                    },
                    producer=grant_producer,
                )

            authorization_registry = AuthorizationRegistry(
                storage, audit_log, on_change=_publish_grant_change
            )
            self._registry.register(authorization_registry)
            # Prompt 05-02 (phase 05): the PermissionManager — the
            # authorization evaluation engine (arch. 03 §3/§4). It **stores
            # nothing**: every check() re-reads the grants (PERM-003/CAP-005)
            # and applies the default policy of arch. 12 §3 with its
            # documented exceptions; every decision is audited (PERM-007).
            permission_manager = PermissionManager(
                capability_registry=capability_registry,
                authorization_registry=authorization_registry,
                audit_log=audit_log,
                # Prompt 06-02: the configured safe list of the native tools
                # (arch. 12 §3) — the trivial clock/JSON tools of the
                # ``core`` provider are auto-accepted for every consumer;
                # everything else stays refused by default (PERM-001).
                options=PermissionOptions(
                    safe_native_tools=frozenset(config.tools.safe_native_tools)
                ),
            )
            self._registry.register(permission_manager)
            # Prompt 05-03 (phase 05): the AccessRequestRegistry — the
            # persisted access requests (arch. 11 §4). The request state
            # lives here (orbit.db), never in the notification system.
            # **Degraded notification variant** (prompt 05-03 task 4): the
            # NotificationCenter of phase 09 (UI-EVOL-01) is not delivered
            # yet, so the user notification is the ``core.access.request.
            # created`` EventBus publication below plus the persisted
            # request; prompt 09-02 will replace this provisional path (the
            # AuthorizationRegistry/AccessRequestRegistry stay the source of
            # truth in any case). Like the grants, the publications go
            # through injected callbacks: the registry never imports the
            # EventBus (CORE-003).
            access_producer = event_bus.create_producer("core.access")

            def _publish_request_created(request: Any) -> None:
                event_bus.publish_threadsafe(
                    "core.access.request.created",
                    {
                        "request_id": request.request_id,
                        "consumer": request.consumer,
                        "capability": request.capability,
                        "reason": request.reason,
                        "created_at": request.created_at,
                    },
                    producer=access_producer,
                )

            def _publish_request_decided(request: Any) -> None:
                event_bus.publish_threadsafe(
                    "core.access.request.decided",
                    {
                        "request_id": request.request_id,
                        "consumer": request.consumer,
                        "capability": request.capability,
                        "decision": request.state.value,
                        "decided_by": request.decided_by or "",
                        "grant_id": request.grant_id,
                    },
                    producer=access_producer,
                )

            access_request_registry = AccessRequestRegistry(
                storage,
                audit_log,
                capability_registry,
                authorization_registry,
                on_created=_publish_request_created,
                on_decided=_publish_request_decided,
            )
            self._registry.register(access_request_registry)
            # Arch. 11 §6: Pause → inventoried but not invokable; the
            # adapter drives the availability from the plugin state events.
            self._registry.register(CapabilityAvailabilityWatcher(event_bus, capability_registry))
            # Prompt 06-01 (phase 06): the tool system — ToolRegistry (the
            # inventory of the tool-specific contract fields: risk, forced
            # audit, default timeout; CORE-003: storage only) and
            # ToolManager (the access engine: registration on behalf of
            # the verified provider, discovery with the caller's
            # authorization state, CORE-006 invocation delegated to the
            # PermissionManager and the shared capability pipeline — never
            # re-implemented). One quota enforcer is shared with the
            # capability pipeline below: one counter per (consumer,
            # capability ref) between ``ctx.capabilities`` and
            # ``ctx.tools``.
            tool_registry = ToolRegistry(storage)
            self._registry.register(tool_registry)
            shared_quota_enforcer = QuotaEnforcer()
            tool_manager = ToolManager(
                tool_registry=tool_registry,
                capability_registry=capability_registry,
                permission_manager=permission_manager,
                audit_log=audit_log,
                request_registry=access_request_registry,
                event_bus=event_bus,
                quota_enforcer=shared_quota_enforcer,
            )
            self._registry.register(tool_manager)
            plugin_registry = PluginRegistry(storage)
            self._registry.register(plugin_registry)
            # Prompt 07-01 (phase 07): the ApiGateway — the Core dispatch
            # table of the plugin routes (API-RT-001) and the Core-side
            # ``ctx.api`` provider (arch. 07 §3.4). It consumes the
            # permission truth layer and the plugin registry (the state
            # gate), exposes every surface through the same generic
            # capability mechanism as the tools (06-01) and shares the
            # single quota enforcer — one counter per (consumer,
            # capability ref) across every invocation surface.
            api_gateway = ApiGateway(
                capability_registry=capability_registry,
                permission_manager=permission_manager,
                audit_log=audit_log,
                plugin_registry=plugin_registry,
                event_bus=event_bus,
                quota_enforcer=shared_quota_enforcer,
            )
            self._registry.register(api_gateway)
            # Prompt 08-01 (phase 08): the McpGateway — the MCP exposure
            # adapter (arch. 13 §1-§3). It aggregates the MCP entries of the
            # active plugins behind the single ``orbit-mcp`` identity
            # (MCP-002), filters the discovery through the same
            # PermissionManager grants (MCP-001: no second authorization
            # model), routes the invocations through the shared capability
            # pipeline and opens **no port** (GLOB-001): the stdio transport
            # is served by ``orbit.core.mcp.server`` when a client launches
            # it. It shares the single quota enforcer of every surface.
            # Prompt 08-02: the consumption half owns the external MCP
            # server processes (one per plugin session, never shared),
            # reuses the subprocess rlimits of 03-05 and stops them at the
            # plugin Stop. The encrypted secret store (OQ-07/DEC-V25) keeps
            # the values out of the configuration and the logs.
            # Prompt 11-01 (DEC-P08): one process-wide identity token
            # registry shared by the lifecycle (emission/revocation) and the
            # IPC layer. The token never reaches the plugin SDK surface.
            identity_registry = IdentityTokenRegistry()
            secrets_manager = SecretsManager(storage, audit_log=audit_log)
            self._registry.register(secrets_manager)
            mcp_consumption = McpConsumptionManager(
                permission_manager=permission_manager,
                authorization_registry=authorization_registry,
                audit_log=audit_log,
                event_bus=event_bus,
                storage=storage,
            )
            self._registry.register(mcp_consumption)
            mcp_gateway = McpGateway(
                capability_registry=capability_registry,
                permission_manager=permission_manager,
                audit_log=audit_log,
                plugin_registry=plugin_registry,
                authorization_registry=authorization_registry,
                event_bus=event_bus,
                quota_enforcer=shared_quota_enforcer,
                consumption_manager=mcp_consumption,
            )
            self._registry.register(mcp_gateway)
            # The HTTP boundary resolves the gateway at request time
            # (GLOB-004, the same pattern as the admin API below).
            server.app.state.api_gateway = api_gateway
            # Prompt 09-01 (UI-EVOL-01): the NotificationCenter — the generic
            # Core mechanism of Core/plugins → human messages. It persists in
            # orbit.db (UI-DEC-P07), dispatches on the EventBus (the /api/core/
            # events channel of 04-04 carries the notifications in real time)
            # and owns the anti-spam aggregation and the configurable
            # retention (CUI-1307/1315). Registered before the SDK factory so
            # ``ctx.ui.notify`` is wired on every activation.
            notification_center = NotificationCenter(
                storage,
                event_bus,
                retention_days=config.notifications.retention_days,
                aggregation_window_seconds=(config.notifications.aggregation_window_seconds),
                source_quota_per_window=config.notifications.source_quota_per_window,
            )
            self._registry.register(notification_center)
            # Prompt 09-02 (UI-EVOL-02, ui 13 §4/§5/§8): the action-request
            # lifecycle owner. It shares the UiBridge registry (target
            # validation), consults the PermissionManager for the declared view
            # permission, reads the plugin state for the persistent relay and
            # audits every human decision in the append-only AuditLog.
            ui_bridge = UiBridge(event_bus)
            # Prompt 15-06: handlers of the descriptor ``invoke`` actions.
            # The registry is a Core service (lifecycle cleanup) consumed by
            # both the in-process SDK provider and the subprocess Host Agent
            # bridge; the dispatcher frames the HTTP invocation. The stale
            # guard reads the authoritative plugin registry state (arch. 06
            # §7 restart reconcile vs. arch. 03 §5 async delivery).
            view_actions = ViewActionRegistry(
                event_bus,
                ui_bridge=ui_bridge,
                plugin_state=lambda plugin_id: (
                    record.state.value
                    if (record := plugin_registry.get(plugin_id)) is not None
                    else None
                ),
            )
            action_requests = ActionRequestManager(
                storage,
                notification_center,
                event_bus,
                ui_bridge=ui_bridge,
                permission_checker=lambda consumer, capability: (
                    permission_manager.check(consumer, capability).allowed
                ),
                plugin_active=lambda plugin_id: (
                    (record := plugin_registry.get(plugin_id)) is not None
                    and record.state in {PluginState.ACTIVE, PluginState.DEGRADED}
                ),
                audit_log=audit_log,
                expiration_interval=DEFAULT_ACTION_REQUEST_EXPIRATION_INTERVAL_SECONDS,
            )
            self._registry.register(action_requests)
            loader = PluginLoader(self._paths.plugins_dir, plugin_registry)
            self._registry.register(loader)
            # Prompt 03-01: the SdkContextFactory assembles the orbit.sdk
            # providers of every activation (ARCH-002 — the Core imports the
            # SDK, never the opposite).
            sdk_context_factory = SdkContextFactory(
                event_bus=event_bus,
                configuration=config_manager,
                storage=storage,
                logging_system=logging_system,
                capability_registry=capability_registry,
                permission_manager=permission_manager,
                audit_log=audit_log,
                authorization_registry=authorization_registry,
                access_request_registry=access_request_registry,
                tool_manager=tool_manager,
                api_gateway=api_gateway,
                mcp_gateway=mcp_gateway,
                quota_enforcer=shared_quota_enforcer,
                secrets_manager=secrets_manager,
                notification_center=notification_center,
                ui_bridge=ui_bridge,
                action_requests=action_requests,
                view_action_registry=view_actions,
            )
            self._sdk_context_factory = sdk_context_factory
            # Prompt 03-05: the RuntimeManager owns the satellite Host Agent
            # processes; the LifecycleManager delegates the lifecycle dialogue
            # to it for manifests declaring runtime.mode: subprocess (RT-001).
            runtime_manager = RuntimeManager(
                event_bus,
                configuration=config_manager,
                context_factory=sdk_context_factory,
            )
            self._registry.register(runtime_manager)
            lifecycle = LifecycleManager(
                plugin_registry,
                loader,
                event_bus,
                configuration=config_manager,
                context_factory=sdk_context_factory,
                runtime_manager=runtime_manager,
                storage=storage,
                mcp_consumption=mcp_consumption,
                identity_registry=identity_registry,
            )
            self._registry.register(lifecycle)
            # Prompt 10-01 (phase 10): the HealthMonitor supervises the
            # plugins (policies, incidents, restart/auto-disable, bounded
            # persistent history) and exposes their health. It never mutates
            # a plugin state itself: every restart/disable goes through the
            # LifecycleManager above (LC-002, MON-001/002). Registered after
            # the lifecycle manager and before the API that projects it.
            health_monitor = HealthMonitor(
                plugin_registry=plugin_registry,
                lifecycle=lifecycle,
                loader=loader,
                event_bus=event_bus,
                storage=storage,
                notification_center=notification_center,
                configuration=config_manager,
                scheduler_interval=config.health.scheduler_interval_seconds,
                check_timeout=config.health.check_timeout_seconds,
                loop_lag_threshold=config.health.loop_lag_threshold_seconds,
                history_limit=config.health.history_limit,
            )
            self._registry.register(health_monitor)
            # The HealthMonitor observes the capability handler executions
            # (exceptions/timeouts of GLOB-003, implicit heartbeat) through
            # the shared invocation pipeline of the SDK factory.
            sdk_context_factory.set_health_observers(
                activity=health_monitor.record_activity,
                failure=health_monitor.record_handler_failure,
            )
            pipeline = InstallationPipeline(
                registry=plugin_registry,
                loader=loader,
                lifecycle=lifecycle,
                storage=storage,
                plugins_dir=self._paths.plugins_dir,
                configuration=config_manager,
                # OQ-04(b)/DEC-V22: the installation fingerprint (folder content
                # + declared packages) is journalised in the append-only log.
                audit_log=audit_log,
            )
            self._pipeline = pipeline
            # PERM-006 (prompt 05-01): the uninstallation suspends the
            # consumer's grants (never deletes them) — the hook announced by
            # prompt 02-05, wired to the AuthorizationRegistry.
            pipeline.grant_suspension_hook = authorization_registry.suspend_consumer_grants
            self._registry.register(
                InstallationWatcher(
                    self._paths.plugins_dir,
                    pipeline.handle_change,
                    transition_gate=lifecycle.is_transition_in_progress,
                    startup_scan=pipeline.reconcile_missing_folders,
                )
            )
            # 6. plugin-manager — prompt 02-06 (PluginManager, arch. 03 §8):
            #    the single administration entry point of the UI/CLI (never
            #    a plugin, ARCH-002); a pure facade — it delegates every
            #    transition to the LifecycleManager (LC-002) and the
            #    uninstallation/purge sequences to the installation pipeline
            #    (arch. 08 §6), and reads the components of truth only.
            self._registry.register(PluginManager(plugin_registry, lifecycle, pipeline, event_bus))
            # 7. core-admin-api — prompt 04-04 (CoreAdminApi, arch. 10
            #    §4/§8/§9/§10bis): the /api/core/* administration surface of
            #    the Core UI (loopback token, common error format, the
            #    /api/core/events WebSocket). A pure projection: it reads
            #    the components of truth (PluginManager facade, UiBridge,
            #    EventBus) and never mirrors their state.
            admin_api = CoreAdminApi(
                home=self._paths.home,
                plugin_manager=self._registry.get(PluginManager),
                event_bus=event_bus,
                ui_bridge=sdk_context_factory.ui_bridge,
                plugins_data_dir=storage.paths.plugins_data_dir,
                authorization_registry=authorization_registry,
                access_request_registry=access_request_registry,
                # Prompt 05-04: the permission-truth collaborators behind the
                # /permissions page endpoints (grants, audit, no-cache check).
                capability_registry=capability_registry,
                audit_log=audit_log,
                permission_manager=permission_manager,
                # Prompt 06-01: the tool manager behind the /tools
                # recommendations endpoint and the risk markers of the
                # tool capabilities (arch. 14 §4/§5).
                tool_manager=tool_manager,
                # Prompt 06-03: the tool registry (read-only) behind the
                # /tools catalogue/detail endpoints — the tool-specific
                # contract fields of arch. 14 §2 (risk, forced audit,
                # default timeout).
                tool_registry=tool_registry,
                # Prompt 08-03: the MCP gateway and its consumption half
                # behind the /mcp page (read projections + the confirmed
                # session actions). The gateway behaviour itself is never
                # redefined here.
                mcp_gateway=mcp_gateway,
                mcp_consumption=mcp_consumption,
                # Prompt 04-11: the settings page reads/writes the active
                # configuration (CFG-001/CFG-002) and reports the resolved
                # directories; the restart action asks this application.
                configuration=config_manager,
                plugins_dir=self._paths.plugins_dir,
                restart_callback=self.request_restart,
                log_retention_days=config.logs.retention_days,
                # Prompt 07-02: named external API keys (OQ-05/DEC-V23) over
                # the Core database. The storage is provisional until the
                # encrypted secret store of prompt 11-01 (only a one-way hash
                # is persisted, so a dump never leaks a usable key).
                api_key_store=ApiKeyStore(storage),
                # Prompt 09-01: the NotificationCenter behind the
                # /notifications administration endpoints.
                notification_center=notification_center,
                action_request_manager=action_requests,
                # Prompt 10-01: the HealthMonitor behind the health endpoints.
                health_monitor=health_monitor,
            )
            self._admin_api = admin_api
            self._registry.register(admin_api)
            server.app.state.core_admin_api = admin_api
            # 8. view descriptors — prompts 03-06 §5.2 / 04-07: Core-side
            #    registry of the declarative orbit.view/1 descriptors,
            #    validated against the embedded schema and served by the
            #    /api/plugins/{id}/ui/* contract. Data only: no rendering
            #    ever happens here (CUI-1508, DEC-T10/DEC-J02).
            view_descriptors = ViewDescriptorRegistry(
                event_bus, ui_bridge=sdk_context_factory.ui_bridge
            )
            view_descriptors.catalog_loader = _plugin_i18n_catalog_loader(self._paths.plugins_dir)
            self._registry.register(view_descriptors)
            server.app.state.view_descriptor_registry = view_descriptors
            # Prompt 15-07: ``ctx.ui.publish_view`` reaches this registry through
            # the SDK provider; the factory was built before the registry (it
            # only needs the UiBridge), so the registry is bound afterwards.
            sdk_context_factory.set_view_descriptor_registry(view_descriptors)
            # 8b. view actions — prompt 15-06: the SDK handler registry and the
            #     framed dispatcher behind POST …/ui/invoke. The dispatcher
            #     reads the served view (CUI-317 permission) and the
            #     append-only audit journal, and never caches a decision.
            self._registry.register(view_actions)
            server.app.state.view_action_registry = view_actions
            view_action_dispatcher = ViewActionDispatcher(
                registry=view_actions,
                descriptors=view_descriptors,
                ui_bridge=ui_bridge,
                permission_manager=permission_manager,
                audit_log=audit_log,
            )
            server.app.state.view_action_dispatcher = view_action_dispatcher
            # Prompt 15-07: the bounded invocation-result memory is purged when
            # the plugin leaves its serving states (Stop), besides its TTL.
            view_actions.on_drop_plugin = view_action_dispatcher.purge_plugin
            # 9. web sessions — prompt 15-03 (spec 15-01 §5): the short-lived
            #    asset-read capability of a web view and its confined static
            #    service. The registry only sees metadata (views, plugin
            #    state, permission decision); it never holds the loopback
            #    token and never creates a principal from a ticket.
            web_sessions = WebSessionRegistry(
                self._paths.plugins_dir,
                event_bus,
                view_lookup=ui_bridge.views,
                plugin_state=lambda plugin_id: (
                    record.state.value
                    if (record := plugin_registry.get(plugin_id)) is not None
                    else None
                ),
                permission_check=lambda capability: (
                    permission_manager.evaluate("user", capability).allowed
                ),
                audit_log=audit_log,
                core_origin=core_public_origin(config.server.host, config.server.port),
                frame_ancestors=config.server.allowed_frame_ancestors,
            )
            self._registry.register(web_sessions)
            server.app.state.web_sessions = web_sessions
            # None of them may delay the `running` transition (GLOB-004).
            failures = await self._registry.start_all()
        except ConfigurationError as error:
            await self._shutdown_after_failed_start()
            self._state.transition(AppState.FAILED)
            msg = f"Startup aborted: invalid configuration (CFG-001): {error}"
            raise OrbitStartupError(msg) from error
        except Exception:
            await self._shutdown_after_failed_start()
            self._state.transition(AppState.FAILED)
            raise
        if server.state is not ServiceState.RUNNING:
            await self._shutdown_after_failed_start()
            self._state.transition(AppState.FAILED)
            msg = (
                "The Core HTTP server failed to start: startup is aborted "
                "(blocking failure, GLOB-001)"
            )
            raise OrbitStartupError(msg)
        if storage.state is not ServiceState.RUNNING:
            await self._shutdown_after_failed_start()
            self._state.transition(AppState.FAILED)
            msg = (
                "The StorageManager failed to start (internal database "
                "data/core/orbit.db unusable): startup is aborted — the "
                "internal base is the single source of truth (DEC-P09) and "
                "its state is never left ambiguous"
            )
            raise OrbitStartupError(msg)
        if failures:
            names = ", ".join(name for name, _exc in failures)
            logger.warning("Orbit started with failing component(s): %s", names)
        # Prompt 06-02: the virtual provider ``core`` registers its native
        # tools **after** the registries started — the ToolRegistry and the
        # CapabilityRegistry reconcile their tables to the empty active set
        # at start (arch. 06 §1.2), so this registration must happen after
        # ``start_all`` (the bootstrap order is pinned by the tests of
        # prompt 06-02 §8.7). The tools go through the exact same
        # registration path as a plugin's (DEC-P12): no privileged code
        # path exists anywhere in the chain. A failed registration is a
        # Core bug and a blocking startup failure (the same rollback as the
        # other blocking checks above).
        try:
            tool_manager.set_host_loop(asyncio.get_running_loop())
            register_native_tools(
                tool_manager,
                data_root=storage.paths.data_dir,
                allowed_extra_dirs=config.tools.allowed_extra_dirs,
            )
        except Exception as error:
            await self._shutdown_after_failed_start()
            self._state.transition(AppState.FAILED)
            msg = f"Startup aborted: the native tool registration failed: {error}"
            raise OrbitStartupError(msg) from error
        self._state.transition(AppState.RUNNING)

    async def stop(self) -> None:
        """Run the graceful shutdown sequence (prompt 01-02 §5.8).

        Components stop in reverse dependency order, each bounded by the stop
        timeout read from the configuration (``plugins.stop_timeout_seconds``,
        default 20 s); past the timeout the stop is forced and journaled. The
        application always ends in ``stopped`` unless an invalid internal
        transition occurs.
        """
        if self._state.value is AppState.STOPPED:
            return
        self._state.transition(AppState.STOPPING)
        stop_timeout = self._current_stop_timeout()
        failures = await self._registry.stop_all(stop_timeout)
        for name, _exc in failures:
            logger.warning("Component '%s' ended in a failed state during shutdown", name)
        self._state.transition(AppState.STOPPED)

    def _current_stop_timeout(self) -> float:
        """Stop timeout from the configuration when loaded, else the default.

        The rollback shutdown after a failed startup cannot rely on a loaded
        configuration and falls back to the schema default.
        """
        try:
            return self.configuration.get_global().plugins.stop_timeout_seconds
        except Exception:
            return DEFAULT_PLUGINS_STOP_TIMEOUT_SECONDS

    async def _shutdown_after_failed_start(self) -> None:
        try:
            await self._registry.stop_all(self._current_stop_timeout())
        except Exception:
            logger.exception("Rollback shutdown after failed startup raised")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        try:
            port = self.configuration.get_global().server.port
        except Exception:
            port = DEFAULT_PORT
        return f"OrbitApp(state={self._state.value.value}, port={port})"
