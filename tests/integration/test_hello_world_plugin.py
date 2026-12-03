"""End-to-end integration tests for the ``hello-world`` demonstration plugin
(prompt 03-03 §8, ARCH-002, MANIFEST-*, LC-003/007/008, SDK-001..003).
"""

from __future__ import annotations

import ast
import asyncio
import logging
import shutil
import socket
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import build_permission_stack, stop_permission_stack
from orbit.core.app import OrbitApp
from orbit.core.config.manager import ConfigurationManager
from orbit.core.logging.system import LoggingSystem
from orbit.core.manifest.validation import validate_manifest
from orbit.core.paths import resolve_orbit_paths
from orbit.core.plugins.manager.manager import PluginManager
from orbit.core.plugins.manager.results import ResultCode
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.factory import SdkContextFactory

pytestmark = pytest.mark.integration

_WAIT_TIMEOUT: float = 10.0


async def _wait_for(predicate: Callable[[], bool], timeout: float = _WAIT_TIMEOUT) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() > deadline:
            msg = "condition not reached in time"
            raise AssertionError(msg)
        await asyncio.sleep(0.01)


async def _build_wired_stack(
    installation_stack_factory: Callable[..., Any],
    home: Path,
) -> SimpleNamespace:
    """Create a real installation stack wired with config, logging, SDK & UI."""
    paths = resolve_orbit_paths(env={"ORBIT_HOME": str(home)})
    config_manager = ConfigurationManager(paths, overrides={"plugins": {"auto_activate": False}})
    config_manager.load()
    logging_system = LoggingSystem(paths, level="info", retention_days=1)
    await logging_system.start()

    stack = await installation_stack_factory(home=home, configuration=config_manager)
    config_manager.set_event_bus(stack.bus)
    # Since 05-02 the SDK host is wired with the real authorization stack:
    # every capability invocation and event publish/subscription is guarded
    # by the PermissionManager (prompt 05-02, arch. 12 §2).
    permissions = await build_permission_stack(stack.storage)
    factory = SdkContextFactory(
        event_bus=stack.bus,
        configuration=config_manager,
        storage=stack.storage,
        logging_system=logging_system,
        permission_manager=permissions.manager,
        audit_log=permissions.audit,
    )
    stack.manager._context_factory = factory
    facade = PluginManager(stack.registry, stack.manager, stack.pipeline, stack.bus)
    await facade.start()

    stack.facade = facade
    stack.sdk_factory = factory
    stack.config_manager = config_manager
    stack.logging_system = logging_system
    stack.permissions = permissions
    return stack


async def _teardown_wired_stack(stack: SimpleNamespace) -> None:
    await stack.facade.stop()
    await stop_permission_stack(stack.permissions)
    await stack.logging_system.stop()


class _RecordCapture(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def test_hello_world_arch002_imports_only_orbit_sdk(hello_world_dir: Path) -> None:
    """ARCH-002: plugin code imports only ``orbit.sdk`` (never ``orbit.core.*``)."""
    violations: list[str] = []
    for source in sorted(hello_world_dir.rglob("*.py")):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            module = node.module if isinstance(node, ast.ImportFrom) else None
            imported = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
            candidates = ([module] if module else []) + imported
            if any(
                name == "orbit.core" or name.startswith("orbit.core.") or name.startswith("orbit._")
                for name in candidates
                if name is not None
            ):
                violations.append(f"{source}:{getattr(node, 'lineno', '?')}")
    assert violations == [], "ARCH-002 forbidden imports: " + ", ".join(violations)


def test_hello_world_manifest_validates_cleanly(hello_world_dir: Path) -> None:
    """MANIFEST-*: ``examples/hello-world`` passes all 5 validation controls."""
    result = validate_manifest(hello_world_dir)
    assert result.ok is True, f"Unexpected manifest issues: {result.issues}"
    assert result.issues == ()
    assert result.manifest is not None
    assert result.manifest.id == "hello-world"
    assert result.manifest.ui is not None
    assert len(result.manifest.ui.navigation) == 1
    assert result.manifest.ui.navigation[0].icon == "bot"


class TestHelloWorldIntegration:
    async def test_corrupted_manifest_registers_installed_invalid(
        self,
        installation_stack_factory: Callable[..., Any],
        copy_hello_world: Callable[[Path, str], Path],
        tmp_path: Path,
    ) -> None:
        """Corrupted manifest is discovered and registered ``InstalledInvalid``."""
        stack = await _build_wired_stack(installation_stack_factory, tmp_path / "home")
        try:
            folder = copy_hello_world(stack.plugins_dir, "hello-world")
            (folder / "orbit.plugin.yaml").write_text(":::invalid: [yaml\n", encoding="utf-8")

            await _wait_for(lambda: stack.registry.get("hello-world") is not None)
            record = stack.registry.get("hello-world")
            assert record is not None
            assert record.state is PluginState.INSTALLED_INVALID
            assert record.error_cause is not None
            assert record.error_cause.message
        finally:
            await _teardown_wired_stack(stack)

    async def test_full_lifecycle_sdk_services_and_persistence(
        self,
        installation_stack_factory: Callable[..., Any],
        copy_hello_world: Callable[[Path, str], Path],
        tmp_path: Path,
    ) -> None:
        """Full lifecycle + UI view + config + storage + events + logger + LC-007/008."""
        home = tmp_path / "home"
        plugin_config_dir = home / "data" / "plugins" / "hello-world"
        plugin_config_dir.mkdir(parents=True, exist_ok=True)
        (plugin_config_dir / "config.toml").write_text(
            'greeting = "Custom Orbit Hello!"\n',
            encoding="utf-8",
        )

        stack = await _build_wired_stack(installation_stack_factory, home)
        received_events: list[Any] = []
        sub = stack.bus.subscribe(
            "event.hello-world.*",
            lambda ev: received_events.append(ev),
            consumer="test-subscriber",
        )
        capture = _RecordCapture()
        plugin_logger = logging.getLogger("orbit.plugins.hello-world")
        plugin_logger.addHandler(capture)
        try:
            copy_hello_world(stack.plugins_dir, "hello-world")
            await _wait_for(
                lambda: (
                    (rec := stack.registry.get("hello-world")) is not None
                    and rec.state is PluginState.INSTALLED
                )
            )

            # Activate -> Active, view registered, event emitted, storage written, logs tagged.
            res = await stack.facade.activate("hello-world")
            assert res.code is ResultCode.OK
            assert res.state is PluginState.ACTIVE

            bridge = stack.sdk_factory.ui_bridge
            assert bridge is not None
            assert [v.view_id for v in bridge.views()] == ["hello-world.main"]

            await _wait_for(lambda: len(received_events) >= 1)
            started_event = received_events[0]
            assert started_event.type == "event.hello-world.started"
            assert started_event.data["greeting"] == "Custom Orbit Hello!"
            assert started_event.data["activations"] == 1
            assert started_event.data["view_id"] == "hello-world.main"

            loaded = stack.loader.get_loaded("hello-world")
            assert loaded is not None
            assert loaded.instance.last_greeting == "Custom Orbit Hello!"
            assert loaded.instance.last_stored == {
                "greeting": "Custom Orbit Hello!",
                "activations": 1,
            }

            assert any(getattr(r, "plugin_id", None) == "hello-world" for r in capture.records), (
                "Expected plugin_id=hello-world in plugin log records"
            )

            # Deactivate -> Disabled (view removed, task cancelled).
            deact = await stack.facade.deactivate("hello-world")
            assert deact.code is ResultCode.OK
            assert deact.state is PluginState.DISABLED
            assert bridge.views() == ()

            # Simulate Orbit restart: plugin stays Disabled (LC-007).
            await _teardown_wired_stack(stack)
            await stack.aclose()

            stack = await _build_wired_stack(installation_stack_factory, home)
            restarted = stack.registry.get("hello-world")
            assert restarted is not None
            assert restarted.state is PluginState.DISABLED

            # Re-activate: storage survives deactivation (activations == 2).
            res2 = await stack.facade.activate("hello-world")
            assert res2.code is ResultCode.OK
            assert res2.state is PluginState.ACTIVE
            loaded2 = stack.loader.get_loaded("hello-world")
            assert loaded2 is not None
            assert loaded2.instance.last_stored == {
                "greeting": "Custom Orbit Hello!",
                "activations": 2,
            }

            # Uninstall -> UninstalledData, persistent data kept (LC-008).
            uninst = await stack.facade.uninstall("hello-world")
            assert uninst.code is ResultCode.OK
            assert uninst.state is PluginState.UNINSTALLED_DATA
            assert (home / "data" / "plugins" / "hello-world" / "config.toml").is_file()
        finally:
            sub()
            plugin_logger.removeHandler(capture)
            await _teardown_wired_stack(stack)

    async def test_failure_scenarios(
        self,
        installation_stack_factory: Callable[..., Any],
        copy_hello_world: Callable[[Path, str], Path],
        tmp_path: Path,
    ) -> None:
        """Cover undeclared UI view, forbidden event, invalid config, and bad factory."""
        # 1. Invalid config against schemas/config.schema.json -> Failed on start.
        home1 = tmp_path / "home-bad-config"
        cfg_dir = home1 / "data" / "plugins" / "hello-world"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "config.toml").write_text("greeting = 123\n", encoding="utf-8")
        stack1 = await _build_wired_stack(installation_stack_factory, home1)
        try:
            copy_hello_world(stack1.plugins_dir, "hello-world")
            await _wait_for(lambda: stack1.registry.get("hello-world") is not None)
            res = await stack1.facade.activate("hello-world")
            assert res.code is ResultCode.FAILED_TRANSITION
            assert res.state is PluginState.FAILED
            diag = stack1.facade.diagnostics("hello-world")
            assert diag.error_cause is not None
            assert "Invalid plugin configuration" in diag.error_cause.message
        finally:
            await _teardown_wired_stack(stack1)

        # 2. Wrong entry.factory symbol -> clean Load failure, stable Failed (LC-003).
        home2 = tmp_path / "home-bad-factory"
        stack2 = await _build_wired_stack(installation_stack_factory, home2)
        try:
            folder = copy_hello_world(stack2.plugins_dir, "hello-world")
            manifest_text = (folder / "orbit.plugin.yaml").read_text(encoding="utf-8")
            (folder / "orbit.plugin.yaml").write_text(
                manifest_text.replace("factory: create_plugin", "factory: missing_factory"),
                encoding="utf-8",
            )
            await _wait_for(lambda: stack2.registry.get("hello-world") is not None)
            res = await stack2.facade.activate("hello-world")
            assert res.code is ResultCode.FAILED_TRANSITION
            assert res.state is PluginState.FAILED
            assert stack2.loader.loaded_ids() == ()
        finally:
            await _teardown_wired_stack(stack2)

        # 3. Undeclared UI view -> MANIFEST-001 refusal -> Failed.
        home3 = tmp_path / "home-undeclared-view"
        stack3 = await _build_wired_stack(installation_stack_factory, home3)
        try:
            folder = copy_hello_world(stack3.plugins_dir, "hello-world")
            (folder / "orbit_plugin" / "plugin.py").write_text(
                "from orbit.sdk import PluginContext\n"
                "class HelloWorldPlugin:\n"
                "    async def on_initialize(self, ctx: PluginContext) -> None:\n"
                '        ctx.ui.register_view(id="undeclared", label="Bad", icon="bot", '
                'route="/plugins/hello-world/undeclared")\n'
                "    async def on_start(self, ctx: PluginContext) -> None: pass\n"
                "    async def on_pause(self, ctx: PluginContext) -> None: pass\n"
                "    async def on_resume(self, ctx: PluginContext) -> None: pass\n"
                "    async def on_stop(self, ctx: PluginContext) -> None: pass\n",
                encoding="utf-8",
            )
            await _wait_for(lambda: stack3.registry.get("hello-world") is not None)
            res = await stack3.facade.activate("hello-world")
            assert res.code is ResultCode.FAILED_TRANSITION
            assert res.state is PluginState.FAILED
            assert stack3.sdk_factory.ui_bridge.views() == ()
        finally:
            await _teardown_wired_stack(stack3)

        # 4. Event published outside allowed namespace -> PermissionDenied -> Failed.
        home4 = tmp_path / "home-forbidden-event"
        stack4 = await _build_wired_stack(installation_stack_factory, home4)
        try:
            folder = copy_hello_world(stack4.plugins_dir, "hello-world")
            (folder / "orbit_plugin" / "plugin.py").write_text(
                "from orbit.sdk import PluginContext\n"
                "class HelloWorldPlugin:\n"
                "    async def on_initialize(self, ctx: PluginContext) -> None:\n"
                '        ctx.ui.register_view(id="main", label="Hello World", icon="bot", '
                'route="/plugins/hello-world/main")\n'
                "    async def on_start(self, ctx: PluginContext) -> None:\n"
                '        ctx.events.publish("event.other-plugin.hijack", {})\n'
                "    async def on_pause(self, ctx: PluginContext) -> None: pass\n"
                "    async def on_resume(self, ctx: PluginContext) -> None: pass\n"
                "    async def on_stop(self, ctx: PluginContext) -> None: pass\n",
                encoding="utf-8",
            )
            await _wait_for(lambda: stack4.registry.get("hello-world") is not None)
            res = await stack4.facade.activate("hello-world")
            assert res.code is ResultCode.FAILED_TRANSITION
            assert res.state is PluginState.FAILED
            diag4 = stack4.facade.diagnostics("hello-world")
            assert diag4.error_cause is not None
            assert (
                "PermissionDenied" in diag4.error_cause.message
                or "namespace" in diag4.error_cause.message
            )
        finally:
            await _teardown_wired_stack(stack4)

    async def test_orbit_plugins_dir_pointing_to_examples(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """``ORBIT_PLUGINS_DIR=examples/`` discovers and activates ``hello-world``."""
        examples_dir = Path(__file__).parents[2] / "examples"
        home = tmp_path / "orbit-home"
        monkeypatch.setenv("ORBIT_HOME", str(home))
        monkeypatch.setenv("ORBIT_PLUGINS_DIR", str(examples_dir))

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]

        app = OrbitApp(resolve_orbit_paths(), overrides={"server": {"port": port}})
        try:
            await app.start()
            try:
                manager = app.registry.get(PluginManager)

                def _is_active() -> bool:
                    return any(
                        p.plugin_id == "hello-world" and p.state is PluginState.ACTIVE
                        for p in manager.list_plugins()
                    )

                await _wait_for(_is_active)
                assert manager.get_state("hello-world") is PluginState.ACTIVE
            finally:
                await app.stop()
        finally:
            shutil.rmtree(examples_dir / "hello-world" / ".orbit", ignore_errors=True)
