"""PluginContext — the identity and service hub handed to every plugin
(prompt 03-01, arch. 07 §2, SDK-001/002, DEC-P08).

The context is **created by the Core** (the LifecycleManager, at the
Initialize step) and **invalidated at Destroy** (SDK-002): afterwards every
service call raises :class:`~orbit.sdk.errors.PluginUnloadedError` — no
ghost effect, including through proxies captured by the plugin.

Identity (SDK-001, DEC-P08): ``plugin_id``, ``plugin_version``,
``instance_id`` (unique per activation) and ``sdk_version`` are emitted by
the Core, carried by a frozen value object and exposed as read-only
properties — a plugin cannot rewrite them. The Core re-verifies the
identity on every proxied operation (arch. 03 §4); in-process bypasses of
Python's attribute model are out of scope (ARCH-007: permissions are not a
sandbox).

Surfaces deliberately **NOT exposed** in SDK 1.0 (prompt 03-01 task 12):
``ctx.api``, ``ctx.tools``, ``ctx.mcp``, ``ctx.permissions``,
``ctx.secrets`` (OQ-07: absence is a decision, not an omission) - they
arrive in phases 05-08 as backward-compatible MINOR additions (DEC-P10,
arch. 18 §2.1; see ``sdk/CHANGELOG.md``). ``ctx.capabilities`` (exposure
side in SDK 1.1 by prompt 05-01; invocation side by prompt 05-02). Since
prompt 05-03 (SDK 1.2) ``ctx.permissions`` is exposed as the
**consultation-only** view of the caller's own authorization (arch. 07
§3.9, SDK-004). Since prompt 06-01 (SDK 1.3) ``ctx.tools`` is exposed as
the tool surface of arch. 14 (registration, discovery, invocation and
consultation — never a grant mutation). Since prompt 07-01 (SDK 1.4)
``ctx.api`` is exposed as the route registration surface of arch. 10
(Initialize-only, relative paths, per-surface versioning).
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from orbit.sdk._host import SdkProviders
from orbit.sdk._state import ContextState, Identity
from orbit.sdk.api import ApiAccess
from orbit.sdk.capabilities import CapabilityAccess
from orbit.sdk.config import PluginConfig
from orbit.sdk.events import EventBusAccess
from orbit.sdk.lifecycle import LifecycleAccess
from orbit.sdk.logger import Logger
from orbit.sdk.mcp import McpAccess
from orbit.sdk.permissions import PermissionAccess
from orbit.sdk.resources import ResourceReader
from orbit.sdk.secrets import SecretsAccess
from orbit.sdk.storage import PluginStorage
from orbit.sdk.tools import ToolAccess
from orbit.sdk.ui import UiAccess
from orbit.sdk.version import SDK_VERSION

__all__ = ["PluginContext"]


class PluginContext:
    """The public contract between a plugin and the Core (arch. 07 §2).

    Constructed by the Core only — never by a plugin. Attributes are
    read-only; the service sub-contexts (``logger``, ``config``, ``storage``,
    ``resources``, ``events``, ``lifecycle``) are the only way a plugin
    reaches the Core (ARCH-002).
    """

    __slots__ = (
        "_api",
        "_capabilities",
        "_config",
        "_events",
        "_lifecycle",
        "_logger",
        "_mcp",
        "_operation_timeout",
        "_permissions",
        "_providers",
        "_resources",
        "_secrets",
        "_state",
        "_storage",
        "_tools",
        "_ui",
    )

    def __init__(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        instance_id: str,
        providers: SdkProviders,
        operation_timeout: float = 10.0,
        registration_recorder: Any = None,
    ) -> None:
        """Build one activation context (Core-side; SDK 1.0, SemVer DEC-P10).

        Args:
            plugin_id: Immutable plugin identifier (manifest ``id``).
            plugin_version: Plugin SemVer (manifest ``version``).
            instance_id: Unique identifier of this activation (Core-emitted).
            providers: Host-side providers wiring the services (ARCH-002);
                a ``None`` provider yields a service raising
                :class:`~orbit.sdk.errors.CapabilityUnavailable`.
            operation_timeout: Default timeout of the guarded operations
                (GLOB-003; SDK-003).
        """
        if operation_timeout <= 0:
            msg = f"The operation timeout must be > 0, got {operation_timeout}"
            raise ValueError(msg)
        state = ContextState(
            Identity(
                plugin_id=plugin_id,
                plugin_version=plugin_version,
                instance_id=instance_id,
                sdk_version=SDK_VERSION,
            )
        )
        self._state = state
        self._providers = providers
        self._operation_timeout = operation_timeout
        self._logger = Logger(state, providers.logger)
        self._config = PluginConfig(state, providers.config, timeout=operation_timeout)
        self._storage = PluginStorage(state, providers.storage, timeout=operation_timeout)
        self._resources = ResourceReader(state, providers.resources, timeout=operation_timeout)
        self._events = EventBusAccess(state, providers.events)
        self._lifecycle = LifecycleAccess(state, providers.lifecycle)
        self._ui = UiAccess(state, providers.ui, registration_recorder)
        self._capabilities = CapabilityAccess(state, providers.capabilities, registration_recorder)
        self._permissions = PermissionAccess(state, providers.permissions)
        self._tools = ToolAccess(state, providers.tools, registration_recorder)
        self._api = ApiAccess(state, providers.api, registration_recorder)
        self._mcp = McpAccess(state, providers.mcp, registration_recorder)
        self._secrets = SecretsAccess(state, providers.secrets)

    # ------------------------------------------------------- identity (SDK-001) ---

    @property
    def plugin_id(self) -> str:
        """Immutable plugin identifier (manifest ``id``) — read-only (SDK-001)."""
        return self._state.identity.plugin_id

    @property
    def plugin_version(self) -> str:
        """Plugin SemVer (manifest ``version``) — read-only (SDK-001)."""
        return self._state.identity.plugin_version

    @property
    def instance_id(self) -> str:
        """Unique identifier of this activation — read-only (SDK-001)."""
        return self._state.identity.instance_id

    @property
    def sdk_version(self) -> str:
        """SemVer of the ``orbit.sdk`` contract in use — read-only (SDK-005)."""
        return self._state.identity.sdk_version

    # ------------------------------------------------------------ services ---

    @property
    def logger(self) -> Logger:
        """Correlated logger: ``plugin_id``/``invocation_id`` are injected by
        the proxy and cannot be forged (arch. 03 §6)."""
        return self._logger

    @property
    def config(self) -> PluginConfig:
        """Merged, schema-validated configuration (arch. 07 §3.2, arch. 15 §2)."""
        return self._config

    @property
    def storage(self) -> PluginStorage:
        """Isolated document/KV store (arch. 07 §3.3, arch. 15 §3, STOR-001)."""
        return self._storage

    @property
    def resources(self) -> ResourceReader:
        """Sandboxed reader of the plugin ``assets/`` folder, with the i18n
        catalogue (STRUCT-003, I18N-001)."""
        return self._resources

    @property
    def events(self) -> EventBusAccess:
        """Publication/subscription through the Core bus (arch. 07 §3.6,
        CORE-005). Authorization (prompt 05-02): the PermissionManager
        checks every call — the plugin's own space ``event.<id>.*`` is the
        PERM-001 exception, everything else requires a human grant
        (arch. 12 §3, refus par défaut)."""
        return self._events

    @property
    def lifecycle(self) -> LifecycleAccess:
        """Inventoried task/thread helpers and health reporting (arch. 07 §4,
        PLUGIN-CLS-004)."""
        return self._lifecycle

    @property
    def ui(self) -> UiAccess:
        """Navigation-only access to the Core ``orbit.ui`` contract."""
        return self._ui

    @property
    def capabilities(self) -> CapabilityAccess:
        """Capability exposure (``expose``, during Initialize — prompt
        05-01) and invocation (``invoke``/``invoke_async`` — prompt 05-02,
        arch. 07 §3.7, arch. 11 §2/§5). The exposure registers the
        capability under the **verified** plugin identity (PERM-004) and is
        withdrawn by the Core before ``on_stop`` (LC-006); the invocation
        runs the CORE-006 sequence Core-side (identification,
        authorization, encadrement, audit) with the authorization
        re-evaluated at every call (no cache, CAP-005). The SDK exposes no
        grant mutation whatsoever (SDK-004)."""
        return self._capabilities

    @property
    def permissions(self) -> PermissionAccess:
        """Consultation-only view of this plugin's own authorization
        (prompt 05-03, arch. 07 §3.9, SDK-004/DEC-V11): ``my_grants`` (the
        caller's grants), ``is_authorized`` (point-in-time consultation —
        never a token, never a cache, CAP-005) and ``request`` (the alias
        of ``ctx.capabilities.request_access``, the non-blocking access
        request, CAP-003). **No mutation method exists** on this surface:
        a plugin can never create, modify or revoke a permission
        (PERM-002, ARCH-004)."""
        return self._permissions

    @property
    def tools(self) -> ToolAccess:
        """The tool surface (prompt 06-01, arch. 07 §3.5, arch. 14):
        ``register`` (during Initialize — the Core stamps the verified
        identity, PERM-004), ``discover`` (every active tool + the caller's
        authorization state — ARCH-004), ``invoke``/``invoke_async`` (the
        CORE-006 sequence with schema validation before the handler,
        TOOL-001) and ``is_authorized`` (point-in-time consultation, never a
        token nor a cache — CAP-005). **No grant mutation** exists on this
        surface (SDK-004, PERM-002)."""
        return self._tools

    @property
    def api(self) -> ApiAccess:
        """The API route registration surface (prompt 07-01, arch. 07
        §3.4, arch. 10 §3): ``register`` attaches one route to an API
        surface — a ``kind: api`` capability referenced
        ``api:<plugin-id>:<name>@<major>`` — during Initialize only
        (API-REG-001). Paths are **relative** to the Core-owned prefix
        ``/api/plugins/<id>/<name>/v<major>`` (DEC-V07: a plugin never
        hosts a server; API-RT-001: the dispatch table is Core-side).
        The Core validates request bodies against the declared schemas
        **before** the handler runs (arch. 17 §4) and never lets a
        handler exception cross to a client (API-ERR-001/002). No
        framework type ever crosses this boundary (DEC-P01)."""
        return self._api

    @property
    def mcp(self) -> McpAccess:
        """The MCP exposure surface (prompt 08-01, arch. 07 §3.7, arch. 13):
        ``register_tool`` / ``register_resource`` / ``register_prompt`` during
        Initialize only. Each inscription becomes a ``kind: mcp`` capability
        of the verified provider (PERM-004) aggregated behind the single
        ``orbit-mcp`` identity (MCP-002); the Core withdraws it before
        ``on_stop`` (LC-006). No grant mutation exists on this surface
        (SDK-004)."""
        return self._mcp

    @property
    def secrets(self) -> SecretsAccess:
        """The encrypted secret store (prompt 08-02, arch. 07 §3.2, arch. 15
        §5/§6): ``set``/``get``/``delete`` of opaque values, encrypted at
        rest in the plugin's data space (OQ-07/DEC-V25) and never exposed
        through the configuration, the manifest or the logs (CFG-003).
        Rotation and global masking belong to prompt 11-01."""
        return self._secrets

    # -------------------------------------------------- internals (Core-side) ---

    def __setattr__(self, name: str, value: Any) -> None:
        """Allow the **first** assignment only (the Core-side construction,
        including in Core-side subclasses); reject every later write of any
        attribute (SDK-001)."""
        slots: set[str] = set()
        for klass in type(self).__mro__:
            slots.update(getattr(klass, "__slots__", ()))
        if name in slots and not hasattr(self, name):
            object.__setattr__(self, name, value)
            return
        msg = (
            f"{type(self).__name__} is frozen: attribute {name!r} cannot be "
            "written by plugin code (SDK-001)"
        )
        raise AttributeError(msg)

    def __delattr__(self, name: str) -> None:
        msg = (
            f"{type(self).__name__} is frozen: attribute {name!r} cannot be "
            "deleted by plugin code (SDK-001)"
        )
        raise AttributeError(msg)

    def new_invocation_id(self) -> str:
        """Return a fresh correlation identifier for one proxied operation
        (arch. 03 §6: Core-stamped, never plugin-declared)."""
        return uuid.uuid4().hex

    async def _teardown(self) -> None:
        """Stop step (Core-side, LC-006/SDK-002 groundwork, idempotent):
        cancel the inventoried ``cancel_on_stop`` tasks, signal and join the
        inventoried threads, withdraw every SDK-side subscription
        (``on_change``, ``subscribe``, ``on_state_change``) and release the
        host-side per-plugin resources (config watcher, storage connection).

        Runs after the plugin ``on_stop`` hook (or after a forced-stop
        timeout); the Destroy step (:meth:`_invalidate`) follows it.
        """
        if self._state.stopped:
            return
        self._state.stopped = True
        # Tasks are scheduled immediately but only start on the next loop
        # turn. Give non-cancelled tasks that turn before the Stop inventory
        # is shut down; cancel-on-stop tasks are then cancelled as usual.
        await asyncio.sleep(0)
        self._lifecycle._shutdown_inventory()
        self._events._withdraw_subscriptions()
        self._config._withdraw_subscriptions()
        if self._providers.config is not None:
            self._providers.config.stop(self._state.identity.plugin_id)
        if self._providers.storage is not None:
            self._providers.storage.stop(self._state.identity.plugin_id)

    def _invalidate(self) -> None:
        """Destroy step (SDK-002, arch. 06 §3.1): every later SDK operation
        raises :class:`~orbit.sdk.errors.PluginUnloadedError`."""
        self._state.invalidate()

    def _end_initialize(self) -> None:
        """Core-side lifecycle boundary after ``on_initialize``."""
        self._state.end_initialize()
