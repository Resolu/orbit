"""End-to-end tests of prompt 03-05: the Core RuntimeManager, the prepared
venv and the identical in-process/subprocess lifecycle transitions.

The subprocess scenarios use the real SDK Host Agent (``python -m
orbit.sdk.host``), a real installation pipeline (which prepares the venv), the
real EventBus/Storage/UiBridge providers and a dedicated venv interpreter. The
03-04 test fixture is copied into a temporary plugins directory and adapted
there only: its manifest uses an obsolete ``runtime.entry`` key and its event
name predates the ``event.<plugin-id>.*`` namespace enforced by the real Core,
while the 03-04 tests drive it through a fake Core host with no such check.
The shipped ``hello-world`` example and the 03-04 sources are left untouched.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import LIFECYCLE_TEST_TIMEOUTS, build_permission_stack, stop_permission_stack
from orbit.core.config.manager import ConfigurationManager
from orbit.core.events.bus import EventBus
from orbit.core.manifest.validation import validate_manifest
from orbit.core.paths import resolve_orbit_paths
from orbit.core.plugins.installation.pipeline import InstallationPipeline
from orbit.core.plugins.installation.venv import SubprocessVenvPreparationStep
from orbit.core.plugins.installation.watcher import NormalizedChange, NormalizedChangeType
from orbit.core.plugins.lifecycle.manager import LifecycleManager, LifecycleTransitionFailed
from orbit.core.plugins.lifecycle.timeouts import TimeoutPolicy
from orbit.core.plugins.loader.loader import PluginLoader
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.runtime.limits import supported_limits
from orbit.core.runtime.manager import RuntimeManager, VenvNotPreparedError
from orbit.core.runtime.model import PluginIdentity
from orbit.core.sdkhost.factory import SdkContextFactory
from orbit.core.sdkhost.providers import SdkStorageProvider
from orbit.core.storage.manager import StorageManager
from orbit.ipc.messages import RpcError

pytestmark = pytest.mark.integration

_FIXTURE = Path(__file__).parents[1] / "fixtures" / "ipc_hello"
_LOG_ENV = "ORBIT_RUNTIME_TEST_LOG"
_CHILD_PID_ENV = "ORBIT_TEST_CHILD_PID"
_READY_ENV = "ORBIT_TEST_READY"


class _Stack(SimpleNamespace):
    """Fully wired runtime stack over a temporary Orbit home."""

    async def aclose(self) -> None:
        # Lifecycle first: it terminates its satellites before the RuntimeManager.
        await self.manager.stop()
        await self.runtime.stop()
        await self.config.stop()
        # The permission components stop before the bus and the registries
        # they read through (prompt 05-02, arch. 12 §2).
        await stop_permission_stack(self.permissions)
        await self.bus.stop()
        await self.loader.stop()
        await self.registry.stop()
        await self.storage.stop()


async def _make_stack(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    auto_activate: bool = False,
    overrides: str = "",
    venv_step: Any = None,
) -> _Stack:
    home = tmp_path / "home"
    monkeypatch.setenv("ORBIT_HOME", str(home))
    config_dir = home / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "orbit.toml").write_text(
        f"[plugins]\nauto_activate = {str(auto_activate).lower()}\n{overrides}",
        encoding="utf-8",
    )
    plugins_dir = home / "plugins"
    plugins_dir.mkdir(parents=True, exist_ok=True)

    storage = StorageManager(home)
    await storage.start()
    registry = PluginRegistry(storage)
    await registry.start()
    loader = PluginLoader(plugins_dir, registry)
    await loader.start()
    bus = EventBus()
    await bus.start()
    config = ConfigurationManager(resolve_orbit_paths())
    config.load()
    await config.start()
    # Since 05-02 the SDK host is wired with the real authorization stack:
    # the subprocess satellites relay their SDK calls to this core, whose
    # PermissionManager guards every invocation and event surface
    # (prompt 05-02, arch. 12 §2).
    permissions = await build_permission_stack(storage)
    factory = SdkContextFactory(
        event_bus=bus,
        configuration=config,
        storage=storage,
        permission_manager=permissions.manager,
        audit_log=permissions.audit,
    )
    runtime = RuntimeManager(bus, configuration=config, context_factory=factory)
    await runtime.start()
    manager = LifecycleManager(
        registry,
        loader,
        bus,
        configuration=config,
        context_factory=factory,
        runtime_manager=runtime,
        storage=storage,
        timeout_policy=TimeoutPolicy(defaults=LIFECYCLE_TEST_TIMEOUTS),
    )
    await manager.start()
    pipeline = InstallationPipeline(
        registry=registry,
        loader=loader,
        lifecycle=manager,
        storage=storage,
        plugins_dir=plugins_dir,
        configuration=config,
        venv_step=venv_step,
    )
    return _Stack(
        home=home,
        plugins_dir=plugins_dir,
        storage=storage,
        storage_provider=SdkStorageProvider(storage),
        registry=registry,
        loader=loader,
        bus=bus,
        config=config,
        factory=factory,
        runtime=runtime,
        manager=manager,
        pipeline=pipeline,
        permissions=permissions,
    )


async def _wait_for(predicate: Callable[[], bool], timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            msg = "Timed out waiting for the subprocess condition"
            raise AssertionError(msg)
        await asyncio.sleep(0.02)


async def _transition(stack: _Stack, plugin_id: str, target: PluginState) -> PluginState:
    handle = stack.manager.request_transition(plugin_id, target)
    return await asyncio.wait_for(handle.result(), 15)


def _manifest_text(
    plugin_id: str,
    *,
    mode: str | None = None,
    runtime_extra: str = "",
    ui: bool = False,
    config_defaults: str = "",
) -> str:
    lines = [
        "apiVersion: 1",
        f"id: {plugin_id}",
        f"name: {plugin_id}",
        "version: 0.1.0",
        f"description: Runtime test plugin {plugin_id}.",
        'orbit:\n  min: "0.1.0"',
        'sdk:\n  min: "1.0.0"',
    ]
    if mode is not None:
        lines += ["runtime:", f"  mode: {mode}", runtime_extra.rstrip("\n")]
    lines += ["entry:", "  module: plugin", "  factory: create_plugin"]
    if ui:
        lines += [
            'ui:\n  version: "1.0.0"',
            "  navigation:",
            "    - id: main",
            f"      label: {plugin_id}",
            "      icon: bot",
            f"      route: /plugins/{plugin_id}/main",
        ]
    if config_defaults:
        lines += ["config:", "  defaults:", f"    greeting: {config_defaults}"]
    return "\n".join(line for line in lines if line) + "\n"


def _write_plugin(
    plugins_dir: Path,
    plugin_id: str,
    source: str,
    *,
    mode: str | None = None,
    runtime_extra: str = "",
    ui: bool = False,
    config_defaults: str = "",
) -> Path:
    folder = plugins_dir / plugin_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plugin.py").write_text(source, encoding="utf-8")
    (folder / "orbit.plugin.yaml").write_text(
        _manifest_text(
            plugin_id,
            mode=mode,
            runtime_extra=runtime_extra,
            ui=ui,
            config_defaults=config_defaults,
        ),
        encoding="utf-8",
    )
    return folder


def _ipc_fixture(plugins_dir: Path, plugin_id: str = "ipc-hello") -> Path:
    folder = plugins_dir / plugin_id
    shutil.copytree(_FIXTURE, folder, ignore=shutil.ignore_patterns("__pycache__"))
    (folder / "plugin.py").write_text(
        (folder / "plugin.py")
        .read_text(encoding="utf-8")
        .replace("plugin.ipc_hello.started", f"event.{plugin_id}.started"),
        encoding="utf-8",
    )
    (folder / "orbit.plugin.yaml").write_text(
        _manifest_text(plugin_id, mode="subprocess", ui=True, config_defaults='"Probe hello"'),
        encoding="utf-8",
    )
    return folder


def _validated_manifest(folder: Path) -> Any:
    """Manifest of a folder, validated exactly as the pipeline validates it."""
    validation = validate_manifest(folder)
    assert validation.ok, validation.issues
    assert validation.manifest is not None
    return validation.manifest


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # pragma: no cover - other user, still alive
        return True
    return True


def _assert_reaped(pid: int) -> None:
    """A zombie would still be waitable; a Popen-reaped pid is not."""
    with pytest.raises(ChildProcessError):
        os.waitpid(pid, os.WNOHANG)


_SIMPLE_SOURCE = """\
class Simple:
    async def on_initialize(self, ctx):
        return None
    async def on_start(self, ctx):
        return None
    def on_stop(self, ctx):
        return None
def create_plugin():
    return Simple()
"""

_TRANSITIONS_SOURCE = """\
import json
import os
from pathlib import Path

def _record(event):
    path = os.environ.get("ORBIT_RUNTIME_TEST_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"event": event}) + "\\n")

class Transitions:
    async def on_initialize(self, ctx):
        _record("initialize")
    async def on_start(self, ctx):
        _record("start")
    async def on_stop(self, ctx):
        _record("stop")
    async def on_pause(self, ctx):
        _record("pause")
    async def on_resume(self, ctx):
        _record("resume")

def create_plugin():
    return Transitions()
"""

_CRASH_SOURCE = """\
import os
import threading
import time

class Crash:
    async def on_initialize(self, ctx):
        return None
    async def on_start(self, ctx):
        # The Host Agent blocks in its synchronous IPC reader after Start: a
        # loop callback would wait forever, so crash from an independent thread.
        def _crash():
            time.sleep(0.1)
            os._exit(7)
        threading.Thread(target=_crash, daemon=True).start()

def create_plugin():
    return Crash()
"""

# A cooperative on_start is replaced by a blocking synchronous hook: the Host
# Agent cannot answer Stop and even the stdin-EOF teardown stays blocked, so
# the Core must escalate to SIGTERM then SIGKILL of the whole process group.
_STUBBORN_SOURCE = """\
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

class Stubborn:
    async def on_initialize(self, ctx):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        child = subprocess.Popen(
            [sys.executable, "-c",
             "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(120)"]
        )
        Path(os.environ["ORBIT_TEST_CHILD_PID"]).write_text(str(child.pid))
        Path(os.environ["ORBIT_TEST_READY"]).write_text("ready")

    def on_start(self, ctx):
        time.sleep(120)

def create_plugin():
    return Stubborn()
"""

_OOM_SOURCE = """\
import os

class Oom:
    async def on_initialize(self, ctx):
        return None
    async def on_start(self, ctx):
        try:
            _block = bytearray(600 * 1024 * 1024)
        except MemoryError:
            os._exit(9)

def create_plugin():
    return Oom()
"""


async def test_subprocess_end_to_end_with_pipeline(tmp_path: Path, monkeypatch: Any) -> None:
    """INSTALL → venv → activate → stop → unload, with proxied SDK services."""
    stack = await _make_stack(tmp_path, monkeypatch, auto_activate=True)
    try:
        events: list[str] = []
        incidents: list[Any] = []
        stack.bus.subscribe(
            "plugin.ipc-hello.*", lambda event: events.append(event.type), consumer="e2e-plugin"
        )
        stack.bus.subscribe(
            "event.ipc-hello.*", lambda event: events.append(event.type), consumer="e2e-sdk"
        )
        stack.bus.subscribe(
            "plugin.*.process_killed", lambda event: incidents.append(event), consumer="e2e"
        )

        folder = _ipc_fixture(stack.plugins_dir)
        outcome = await stack.pipeline.install_folder(folder)
        assert outcome.kind == "installed"
        assert (folder / ".orbit" / "venv" / "bin" / "python").is_file()
        await _wait_for(
            lambda: stack.registry.get("ipc-hello").state is PluginState.ACTIVE  # type: ignore[union-attr]
        )

        status = stack.runtime.status("ipc-hello")
        assert status is not None and status.alive and status.pid > 0
        assert stack.runtime.active_plugin_ids == ("ipc-hello",)
        assert any(view.view_id == "ipc-hello.main" for view in stack.factory.ui_bridge.views())
        assert "ipc-hello.main" in stack.manager.active_registrations("ipc-hello")
        document = stack.storage_provider.get("ipc-hello", "state", "last")
        assert document is not None and document["greeting"] == "Probe hello"
        assert "plugin.ipc-hello.started" in events
        assert "event.ipc-hello.started" in events  # ctx.events.publish relayed over IPC

        assert await _transition(stack, "ipc-hello", PluginState.INSTALLED) is PluginState.INSTALLED
        assert stack.runtime.status("ipc-hello") is None
        assert stack.runtime.active_plugin_ids == ()
        assert stack.manager.active_registrations("ipc-hello") == ()
        assert not any(view.view_id == "ipc-hello.main" for view in stack.factory.ui_bridge.views())
        assert stack.loader.get_loaded("ipc-hello") is None  # no in-process code was imported
        assert stack.manager.transition_in_progress_ids() == ()
        assert incidents == []
    finally:
        await stack.aclose()


@pytest.mark.parametrize("mode", ["in-process", "subprocess"])
async def test_transitions_are_identical_in_both_modes(
    tmp_path: Path, monkeypatch: Any, mode: str
) -> None:
    plugin_id = f"same-{mode}"
    stack = await _make_stack(tmp_path / mode, monkeypatch)
    try:
        log = tmp_path / f"{mode}-hooks.jsonl"
        monkeypatch.setenv(_LOG_ENV, str(log))
        folder = _write_plugin(
            stack.plugins_dir,
            plugin_id,
            _TRANSITIONS_SOURCE,
            mode=None if mode == "in-process" else mode,
        )
        await stack.pipeline.install_folder(folder)
        assert stack.registry.get(plugin_id).state is PluginState.INSTALLED

        states: list[str] = []
        stack.bus.subscribe(
            f"plugin.{plugin_id}.state.changed",
            lambda event: states.append(event.data["new_state"]),
            consumer="transitions",
        )
        assert await _transition(stack, plugin_id, PluginState.ACTIVE) is PluginState.ACTIVE
        assert await _transition(stack, plugin_id, PluginState.PAUSED) is PluginState.PAUSED
        assert await _transition(stack, plugin_id, PluginState.ACTIVE) is PluginState.ACTIVE
        assert await _transition(stack, plugin_id, PluginState.INSTALLED) is PluginState.INSTALLED

        await _wait_for(
            lambda: (
                [json.loads(line)["event"] for line in log.read_text().splitlines()]
                == ["initialize", "start", "pause", "resume", "stop"]
            )
        )
        await _wait_for(lambda: len(states) >= 9)  # bus drains asynchronously
        assert [
            state
            for state in states
            if state
            in {
                "loading",
                "starting",
                "active",
                "pausing",
                "paused",
                "resuming",
                "stopping",
                "installed",
            }
        ] == [
            "loading",
            "starting",
            "active",
            "pausing",
            "paused",
            "resuming",
            "active",
            "stopping",
            "installed",
        ]
        assert stack.runtime.status(plugin_id) is None
    finally:
        await stack.aclose()


async def test_crash_is_confined_and_publishes_process_killed(
    tmp_path: Path, monkeypatch: Any
) -> None:
    stack = await _make_stack(tmp_path, monkeypatch, auto_activate=True)
    try:
        incidents: list[Any] = []
        stack.bus.subscribe(
            "plugin.*.process_killed", lambda event: incidents.append(event), consumer="crash"
        )
        folder = _write_plugin(stack.plugins_dir, "crasher", _CRASH_SOURCE, mode="subprocess")
        outcome = await stack.pipeline.install_folder(folder)
        assert outcome.kind == "installed"

        await _wait_for(lambda: bool(incidents))
        incident = incidents[0]
        assert incident.type == "plugin.crasher.process_killed"
        assert incident.data["plugin_id"] == "crasher"
        assert incident.data["exit_code"] == 7
        assert incident.data["reason"] == "exit"
        assert incident.data["graceful"] is False
        assert incident.data["details"]["pid"] == incident.data["pid"]
        await _wait_for(
            lambda: stack.registry.get("crasher").state is PluginState.FAILED  # type: ignore[union-attr]
        )
        assert stack.runtime.status("crasher") is None
        assert stack.manager.active_registrations("crasher") == ()

        # The Core is unchanged and still serves another plugin normally.
        healthy = _write_plugin(stack.plugins_dir, "healthy", _SIMPLE_SOURCE, mode="in-process")
        await stack.pipeline.install_folder(healthy)
        assert stack.registry.get("healthy").state is PluginState.ACTIVE  # auto-activated
        await asyncio.sleep(0.2)
        assert len(incidents) == 1  # no automatic restart policy in 03-05
    finally:
        await stack.aclose()


async def test_forced_stop_kills_process_group_without_zombies(
    tmp_path: Path, monkeypatch: Any
) -> None:
    child_file = tmp_path / "child.pid"
    ready_file = tmp_path / "ready"
    monkeypatch.setenv(_CHILD_PID_ENV, str(child_file))
    monkeypatch.setenv(_READY_ENV, str(ready_file))
    stack = await _make_stack(
        tmp_path,
        monkeypatch,
        overrides=(
            "[plugins.overrides.stubborn]\n"
            "start_timeout_seconds = 0.3\n"
            "stop_timeout_seconds = 0.2\n"
        ),
    )
    try:
        reports: list[Any] = []
        original_terminate = stack.runtime.terminate

        async def _record_terminate(handle: Any, grace: float) -> Any:
            report = await original_terminate(handle, grace)
            reports.append(report)
            return report

        monkeypatch.setattr(stack.runtime, "terminate", _record_terminate)
        folder = _write_plugin(stack.plugins_dir, "stubborn", _STUBBORN_SOURCE, mode="subprocess")
        await stack.pipeline.install_folder(folder)
        handle = stack.manager.request_transition("stubborn", PluginState.ACTIVE)
        await _wait_for(lambda: stack.runtime.status("stubborn") is not None)
        pid = stack.runtime.status("stubborn").pid  # type: ignore[union-attr]
        await _wait_for(lambda: ready_file.is_file() and child_file.is_file())
        child_pid = int(child_file.read_text(encoding="utf-8"))

        with pytest.raises(LifecycleTransitionFailed):
            await asyncio.wait_for(handle.result(), 15)
        await _wait_for(lambda: bool(reports))
        report = reports[0]
        assert report.forced and report.process_group_signalled
        assert stack.registry.get("stubborn").state is PluginState.FAILED
        assert stack.runtime.status("stubborn") is None
        assert not _pid_alive(pid) and not _pid_alive(child_pid)
        _assert_reaped(pid)
    finally:
        await stack.aclose()


async def test_graceful_terminate_closes_stdin_before_any_signal(
    tmp_path: Path, monkeypatch: Any
) -> None:
    stack = await _make_stack(tmp_path, monkeypatch)
    try:
        folder = _ipc_fixture(stack.plugins_dir)
        await stack.pipeline.install_folder(folder)
        identity = PluginIdentity(
            plugin_id="ipc-hello",
            instance_id=uuid.uuid4().hex,
            token="test-token",
            session=uuid.uuid4().hex,
            plugin_dir=folder,
            manifest_path=folder / "orbit.plugin.yaml",
        )
        handle = await stack.runtime.spawn(
            _validated_manifest(folder),
            stack.storage.provision("ipc-hello").root,
            identity,
        )
        pid = handle.pid
        params = {
            "plugin_id": "ipc-hello",
            "plugin_version": "0.1.0",
            "instance_id": identity.instance_id,
            "manifest": str(identity.effective_manifest),
            "data_dir": str(stack.storage.provision("ipc-hello").root),
            "sdk_min": "1.0.0",
        }
        await asyncio.to_thread(handle.request, "lifecycle/initialize", params, timeout_ms=5000)
        assert handle.process.stdin is not None and not handle.process.stdin.closed
        report = await stack.runtime.terminate(handle, grace=2.0)

        assert report.graceful and not report.forced and not report.process_group_signalled
        assert handle.process.stdin.closed  # stdin was closed before the grace period
        assert not _pid_alive(pid)
        _assert_reaped(pid)
        assert stack.runtime.status("ipc-hello") is None
    finally:
        await stack.aclose()


@pytest.mark.skipif(
    "RLIMIT_AS" not in supported_limits(), reason="RLIMIT_AS unavailable on this platform"
)
async def test_memory_rlimit_kill_is_detected(tmp_path: Path, monkeypatch: Any) -> None:
    stack = await _make_stack(
        tmp_path,
        monkeypatch,
        auto_activate=True,
        overrides="[plugins.overrides.oom]\nrlimit_memory_mb = 256\n",
    )
    try:
        incidents: list[Any] = []
        spawns: list[Any] = []
        original_spawn = stack.runtime.spawn

        async def _record_spawn(manifest: Any, data_dir: Path, identity: Any, **kwargs: Any) -> Any:
            handle = await original_spawn(manifest, data_dir, identity, **kwargs)
            spawns.append(handle)
            return handle

        monkeypatch.setattr(stack.runtime, "spawn", _record_spawn)
        stack.bus.subscribe(
            "plugin.*.process_killed", lambda event: incidents.append(event), consumer="oom"
        )
        folder = _write_plugin(stack.plugins_dir, "oom", _OOM_SOURCE, mode="subprocess")
        outcome = await stack.pipeline.install_folder(folder)
        assert outcome.kind == "installed"
        assert spawns and "RLIMIT_AS" in spawns[0].limits_applied

        await _wait_for(lambda: bool(incidents), timeout=30.0)
        await _wait_for(lambda: stack.runtime.status("oom") is None, timeout=30.0)
        assert incidents[0].data["plugin_id"] == "oom"
        assert incidents[0].data["exit_code"] == 9
        assert incidents[0].data["reason"] == "exit"
        assert stack.registry.get("oom").state is PluginState.FAILED
        assert incidents[0].data["pid"] == spawns[0].pid

        # The Core survives the memory exhaustion of the satellite.
        healthy = _write_plugin(stack.plugins_dir, "healthy-oom", _SIMPLE_SOURCE)
        await stack.pipeline.install_folder(healthy)
        assert stack.registry.get("healthy-oom").state is PluginState.ACTIVE  # auto-activated
    finally:
        await stack.aclose()


class _FailingInvoker:
    def install(self, python: Path, requirements: Any, timeout: float) -> str:
        msg = "pip exited with code 1: No matching distribution found for absent-package-xyz"
        raise RuntimeError(msg)


async def test_venv_failure_blocks_installation_as_installed_invalid(
    tmp_path: Path, monkeypatch: Any
) -> None:
    stack = await _make_stack(
        tmp_path,
        monkeypatch,
        venv_step=SubprocessVenvPreparationStep(invoker=_FailingInvoker()),
    )
    try:
        marker = tmp_path / "plugin-code-ran"
        source = (
            "from pathlib import Path\n"
            f"Path({str(marker)!r}).write_text('executed', encoding='utf-8')\n"
            "def create_plugin(): return object()\n"
        )
        folder = _write_plugin(
            stack.plugins_dir,
            "broken-venv",
            source,
            mode="subprocess",
            runtime_extra="  dependencies: requirements.txt\n",
        )
        (folder / "requirements.txt").write_text("absent-package-xyz\n")

        outcome = await stack.pipeline.install_folder(folder)
        assert outcome.kind == "blocked"
        record = stack.registry.get("broken-venv")
        assert record is not None and record.state is PluginState.INSTALLED_INVALID
        assert record.error_cause is not None and record.error_cause.control == "runtime"
        assert "absent-package-xyz" in (record.error_cause.message or "")
        assert not marker.exists()  # INSTALL-001: no plugin code was executed
        assert not (folder / ".orbit" / "venv-state.json").exists()
        assert stack.runtime.active_plugin_ids == ()
    finally:
        await stack.aclose()


async def test_invalid_spawn_token_is_refused(tmp_path: Path, monkeypatch: Any) -> None:
    stack = await _make_stack(tmp_path, monkeypatch)
    try:
        incidents: list[Any] = []
        stack.bus.subscribe(
            "plugin.*.process_killed", lambda event: incidents.append(event), consumer="token"
        )
        folder = _ipc_fixture(stack.plugins_dir)
        await stack.pipeline.install_folder(folder)
        identity = PluginIdentity(
            plugin_id="ipc-hello",
            instance_id=uuid.uuid4().hex,
            token="right-token",
            peer_token="wrong-token",  # RT-003: the Core expects a different token
            session=uuid.uuid4().hex,
            plugin_dir=folder,
            manifest_path=folder / "orbit.plugin.yaml",
        )
        handle = await stack.runtime.spawn(
            _validated_manifest(folder),
            stack.storage.provision("ipc-hello").root,
            identity,
        )
        with pytest.raises(RpcError) as caught:
            await asyncio.to_thread(
                handle.request,
                "lifecycle/initialize",
                {
                    "plugin_id": "ipc-hello",
                    "plugin_version": "0.1.0",
                    "instance_id": identity.instance_id,
                    "manifest": str(identity.effective_manifest),
                    "data_dir": str(stack.storage.provision("ipc-hello").root),
                    "sdk_min": "1.0.0",
                },
                timeout_ms=3000,
            )
        assert caught.value.canonical == "AuthenticationError"
        report = await stack.runtime.terminate(handle, grace=0.5)
        assert report.exit_code == 1 or report.signal is not None
        assert incidents == []  # expected refusal, not a process incident
    finally:
        await stack.aclose()


async def test_missing_venv_refuses_spawn_with_a_clear_error(
    tmp_path: Path, monkeypatch: Any
) -> None:
    stack = await _make_stack(tmp_path, monkeypatch)
    try:
        folder = _ipc_fixture(stack.plugins_dir)  # deliberately NOT installed
        identity = PluginIdentity(
            plugin_id="ipc-hello",
            instance_id=uuid.uuid4().hex,
            token="token",
            session=uuid.uuid4().hex,
            plugin_dir=folder,
        )
        with pytest.raises(VenvNotPreparedError, match="installation pipeline"):
            await stack.runtime.spawn(
                _validated_manifest(folder),
                stack.storage.provision("ipc-hello").root,
                identity,
            )
        assert stack.runtime.active_plugin_ids == ()
    finally:
        await stack.aclose()


async def test_folder_removed_while_active_stops_satellite_and_keeps_data(
    tmp_path: Path, monkeypatch: Any
) -> None:
    stack = await _make_stack(tmp_path, monkeypatch, auto_activate=True)
    try:
        folder = _ipc_fixture(stack.plugins_dir)
        await stack.pipeline.install_folder(folder)
        await _wait_for(
            lambda: stack.registry.get("ipc-hello").state is PluginState.ACTIVE  # type: ignore[union-attr]
        )
        pid = stack.runtime.status("ipc-hello").pid  # type: ignore[union-attr]

        shutil.rmtree(folder)
        outcome = await stack.pipeline.handle_change(
            NormalizedChange(
                NormalizedChangeType.DIR_DISAPPEARED,
                folder.name,
                folder,
                time.monotonic(),
            )
        )
        assert outcome.kind == "uninstalled"  # implicit uninstall keeps the data
        record = stack.registry.get("ipc-hello")
        assert record is not None and record.state is PluginState.UNINSTALLED_DATA
        assert stack.runtime.status("ipc-hello") is None
        assert not _pid_alive(pid)
        _assert_reaped(pid)
        assert stack.storage.provision("ipc-hello").root.is_dir()  # DEC-V17: data kept
    finally:
        await stack.aclose()
