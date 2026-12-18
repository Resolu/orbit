"""Integration tests of the native tools bootstrap (prompt 06-02 §8).

The scenarios run the **real** ``OrbitApp`` bootstrap (like the prompt
01-02 suite) plus one real lifecycle stack:

- the virtual provider ``core`` registers its tools **after** the
  registries started (the empty-active-set reconciliation of arch. 06
  §1.2 would wipe an earlier registration — proven negatively);
- the ``[tools]`` configuration (safe list, allowed extra directories)
  reaches the runtime policy and the file sandbox;
- the ``core`` provider is **not a plugin**: no plugin transition can
  address it, and a real plugin activation (real LifecycleManager, real
  factory) reconciles only the plugin's own tools — the MANIFEST-001
  machinery never sees the native inventory;
- the administration API projects the native tools with their risk
  markers (the wiring 06-01 promised for the ``tool`` kind).
"""

from __future__ import annotations

import asyncio
import socket
from pathlib import Path
from typing import Any

import httpx
import pytest

from conftest import LIFECYCLE_TEST_TIMEOUTS, build_permission_stack, stop_permission_stack
from orbit.core.app import AppState, OrbitApp
from orbit.core.events.bus import EventBus
from orbit.core.paths import resolve_orbit_paths
from orbit.core.permissions.authorization import AuthorizationRegistry, GrantRequest
from orbit.core.permissions.capabilities import CapabilityRegistry
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.plugins.lifecycle.manager import LifecycleManager
from orbit.core.plugins.lifecycle.timeouts import TimeoutPolicy
from orbit.core.plugins.loader.loader import PluginLoader
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.sdkhost.factory import SdkContextFactory
from orbit.core.storage.manager import StorageManager
from orbit.core.tools.manager import ToolManager
from orbit.core.tools.native import NATIVE_TOOL_NAMES, register_native_tools
from orbit.core.tools.registry import ToolRegistry
from orbit.sdk.errors import PermissionDenied

pytestmark = pytest.mark.integration


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
def orbit_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "orbit-home"
    monkeypatch.setenv("ORBIT_HOME", str(home))
    monkeypatch.delenv("ORBIT_PLUGINS_DIR", raising=False)
    return home


def _make_app(port: int) -> OrbitApp:
    return OrbitApp(resolve_orbit_paths(), overrides={"server": {"port": port}})


# ------------------------------------------------------ bootstrap order ---


async def test_the_bootstrap_registers_the_native_tools_after_the_registries(
    orbit_home: Path,
) -> None:
    port = _free_port()
    app = _make_app(port)
    await app.start()
    try:
        assert app.state is AppState.RUNNING
        # The full v1 inventory is registered on the ``core`` provider,
        # with the tool-specific metadata (risk, audit, timeout).
        records = app.tool_registry.list(provider="core")
        assert sorted(record.ref.name for record in records) == sorted(NATIVE_TOOL_NAMES)
        by_ref = {str(record.ref): record for record in records}
        assert by_ref["tool:core:http.fetch@1"].risk.value == "effectful"
        assert by_ref["tool:core:http.fetch@1"].audited is True
        assert by_ref["tool:core:json.parse@1"].risk.value == "safe"
        assert by_ref["tool:core:json.parse@1"].audited is False
        # ... and mirrored as ``kind: tool`` capabilities, available,
        # exactly like a plugin tool.
        capability_refs = {
            str(record.ref)
            for record in app.registry.get(CapabilityRegistry).list(kind="tool")
            if record.ref.provider == "core"
        }
        assert capability_refs == set(by_ref)
    finally:
        await app.stop()


async def test_a_registration_before_the_registry_start_is_wiped(tmp_path: Path) -> None:
    """The negative proof of the bootstrap order: both registries
    reconcile to the **empty active set** at start (arch. 06 §1.2), so a
    registration performed before ``start_all`` cannot survive — which is
    exactly why the bootstrap registers the native tools after it."""
    from orbit.core.permissions.audit import AuditLog
    from orbit.core.permissions.manager import PermissionManager
    from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider

    storage = StorageManager(tmp_path / "home")
    await storage.start()
    audit = AuditLog(storage)
    capabilities = CapabilityRegistry(storage)
    authorization = AuthorizationRegistry(storage, audit)
    manager = PermissionManager(
        capability_registry=capabilities,
        authorization_registry=authorization,
        audit_log=audit,
    )
    tool_registry = ToolRegistry(storage)
    tool_manager = ToolManager(
        tool_registry=tool_registry,
        capability_registry=capabilities,
        permission_manager=manager,
        audit_log=audit,
    )
    bus = EventBus()
    provider = SdkCapabilitiesProvider(capabilities, bus, permission_manager=manager)
    tool_manager.set_capabilities_provider(provider)
    tool_manager.set_host_loop(asyncio.get_running_loop())
    # Registration BEFORE the registries started: the writes succeed...
    refs = register_native_tools(
        tool_manager, data_root=storage.paths.data_dir, allowed_extra_dirs=()
    )
    assert len(refs) == len(NATIVE_TOOL_NAMES)
    # ... and the start reconciliation wipes them (arch. 06 §1.2).
    await capabilities.start()
    await tool_registry.start()
    assert tool_registry.list(provider="core") == []
    await tool_registry.stop()
    await capabilities.stop()
    await audit.stop()
    await storage.stop()


# --------------------------------------------------- configuration flow ---


async def test_the_default_safe_list_auto_authorizes_the_trivial_tools(
    orbit_home: Path,
) -> None:
    port = _free_port()
    app = _make_app(port)
    await app.start()
    try:
        # Default configuration (no orbit.toml): the clock/JSON tools are
        # auto-accepted for any consumer...
        result = app.tool_manager.invoke_tool(
            plugin_id="consumer", ref="tool:core:json.parse@1", args={"text": "[1]"}
        )
        assert result == {"value": [1]}
        # ... nothing else is (PERM-001).
        with pytest.raises(PermissionDenied):
            app.tool_manager.invoke_tool(
                plugin_id="consumer", ref="tool:core:file.read@1", args={"path": "x"}
            )
    finally:
        await app.stop()


async def test_the_safe_list_and_allowed_dirs_flow_from_the_configuration(
    orbit_home: Path,
) -> None:
    config_dir = orbit_home / "config"
    config_dir.mkdir(parents=True)
    allowed = orbit_home / "exports"
    (allowed / "project").mkdir(parents=True)
    (allowed / "project" / "notes.md").write_text("work", encoding="utf-8")
    (config_dir / "orbit.toml").write_text(
        "\n".join(
            [
                "[tools]",
                'safe_native_tools = ["time.now"]',
                f'allowed_extra_dirs = ["{allowed}"]',
                "",
            ]
        ),
        encoding="utf-8",
    )
    port = _free_port()
    app = _make_app(port)
    await app.start()
    try:
        # json.parse left the configured safe list → refused by default.
        with pytest.raises(PermissionDenied):
            app.tool_manager.invoke_tool(
                plugin_id="consumer", ref="tool:core:json.parse@1", args={"text": "[1]"}
            )
        assert (
            app.tool_manager.invoke_tool(plugin_id="consumer", ref="tool:core:time.now@1", args={})[
                "timezone"
            ]
            == "UTC"
        )
        # The allowed extra directory is addressable by absolute path
        # once the consumer holds the (human) grant.
        authorization = app.registry.get(AuthorizationRegistry)
        authorization.grant(
            GrantRequest(
                consumer="plugin:consumer",
                capability=parse_capability_ref("tool:core:file.read@1"),
                granted_by="user",
                reason="Bootstrap scenario",
            )
        )
        result = app.tool_manager.invoke_tool(
            plugin_id="consumer",
            ref="tool:core:file.read@1",
            args={"path": str(allowed / "project" / "notes.md")},
        )
        assert result["content"] == "work"
    finally:
        await app.stop()


# --------------------------------------------------------- not a plugin ---


async def test_the_core_provider_is_not_a_plugin(orbit_home: Path) -> None:
    port = _free_port()
    app = _make_app(port)
    await app.start()
    try:
        # No plugin record exists for the virtual provider...
        assert app.plugin_registry.get("core") is None
        # ... so no plugin transition can address it (the administration
        # answers "unknown plugin" without touching the inventory).
        deactivate = await app.plugin_manager.deactivate("core")
        assert deactivate.ok is False
        assert "Unknown plugin" in deactivate.message
        uninstall = await app.plugin_manager.uninstall("core")
        assert uninstall.ok is False
        assert "Unknown plugin" in uninstall.message
        # The native tools are untouched by these attempts.
        assert len(app.tool_registry.list(provider="core")) == len(NATIVE_TOOL_NAMES)
    finally:
        await app.stop()


# --------------------------- plugin activations never touch the natives ---


class _NativeLifecycleStack:
    """A deterministic lifecycle stack sharing one ToolManager with the
    native tools (the wiring of test_tool_lifecycle plus the native
    registration of the bootstrap)."""

    def __init__(self, home: Path) -> None:
        self.home = home
        self.storage = StorageManager(home)

    async def start(self) -> None:
        await self.storage.start()
        self.plugin_registry = PluginRegistry(self.storage)
        await self.plugin_registry.start()
        self.plugins_dir = self.home / "plugins"
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        self.loader = PluginLoader(self.plugins_dir, self.plugin_registry)
        await self.loader.start()
        self.bus = EventBus()
        await self.bus.start()
        self.permissions = await build_permission_stack(self.storage)
        self.tool_registry = ToolRegistry(self.storage)
        await self.tool_registry.start()
        self.tool_manager = ToolManager(
            tool_registry=self.tool_registry,
            capability_registry=self.permissions.capabilities,
            permission_manager=self.permissions.manager,
            audit_log=self.permissions.audit,
            event_bus=self.bus,
        )
        await self.tool_manager.start()
        self.factory = SdkContextFactory(
            event_bus=self.bus,
            storage=self.storage,
            capability_registry=self.permissions.capabilities,
            permission_manager=self.permissions.manager,
            audit_log=self.permissions.audit,
            authorization_registry=self.permissions.authorization,
            tool_manager=self.tool_manager,
        )
        self.lifecycle = LifecycleManager(
            self.plugin_registry,
            self.loader,
            self.bus,
            timeout_policy=TimeoutPolicy(defaults=LIFECYCLE_TEST_TIMEOUTS),
            context_factory=self.factory,
        )
        await self.lifecycle.start()
        loop = asyncio.get_running_loop()
        self.tool_manager.set_host_loop(loop)
        register_native_tools(
            self.tool_manager, data_root=self.storage.paths.data_dir, allowed_extra_dirs=()
        )

    async def aclose(self) -> None:
        await self.lifecycle.stop()
        await self.tool_manager.stop()
        await self.tool_registry.stop()
        await stop_permission_stack(self.permissions)
        await self.bus.stop()
        await self.loader.stop()
        await self.plugin_registry.stop()
        await self.storage.stop()


_PROVIDER_MANIFEST = """\
apiVersion: 1
id: native-neighbor
name: Native Neighbor
version: 0.1.0
description: Fake plugin of the prompt 06-02 bootstrap suite.
orbit:
  min: "0.1.0"
sdk:
  min: "0.1.0"
entry:
  module: plugin
  factory: create_plugin
capabilities:
  - kind: tool
    name: neighbour.echo
    description: Echo tool of the neighbour plugin.
"""

_PROVIDER_ENTRY = '''\
"""Fake tool provider of the prompt 06-02 bootstrap suite."""

from orbit.sdk.tools import ToolDefinition


def handler(args):
    return {"echo": args.get("message", "")}


def create_plugin():
    return Plugin()


class Plugin:
    async def on_initialize(self, ctx):
        ctx.tools.register(
            ToolDefinition(
                name="neighbour.echo",
                version="1.0.0",
                description="Echoes its message argument.",
                input_schema={
                    "type": "object",
                    "properties": {"message": {"type": "string"}},
                },
                risk="safe",
            ),
            handler,
        )
'''


@pytest.fixture(name="native_lifecycle_stack")
async def _native_lifecycle_stack(tmp_path: Path) -> Any:
    stack = _NativeLifecycleStack(tmp_path / "home")
    await stack.start()
    try:
        yield stack
    finally:
        await stack.aclose()


async def test_a_plugin_activation_reconciles_only_the_plugin_tools(
    native_lifecycle_stack: Any,
) -> None:
    """MANIFEST-001 never sees ``core`` — no branch in the chain: the
    LifecycleManager reconciles the manifests of **plugin activations**
    and the virtual provider has none. The neighbour plugin activates,
    its tool appears and is withdrawn at deactivation, while the native
    inventory (and its grants) is untouched throughout."""
    from orbit.core.plugins.registry.states import PluginState

    stack = native_lifecycle_stack
    folder = stack.plugins_dir / "native-neighbor"
    folder.mkdir()
    (folder / "orbit.plugin.yaml").write_text(_PROVIDER_MANIFEST, encoding="utf-8")
    (folder / "plugin.py").write_text(_PROVIDER_ENTRY, encoding="utf-8")
    stack.plugin_registry.register_installed(
        plugin_id="native-neighbor",
        name="Native Neighbor",
        version="0.1.0",
        execution_mode="in-process",
        folder_path=str(folder),
        folder_fingerprint="fp-06-02",
    )
    natives_before = {str(record.ref) for record in stack.tool_registry.list(provider="core")}

    handle = stack.lifecycle.request_transition("native-neighbor", PluginState.ACTIVE)
    assert await handle.result() is PluginState.ACTIVE

    # The plugin tool is active alongside the natives...
    plugin_tools = {
        str(record.ref) for record in stack.tool_registry.list(provider="native-neighbor")
    }
    assert "tool:native-neighbor:neighbour.echo@1" in plugin_tools
    assert {
        str(record.ref) for record in stack.tool_registry.list(provider="core")
    } == natives_before
    # ... the human grant path works for both providers identically, and
    # the native invocations still answer.
    stack.permissions.authorization.grant(
        GrantRequest(
            consumer="plugin:consumer",
            capability=parse_capability_ref("tool:core:time.now@1"),
            granted_by="user",
            reason="Neighbour scenario",
        )
    )
    assert (
        stack.tool_manager.invoke_tool(plugin_id="consumer", ref="tool:core:time.now@1", args={})[
            "timezone"
        ]
        == "UTC"
    )

    # Deactivation withdraws the plugin tool only (LC-006) — the natives
    # stay registered and invokable.
    handle = stack.lifecycle.request_transition("native-neighbor", PluginState.DISABLED)
    assert await handle.result() is PluginState.DISABLED
    assert stack.tool_registry.list(provider="native-neighbor") == []
    assert {
        str(record.ref) for record in stack.tool_registry.list(provider="core")
    } == natives_before
    assert (
        stack.tool_manager.invoke_tool(plugin_id="consumer", ref="tool:core:time.now@1", args={})[
            "timezone"
        ]
        == "UTC"
    )


# ---------------------------------------------------- administration API ---


async def test_the_admin_api_projects_the_native_tools_with_their_risk(
    orbit_home: Path,
) -> None:
    port = _free_port()
    app = _make_app(port)
    await app.start()
    try:
        headers = {"Authorization": f"Bearer {app.loopback_token}"}
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            response = await client.get(
                "/api/core/permissions/capabilities?kind=tool", headers=headers
            )
        assert response.status_code == 200
        rows = {row["ref"]: row for row in response.json()["items"]}
        assert "tool:core:file.read@1" in rows
        assert rows["tool:core:file.read@1"]["risk"] == "effectful"
        assert rows["tool:core:json.parse@1"]["risk"] == "safe"
    finally:
        await app.stop()
