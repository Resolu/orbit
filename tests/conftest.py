"""Shared fixtures and fake-plugin builders for the PluginLoader tests
(prompt 02-03 §8: fake plugins created in temporary directories, never in
``examples/``)."""

from __future__ import annotations

import shutil
import textwrap
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Final

import pytest

from orbit.core.events.bus import EventBus
from orbit.core.permissions.audit import AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry
from orbit.core.permissions.capabilities import CapabilityRegistry
from orbit.core.permissions.manager import PermissionManager
from orbit.core.plugins.installation.pipeline import InstallationPipeline
from orbit.core.plugins.installation.watcher import InstallationWatcher
from orbit.core.plugins.lifecycle.manager import LifecycleManager
from orbit.core.plugins.lifecycle.timeouts import LifecycleTimeouts, TimeoutPolicy
from orbit.core.plugins.loader.loader import PluginLoader
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.storage.manager import StorageManager

MANIFEST_FILE: Final[str] = "orbit.plugin.yaml"
ENTRY_MODULE: Final[str] = "plugin"

#: Core/SDK versions the fake manifests target (the examples of the project
#: target an Orbit 1.x, see the 02-01 test suite for the same convention).
CORE_VERSION: Final[str] = "1.2.0"
SDK_VERSION: Final[str] = "1.2.0"


def _make_manifest(
    plugin_id: str = "fake-plugin",
    version: str = "0.1.0",
    *,
    mode: str | None = None,
    factory: str = "create_plugin",
    module: str = ENTRY_MODULE,
    orbit_min: str = "1.0.0",
    sdk_min: str = "1.0.0",
) -> str:
    """A minimal, valid in-process manifest (arch. 05 §5.1 shape).

    ``orbit_min``/``sdk_min`` default to the 1.x examples convention; pass
    the real Core version (``0.1.0``) for tests running against the actual
    compatibility control (integration tests on a real Core startup).
    """
    lines = [
        "apiVersion: 1",
        f"id: {plugin_id}",
        "name: Fake Plugin",
        f"version: {version}",
        "description: Fake plugin for loader tests.",
        "orbit:",
        f'  min: "{orbit_min}"',
        "sdk:",
        f'  min: "{sdk_min}"',
        "entry:",
        f"  module: {module}",
        f"  factory: {factory}",
    ]
    if mode is not None:
        lines += ["runtime:", f"  mode: {mode}"]
    return "\n".join(lines) + "\n"


def _make_entry_source(
    *,
    factory: str = "create_plugin",
    instance_tag: str = "fake-instance",
    import_lines: str = "",
) -> str:
    """Entry module counting its factory calls in a module global.

    ``create_plugin`` returns a tagged tuple so tests can assert instance
    identity and how many times the factory ran (PLUGIN-CLS-001 evidence).
    """
    return (
        f"{import_lines}"
        "CALLS = 0\n\n\n"
        f"def {factory}():\n"
        "    global CALLS\n"
        "    CALLS = CALLS + 1\n"
        f"    return ({instance_tag!r}, CALLS)\n"
    )


def _write_plugin_dir(
    plugins_dir: Path,
    name: str,
    *,
    manifest: str | None = None,
    entry: str | None = None,
    extra_files: dict[str, str] | None = None,
) -> Path:
    """Create a fake plugin folder inside ``plugins_dir`` and return its path.

    Args:
        plugins_dir: The plugins directory (created if missing).
        name: Folder name of the plugin.
        manifest: Manifest text; ``None`` writes no manifest file at all
            (the folder is listed with a cause by the scan).
        entry: Content of the ``plugin.py`` entry module.
        extra_files: Additional files keyed by path relative to the folder.
    """
    plugins_dir.mkdir(parents=True, exist_ok=True)
    folder = plugins_dir / name
    folder.mkdir(exist_ok=True)
    if manifest is not None:
        (folder / MANIFEST_FILE).write_text(manifest, encoding="utf-8")
    if entry is not None:
        (folder / f"{ENTRY_MODULE}.py").write_text(entry, encoding="utf-8")
    for relative, content in (extra_files or {}).items():
        path = folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return folder


# --- Fixtures exposing the builders to the test modules ----------------------


@pytest.fixture(name="make_manifest")
def _make_manifest_fixture():
    """Builder of a minimal valid manifest text."""
    return _make_manifest


@pytest.fixture(name="make_entry_source")
def _make_entry_source_fixture():
    """Builder of a fake entry module counting its factory calls."""
    return _make_entry_source


@pytest.fixture(name="write_plugin_dir")
def _write_plugin_dir_fixture():
    """Builder of a fake plugin folder in a temporary plugins directory."""
    return _write_plugin_dir


# --- Lifecycle test helpers (prompt 02-04) -------------------------------------

#: Environment variable pointing to the JSON-lines log the fake lifecycle
#: plugins append to (hook call order evidence, read by the tests).
LIFECYCLE_LOG_ENV: Final[str] = "ORBIT_TEST_LIFECYCLE_LOG"

_LIFECYCLE_ENTRY_TEMPLATE: Final[str] = '''\
"""Fake lifecycle plugin generated by the prompt 02-04 test suite."""

import asyncio
import json
import os

CALLS: list = []


def _record(event):
    CALLS.append(event)
    path = os.environ.get({log_env!r})
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({{"event": event}}) + "\\n")


def create_plugin():
    return Plugin()


class Plugin:
    {hook_prefix}def on_initialize(self, ctx):
{init}
    {hook_prefix}def on_start(self, ctx):
{start}
    {hook_prefix}def on_stop(self, ctx):
{stop}
    {hook_prefix}def on_pause(self, ctx):
{pause}
    {hook_prefix}def on_resume(self, ctx):
{resume}
'''


def _make_lifecycle_entry_source(
    *,
    init: str = '_record("initialize")',
    start: str = '_record("start")',
    stop: str = '_record("stop")',
    pause: str = '_record("pause")',
    resume: str = '_record("resume")',
    sync: bool = False,
) -> str:
    """An entry module whose hooks record their calls (JSON-lines log).

    Each hook body is a Python snippet (statement list) written by the test;
    ``ctx`` is the minimal lifecycle context (identity + ``register(key,
    undo)`` + ``registrations()``). The recording goes both to a module
    global and to ``ORBIT_TEST_LIFECYCLE_LOG`` when the test sets it.

    With ``sync=True`` the hooks are plain functions (run by the Core off the
    loop via ``asyncio.to_thread``): used for the timeout scenarios, where a
    blocking ``time.sleep`` must not block the event loop.
    """
    prefix = "" if sync else "async "
    return _LIFECYCLE_ENTRY_TEMPLATE.format(
        log_env=LIFECYCLE_LOG_ENV,
        hook_prefix=prefix,
        init=textwrap.indent(textwrap.dedent(init).strip("\n"), " " * 8),
        start=textwrap.indent(textwrap.dedent(start).strip("\n"), " " * 8),
        stop=textwrap.indent(textwrap.dedent(stop).strip("\n"), " " * 8),
        pause=textwrap.indent(textwrap.dedent(pause).strip("\n"), " " * 8),
        resume=textwrap.indent(textwrap.dedent(resume).strip("\n"), " " * 8),
    )


@pytest.fixture(name="make_lifecycle_entry_source")
def _make_lifecycle_entry_source_fixture():
    """Builder of a fake entry module with instrumented lifecycle hooks."""
    return _make_lifecycle_entry_source


# --- Permission stack helper (prompt 05-02 integration tests) -------------------


class PermissionComponents(SimpleNamespace):
    """Started permission truth layer over a shared StorageManager."""


async def build_permission_stack(
    storage: StorageManager, *, event_bus: EventBus | None = None
) -> PermissionComponents:
    """Build and start the real permission components over ``storage``.

    Since 05-02 the SDK host refuses every capability invocation and event
    publish/subscription without an authorization engine (arch. 12 §2): the
    integration stacks that wire an ``SdkContextFactory`` therefore build this
    stack and pass ``permission_manager``/``audit_log`` to the factory.

    With ``event_bus`` the grant changes are published on the bus
    (``core.grant.changed``, prompt 05-01) through the injected callback —
    the same wiring as the bootstrap (the registry never imports the
    EventBus, CORE-003).
    """
    audit = AuditLog(storage)
    await audit.start()
    capabilities = CapabilityRegistry(storage)
    await capabilities.start()
    grant_on_change = None
    if event_bus is not None:
        grant_producer = event_bus.create_producer("core.authorization")

        def grant_on_change(grant: Any, action: str) -> None:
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

    authorization = AuthorizationRegistry(storage, audit, on_change=grant_on_change)
    await authorization.start()
    manager = PermissionManager(
        capability_registry=capabilities,
        authorization_registry=authorization,
        audit_log=audit,
    )
    await manager.start()
    return PermissionComponents(
        audit=audit, capabilities=capabilities, authorization=authorization, manager=manager
    )


async def stop_permission_stack(permissions: PermissionComponents) -> None:
    """Stop the permission components in reverse start order."""
    await permissions.manager.stop()
    await permissions.authorization.stop()
    await permissions.capabilities.stop()
    await permissions.audit.stop()


# --- Lifecycle stack factory (prompt 02-04 unit + integration tests) -----------

#: Short timeouts so the timeout scenarios stay fast; the reference values of
#: arch. 06 §4 are asserted in the dedicated timeouts unit test.
LIFECYCLE_TEST_TIMEOUTS: Final[LifecycleTimeouts] = LifecycleTimeouts(
    initialize=0.5, start=0.5, stop=0.5, pause=0.5, resume=0.5
)


class LifecycleStack(SimpleNamespace):
    """Wired lifecycle stack: storage → registry → loader → bus → manager."""

    async def aclose(self) -> None:
        # Since 05-02 the SDK host may be wired with the real authorization
        # stack (prompt 05-02): the permission components, when present, stop
        # before the bus and the registries they read through.
        if getattr(self, "permissions", None) is not None:
            await stop_permission_stack(self.permissions)
        await self.manager.stop()
        await self.bus.stop()
        await self.loader.stop()
        await self.registry.stop()
        await self.storage.stop()


@pytest.fixture(name="lifecycle_stack_factory")
async def _lifecycle_stack_factory(tmp_path: Path):
    """Factory of wired lifecycle stacks over a temporary Orbit home.

    ``factory(home=None, timeout_policy=None)`` builds and starts a fresh
    stack; every created stack is stopped at teardown (reversed order).
    """
    stacks: list[LifecycleStack] = []

    async def _make(
        home: Path | None = None,
        *,
        timeout_policy: TimeoutPolicy | None = None,
        configuration: Any = None,
    ) -> LifecycleStack:
        home = home if home is not None else tmp_path / f"home-{len(stacks)}"
        storage = StorageManager(home)
        await storage.start()
        registry = PluginRegistry(storage)
        await registry.start()
        plugins_dir = home / "plugins"
        plugins_dir.mkdir(parents=True, exist_ok=True)
        loader = PluginLoader(plugins_dir, registry)
        await loader.start()
        bus = EventBus()
        await bus.start()
        manager = LifecycleManager(
            registry,
            loader,
            bus,
            timeout_policy=timeout_policy
            if timeout_policy is not None
            else TimeoutPolicy(defaults=LIFECYCLE_TEST_TIMEOUTS),
            configuration=configuration,
        )
        await manager.start()
        stack = LifecycleStack(
            home=home,
            storage=storage,
            registry=registry,
            loader=loader,
            bus=bus,
            manager=manager,
            plugins_dir=plugins_dir,
        )
        stacks.append(stack)
        return stack

    yield _make
    for stack in reversed(stacks):
        await stack.aclose()


def _lifecycle_manifest(
    plugin_id: str = "demo-plugin",
    *,
    version: str = "0.1.0",
    capabilities: list[tuple[str, str]] | None = None,
) -> str:
    """A manifest targeting the real Core/SDK versions (0.1.0), with the
    optional declared capabilities of MANIFEST-001 scenarios."""
    lines = [
        "apiVersion: 1",
        f"id: {plugin_id}",
        "name: Lifecycle Demo",
        f"version: {version}",
        "description: Fake plugin for lifecycle tests.",
        "orbit:",
        '  min: "0.1.0"',
        "sdk:",
        '  min: "0.1.0"',
        "entry:",
        "  module: plugin",
        "  factory: create_plugin",
    ]
    if capabilities:
        lines.append("capabilities:")
        for kind, name in capabilities:
            lines += [f"  - kind: {kind}", f"    name: {name}", f"    description: {name}"]
    return "\n".join(lines) + "\n"


@pytest.fixture(name="make_lifecycle_plugin")
def _make_lifecycle_plugin_fixture(write_plugin_dir, make_lifecycle_entry_source):
    """Builder of a complete fake plugin folder (manifest + hook entry)."""

    def _make(
        plugins_dir: Path,
        name: str = "demo-plugin",
        *,
        entry: str | None = None,
        capabilities: list[tuple[str, str]] | None = None,
        version: str = "0.1.0",
    ) -> Path:
        return write_plugin_dir(
            plugins_dir,
            name,
            manifest=_lifecycle_manifest(name, version=version, capabilities=capabilities),
            entry=entry if entry is not None else make_lifecycle_entry_source(),
        )

    return _make


def register_lifecycle_plugin(stack: LifecycleStack, folder: Path, plugin_id: str) -> None:
    """Register a fake plugin folder in the stack's registry (pipeline stub:
    the installation pipeline of prompt 02-05 will do this for real)."""
    stack.registry.register_installed(
        plugin_id=plugin_id,
        name="Lifecycle Demo",
        version="0.1.0",
        execution_mode="in-process",
        folder_path=str(folder),
        folder_fingerprint="fp-lifecycle",
    )


# --- Installation stack factory (prompt 02-05 integration tests) ---------------

#: Short delays of the installation watcher in tests (the production values
#: are the defaults of arch. 08: stability 2 s, poll 1 s, replace window 2 s).
INSTALLATION_TEST_DELAYS: Final[dict[str, float]] = {
    "stability": 0.2,
    "probe": 0.02,
    "poll": 0.05,
    "replace_window": 0.3,
    "recheck": 0.02,
}


class InstallationStack(SimpleNamespace):
    """Wired installation stack: lifecycle stack + pipeline + watcher."""

    async def aclose(self) -> None:
        await self.watcher.stop()
        await self.manager.stop()
        await self.bus.stop()
        await self.loader.stop()
        await self.registry.stop()
        await self.audit.stop()
        await self.storage.stop()


@pytest.fixture(name="installation_stack_factory")
async def _installation_stack_factory(tmp_path: Path):
    """Factory of wired installation stacks over a temporary Orbit home.

    ``factory(home=None, backend="polling", configuration=None)`` builds and
    starts a fresh stack (storage -> registry -> loader -> bus -> lifecycle
    manager -> installation pipeline -> installation watcher) with the short
    test delays; every created stack is stopped at teardown (reversed order).
    """
    stacks: list[InstallationStack] = []

    async def _make(
        home: Path | None = None,
        *,
        backend: str = "polling",
        configuration: Any = None,
    ) -> InstallationStack:
        home = home if home is not None else tmp_path / f"home-{len(stacks)}"
        storage = StorageManager(home)
        await storage.start()
        audit = AuditLog(storage)
        await audit.start()
        registry = PluginRegistry(storage)
        await registry.start()
        plugins_dir = home / "plugins"
        plugins_dir.mkdir(parents=True, exist_ok=True)
        loader = PluginLoader(plugins_dir, registry)
        await loader.start()
        bus = EventBus()
        await bus.start()
        manager = LifecycleManager(
            registry,
            loader,
            bus,
            timeout_policy=TimeoutPolicy(defaults=LIFECYCLE_TEST_TIMEOUTS),
            configuration=configuration,
        )
        await manager.start()
        pipeline = InstallationPipeline(
            registry=registry,
            loader=loader,
            lifecycle=manager,
            storage=storage,
            plugins_dir=plugins_dir,
            configuration=configuration,
            audit_log=audit,
        )
        watcher = InstallationWatcher(
            plugins_dir,
            pipeline.handle_change,
            transition_gate=manager.is_transition_in_progress,
            backend=backend,
            stability_seconds=INSTALLATION_TEST_DELAYS["stability"],
            probe_interval_seconds=INSTALLATION_TEST_DELAYS["probe"],
            poll_interval_seconds=INSTALLATION_TEST_DELAYS["poll"],
            replace_window_seconds=INSTALLATION_TEST_DELAYS["replace_window"],
            recheck_interval_seconds=INSTALLATION_TEST_DELAYS["recheck"],
            startup_scan=pipeline.reconcile_missing_folders,
        )
        await watcher.start()
        stack = InstallationStack(
            home=home,
            storage=storage,
            registry=registry,
            loader=loader,
            bus=bus,
            manager=manager,
            pipeline=pipeline,
            watcher=watcher,
            plugins_dir=plugins_dir,
            audit=audit,
        )
        stacks.append(stack)
        return stack

    yield _make
    for stack in reversed(stacks):
        await stack.aclose()


@pytest.fixture(name="hello_world_dir")
def _hello_world_dir() -> Path:
    """Path to the ``examples/hello-world`` demonstration plugin."""
    return Path(__file__).parents[1] / "examples" / "hello-world"


@pytest.fixture(name="copy_hello_world")
def _copy_hello_world(hello_world_dir: Path) -> Callable[[Path, str], Path]:
    """Copy ``examples/hello-world`` into a target ``plugins_dir``."""

    def _copy(plugins_dir: Path, folder_name: str = "hello-world") -> Path:
        target = plugins_dir / folder_name
        shutil.copytree(
            hello_world_dir,
            target,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".orbit"),
        )
        return target

    return _copy
