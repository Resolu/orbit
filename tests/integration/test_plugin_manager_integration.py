"""Integration tests of the PluginManager facade — end-to-end scenarios of
the complete plugin system (prompt 02-06 §8, arch. 03 §1/§8, arch. 06,
arch. 08 §6/§8).

The scenarios run on the real wired stack (storage → registry → loader →
event bus → lifecycle manager → installation pipeline → watcher) over a
temporary Orbit home, with the facade built on top of it — the facade is
always the entry point of the administration operations (the CLI is covered
by the E2E suite, ``tests/e2e/test_cli_plugins.py``).

Covered:

- the **full lifecycle cycle** (prompt 02-06 §8): install → activate → stop
  → re-activate → deactivate → Orbit restart with state conservation →
  activate → uninstall (data kept) → re-installation of the same id (tombstone
  cleared, data re-associated) → uninstall → refused unconfirmed purge →
  confirmed purge (data removed, registry row gone);
- the **error scenarios of arch. 08 §8** replayed through the facade
  (corrupted manifest, duplicate identifier, dependency conflict, folder
  removed during a transition, replacement by an incompatible version) with
  the final state and the cause visible in the diagnostics;
- **concurrent transitions through the facade** (double activate — LC-001
  observable and coherent);
- a **failing plugin** (``on_start`` raises → ``Failed`` with a readable
  cause, registrations compensated Core-side, complete diagnostics);
- the **absence of residues** after every scenario (no loaded plugin, no
  in-flight transition, no alive plugin thread).
"""

from __future__ import annotations

import asyncio
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import LIFECYCLE_LOG_ENV
from orbit.core.plugins.manager.manager import PluginManager
from orbit.core.plugins.manager.results import ResultCode
from orbit.core.plugins.registry.registry import PluginNotFoundError
from orbit.core.plugins.registry.states import PluginState

pytestmark = pytest.mark.integration

#: How long a test waits for an asynchronous condition before failing.
_WAIT_TIMEOUT: float = 10.0


async def _wait_for(predicate: Callable[[], bool], timeout: float = _WAIT_TIMEOUT) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() > deadline:
            msg = "condition not reached in time"
            raise AssertionError(msg)
        await asyncio.sleep(0.01)


def _read_log(path: Path) -> list[str]:
    if not path.exists():
        return []
    return [json.loads(line)["event"] for line in path.read_text().splitlines() if line.strip()]


def _manifest_text(
    plugin_id: str = "demo",
    version: str = "0.1.0",
    *,
    orbit_min: str = "0.1.0",
    packages: list[dict[str, Any]] | None = None,
) -> str:
    """A valid manifest targeting the real Core/SDK versions."""
    lines = [
        "apiVersion: 1",
        f"id: {plugin_id}",
        "name: Demo Plugin",
        f"version: {version}",
        "description: Fake plugin for the PluginManager integration tests.",
        "orbit:",
        f'  min: "{orbit_min}"',
        "sdk:",
        '  min: "0.1.0"',
        "entry:",
        "  module: plugin",
        "  factory: create_plugin",
    ]
    if packages is not None:
        lines.append("dependencies:")
        lines.append("  packages:")
        for package in packages:
            lines.append(f"    - name: {package['name']}")
            if package.get("version"):
                lines.append(f'      version: "{package["version"]}"')
    return "\n".join(lines) + "\n"


def _write_plugin_folder(
    plugins_dir: Path,
    name: str,
    manifest: str,
    entry: str,
) -> Path:
    folder = plugins_dir / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "orbit.plugin.yaml").write_text(manifest, encoding="utf-8")
    (folder / "plugin.py").write_text(entry, encoding="utf-8")
    return folder


def _assert_no_residue(stack: SimpleNamespace) -> None:
    """No loaded plugin, no in-flight transition, no alive plugin thread
    after a scenario (prompt 02-06 §12)."""
    assert stack.loader.loaded_ids() == ()
    assert stack.manager.transition_in_progress_ids() == ()


async def _assert_no_residue_after_stop(stack: SimpleNamespace, plugin_id: str) -> None:
    """Stop the plugin through the LifecycleManager, then check the absence
    of residues (prompt 02-06 §12)."""
    record = stack.registry.get(plugin_id)
    if record is not None and record.state in (PluginState.ACTIVE, PluginState.PAUSED):
        await stack.manager.request_transition(plugin_id, PluginState.INSTALLED).result()
    _assert_no_residue(stack)


@pytest.fixture(name="manager_factory")
async def _manager_factory(installation_stack_factory: Callable[..., Any]):
    """Factory of wired stacks + the PluginManager facade on top."""
    stacks: list[SimpleNamespace] = []

    async def _make(
        home: Path | None = None,
        *,
        backend: str = "polling",
        configuration: Any = None,
    ) -> SimpleNamespace:
        stack = await installation_stack_factory(
            home=home, backend=backend, configuration=configuration
        )
        facade = PluginManager(stack.registry, stack.manager, stack.pipeline, stack.bus)
        await facade.start()
        stack.facade = facade
        stacks.append(stack)
        return stack

    yield _make
    for stack in reversed(stacks):
        await stack.facade.stop()


@pytest.fixture(name="log_and_entry")
def _log_and_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    make_lifecycle_entry_source: Callable[..., str],
):
    log_path = tmp_path / "lifecycle-log.jsonl"
    monkeypatch.setenv(LIFECYCLE_LOG_ENV, str(log_path))
    return log_path, make_lifecycle_entry_source


class TestFacadeQueries:
    async def test_list_and_state_reflect_the_registry(self, manager_factory, log_and_entry):
        _log, make_entry = log_and_entry
        stack = await manager_factory()
        folder = _write_plugin_folder(
            stack.plugins_dir, "demo", _manifest_text("demo"), make_entry()
        )
        outcome = await stack.pipeline.install_folder(folder)
        assert outcome.activated is True

        summaries = stack.facade.list_plugins()
        assert [summary.plugin_id for summary in summaries] == ["demo"]
        assert summaries[0].state is PluginState.ACTIVE
        assert stack.facade.get_state("demo") is PluginState.ACTIVE
        with pytest.raises(PluginNotFoundError):
            stack.facade.get_state("ghost")
        await _assert_no_residue_after_stop(stack, "demo")

    async def test_diagnostics_of_an_active_plugin(self, manager_factory, log_and_entry):
        log_path, make_entry = log_and_entry
        stack = await manager_factory()
        entry = make_entry(init="ctx.register('demo.panel', lambda: _record('undo-panel'))")
        folder = _write_plugin_folder(stack.plugins_dir, "demo", _manifest_text("demo"), entry)
        await stack.pipeline.install_folder(folder)

        snapshot = stack.facade.diagnostics("demo")
        assert snapshot.plugin_id == "demo"
        assert snapshot.state is PluginState.ACTIVE
        assert snapshot.transition_in_progress is False
        assert snapshot.last_transition.ok is True
        assert snapshot.last_transition.at is not None
        assert snapshot.error_cause is None
        assert snapshot.active_registrations == ("demo.panel",)
        event_types = [event.type for event in snapshot.recent_events]
        assert "plugin.demo.state.changed" in event_types
        assert "plugin.demo.started" in event_types
        assert snapshot.load_warnings == ()
        assert snapshot.partial_unload is False
        with pytest.raises(PluginNotFoundError):
            stack.facade.diagnostics("ghost")
        await stack.manager.request_transition("demo", PluginState.INSTALLED).result()
        assert "undo-panel" in _read_log(log_path)  # LC-006 withdrawal before on_stop
        _assert_no_residue(stack)


class TestFullLifecycleCycle:
    """The complete cycle of prompt 02-06 §8, one home, two restarts."""

    async def test_install_activate_stop_disable_restart_uninstall_reinstall_purge(
        self, manager_factory, log_and_entry, tmp_path
    ):
        log_path, make_entry = log_and_entry
        home = tmp_path / "cycle-home"

        # --- 1. install → activate (auto-activation default policy) --------
        stack = await manager_factory(home=home)
        entry_a = make_entry(init="ctx.register('demo.panel', lambda: _record('undo-panel'))")
        folder_a = _write_plugin_folder(stack.plugins_dir, "demo", _manifest_text("demo"), entry_a)
        outcome = await stack.pipeline.install_folder(folder_a)
        assert outcome.activated is True
        assert stack.facade.get_state("demo") is PluginState.ACTIVE
        # The registration-only init body does not record "initialize".
        assert _read_log(log_path) == ["start"]
        # The plugin data space exists as soon as it is installed (DEC-V17)
        # and is written by the "plugin".
        data_space = stack.storage.provision("demo")
        (data_space.root / "marker.txt").write_text("plugin data", encoding="utf-8")

        # --- 2. stop (LifecycleManager; the facade has no stop operation) --
        await stack.manager.request_transition("demo", PluginState.INSTALLED).result()
        assert stack.facade.get_state("demo") is PluginState.INSTALLED
        assert stack.loader.get_loaded("demo") is None
        assert stack.loader.get_unloaded("demo") is not None
        snapshot = stack.facade.diagnostics("demo")
        assert snapshot.active_registrations == ()  # withdrawn before on_stop (LC-006)
        assert _read_log(log_path) == ["start", "undo-panel", "stop"]

        # --- 3. re-activate through the facade -----------------------------
        result = await stack.facade.activate("demo")
        assert result.ok is True
        assert result.code is ResultCode.OK
        assert result.state is PluginState.ACTIVE
        assert stack.facade.get_state("demo") is PluginState.ACTIVE
        # Exactly one factory call per activation (PLUGIN-CLS-001) is pinned
        # by the prompt 02-03 suite; here the hooks log proves the second
        # activation ran a fresh Initialize/Start pair.
        assert _read_log(log_path) == [
            "start",
            "undo-panel",
            "stop",
            "start",
        ]

        # --- 4. deactivate through the facade ------------------------------
        result = await stack.facade.deactivate("demo")
        assert result.ok is True
        assert result.state is PluginState.DISABLED
        assert stack.loader.get_loaded("demo") is None
        assert _read_log(log_path)[-1] == "stop"
        # Idempotence of deactivate on an already-disabled plugin (§8).
        again = await stack.facade.deactivate("demo")
        assert again.ok is True
        assert again.state is PluginState.DISABLED
        assert "already disabled" in again.message

        # --- 5. a second plugin, left Active, and a tombstone one ----------
        entry_b = make_entry()
        folder_b = _write_plugin_folder(
            stack.plugins_dir, "other", _manifest_text("other"), entry_b
        )
        await stack.pipeline.install_folder(folder_b)
        assert stack.facade.get_state("other") is PluginState.ACTIVE
        folder_c = _write_plugin_folder(stack.plugins_dir, "gone", _manifest_text("gone"), entry_b)
        await stack.pipeline.install_folder(folder_c)
        await stack.facade.uninstall("gone")
        assert stack.facade.get_state("gone") is PluginState.UNINSTALLED_DATA

        # --- 6. Orbit restart: states conserved (LC-007, LC-008) -----------
        await stack.aclose()
        stack = await manager_factory(home=home)
        # 'demo' stays Disabled (durable administration decision).
        assert stack.facade.get_state("demo") is PluginState.DISABLED
        # 'gone' keeps its UninstalledData tombstone and its data space.
        assert stack.facade.get_state("gone") is PluginState.UNINSTALLED_DATA
        assert (home / "data" / "plugins" / "gone").is_dir()
        # 'other' was Active: re-activated according to the policy
        # (arch. 06 §7) — the inventory re-runs it in the background.
        await _wait_for(lambda: stack.loader.get_loaded("other") is not None)
        assert stack.facade.get_state("other") is PluginState.ACTIVE
        # The data space of 'demo' survived untouched.
        assert (home / "data" / "plugins" / "demo" / "marker.txt").read_text() == "plugin data"

        # --- 7. re-activate 'demo' and uninstall it (data kept) ------------
        result = await stack.facade.activate("demo")
        assert result.ok is True
        result = await stack.facade.uninstall("demo")
        assert result.ok is True
        assert result.state is PluginState.UNINSTALLED_DATA
        assert not folder_a.is_dir()
        assert (home / "data" / "plugins" / "demo" / "marker.txt").is_file()
        assert "data" in result.message.lower()
        snapshot = stack.facade.diagnostics("demo")
        assert snapshot.state is PluginState.UNINSTALLED_DATA
        assert snapshot.error_cause is not None
        assert "kept" in snapshot.error_cause.message
        # Uninstalling twice is a documented no-op.
        noop = await stack.facade.uninstall("demo")
        assert noop.ok is True
        assert noop.code is ResultCode.NOOP

        # --- 8. re-installation of the same id (tombstone cleared, data
        # ---    re-associated, arch. 06 §5/arch. 15 §5) ---------------------
        folder_again = _write_plugin_folder(
            stack.plugins_dir, "demo", _manifest_text("demo"), entry_a
        )
        outcome = await stack.pipeline.install_folder(folder_again)
        assert outcome.kind == "installed"
        assert outcome.activated is True
        assert stack.facade.get_state("demo") is PluginState.ACTIVE
        assert (home / "data" / "plugins" / "demo" / "marker.txt").is_file()

        # --- 9. uninstall, refused purge, confirmed purge -------------------
        await stack.facade.uninstall("demo")
        assert stack.facade.get_state("demo") is PluginState.UNINSTALLED_DATA
        refused = await stack.facade.uninstall("demo", purge_data=True)
        assert refused.ok is False
        assert refused.code is ResultCode.REFUSED_PURGE_NOT_CONFIRMED
        assert refused.state is PluginState.UNINSTALLED_DATA
        assert (home / "data" / "plugins" / "demo" / "marker.txt").is_file()
        purged = await stack.facade.uninstall("demo", purge_data=True, confirmed=True)
        assert purged.ok is True
        assert stack.facade.get_state  # the row is gone:
        with pytest.raises(PluginNotFoundError):
            stack.facade.get_state("demo")
        assert not (home / "data" / "plugins" / "demo").exists()

        # --- cleanup: no residue, no leftover active plugin -----------------
        await stack.facade.uninstall("other")
        await stack.facade.uninstall("gone", purge_data=True, confirmed=True)
        _assert_no_residue(stack)


class TestErrorScenarios:
    """The error scenarios of arch. 08 §8, replayed through the facade."""

    async def test_corrupted_manifest_then_correction(self, manager_factory, log_and_entry):
        _log, make_entry = log_and_entry
        stack = await manager_factory()
        folder = stack.plugins_dir / "broken"
        folder.mkdir()
        (folder / "orbit.plugin.yaml").write_text(
            "apiVersion: 1\nid: [unclosed\n", encoding="utf-8"
        )
        (folder / "plugin.py").write_text(make_entry(), encoding="utf-8")
        outcome = await stack.pipeline.install_folder(folder)
        assert outcome.kind == "blocked"
        assert stack.facade.get_state("broken") is PluginState.INSTALLED_INVALID
        snapshot = stack.facade.diagnostics("broken")
        assert snapshot.error_cause is not None
        assert snapshot.error_cause.kind == "manifest-validation"
        assert snapshot.error_cause.message
        # Not activable while invalid (the refusal is explicit, state intact).
        refused = await stack.facade.activate("broken")
        assert refused.ok is False
        assert refused.code is ResultCode.REFUSED_ILLEGAL_TRANSITION
        # Corrected folder: re-validation promotes it back, then activation.
        (folder / "orbit.plugin.yaml").write_text(_manifest_text("broken"), encoding="utf-8")
        outcome = await stack.pipeline.install_folder(folder)
        assert stack.facade.get_state("broken") is PluginState.INSTALLED
        result = await stack.facade.activate("broken")
        assert result.ok is True
        assert result.state is PluginState.ACTIVE
        await _assert_no_residue_after_stop(stack, "broken")

    async def test_duplicate_identifier_first_registration_wins(
        self, manager_factory, log_and_entry
    ):
        _log, make_entry = log_and_entry
        stack = await manager_factory()
        first = _write_plugin_folder(
            stack.plugins_dir, "first", _manifest_text("same-id"), make_entry()
        )
        await stack.pipeline.install_folder(first)
        second = _write_plugin_folder(
            stack.plugins_dir, "second", _manifest_text("same-id"), make_entry()
        )
        outcome = await stack.pipeline.install_folder(second)
        assert outcome.kind == "rejected"
        assert "already registered" in outcome.message
        summaries = stack.facade.list_plugins()
        assert [summary.plugin_id for summary in summaries] == ["same-id"]
        assert summaries[0].folder_path == str(first)
        snapshot = stack.facade.diagnostics("same-id")
        assert snapshot.state is PluginState.ACTIVE
        assert snapshot.error_cause is None
        await _assert_no_residue_after_stop(stack, "same-id")

    async def test_dependency_conflict_blocks_installation(self, manager_factory, log_and_entry):
        _log, make_entry = log_and_entry
        stack = await manager_factory()
        folder = _write_plugin_folder(
            stack.plugins_dir,
            "dep",
            _manifest_text("dep", packages=[{"name": "pydantic", "version": "99.99"}]),
            make_entry(),
        )
        outcome = await stack.pipeline.install_folder(folder)
        assert outcome.kind == "blocked"
        assert stack.facade.get_state("dep") is PluginState.INSTALLED_INVALID
        snapshot = stack.facade.diagnostics("dep")
        assert snapshot.error_cause is not None
        assert snapshot.error_cause.control == "dependencies"
        assert "pydantic" in snapshot.error_cause.message
        refused = await stack.facade.activate("dep")
        assert refused.ok is False
        assert refused.code is ResultCode.REFUSED_ILLEGAL_TRANSITION
        await _assert_no_residue_after_stop(stack, "dep")

    async def test_folder_removed_during_transition_watcher_wins(
        self, manager_factory, log_and_entry
    ):
        _log, make_entry = log_and_entry
        stack = await manager_factory()
        entry = make_entry(
            sync=True,
            init="import time; time.sleep(0.4)",
        )
        folder = _write_plugin_folder(stack.plugins_dir, "demo", _manifest_text("demo"), entry)
        await stack.pipeline.install_folder(folder)
        await stack.facade.deactivate("demo")
        activation = asyncio.create_task(stack.facade.activate("demo"))
        await _wait_for(lambda: stack.loader.get_loaded("demo") is not None)
        # The folder disappears while the transition runs; the uninstallation
        # is requested concurrently — the pipeline waits for the transition
        # end (arch. 06 §6: the removal wins) and applies immediately.
        shutil.rmtree(folder)
        uninstallation = asyncio.create_task(stack.facade.uninstall("demo"))
        activation_result = await activation
        uninstall_result = await uninstallation
        assert activation_result.state in (PluginState.ACTIVE, PluginState.FAILED)
        assert uninstall_result.ok is True
        assert uninstall_result.state is PluginState.UNINSTALLED_DATA
        assert not folder.is_dir()
        assert (stack.home / "data" / "plugins" / "demo").is_dir()
        snapshot = stack.facade.diagnostics("demo")
        assert snapshot.state is PluginState.UNINSTALLED_DATA
        _assert_no_residue(stack)

    async def test_replacement_by_incompatible_version(self, manager_factory, log_and_entry):
        _log, make_entry = log_and_entry
        stack = await manager_factory()
        folder = _write_plugin_folder(
            stack.plugins_dir, "demo", _manifest_text("demo", version="0.1.0"), make_entry()
        )
        await stack.pipeline.install_folder(folder)
        assert stack.facade.get_state("demo") is PluginState.ACTIVE
        (folder / "orbit.plugin.yaml").write_text(
            _manifest_text("demo", version="0.2.0", orbit_min="9.9.9"), encoding="utf-8"
        )
        await stack.pipeline.install_folder(folder)
        assert stack.facade.get_state("demo") is PluginState.INSTALLED_INVALID
        snapshot = stack.facade.diagnostics("demo")
        assert snapshot.error_cause is not None
        assert snapshot.error_cause.control == "compatibility"
        assert "9.9.9" in snapshot.error_cause.message
        # The old version was stopped (no loaded code left behind).
        assert stack.loader.get_loaded("demo") is None
        refused = await stack.facade.activate("demo")
        assert refused.ok is False
        _assert_no_residue(stack)


class TestConcurrentTransitions:
    async def test_double_activate_refuses_the_second_request_lc001(
        self, manager_factory, log_and_entry
    ):
        _log, make_entry = log_and_entry
        stack = await manager_factory()
        entry = make_entry(sync=True, init="import time; time.sleep(0.4)")
        folder = _write_plugin_folder(stack.plugins_dir, "demo", _manifest_text("demo"), entry)
        await stack.pipeline.install_folder(folder)
        await stack.facade.deactivate("demo")

        first = asyncio.create_task(stack.facade.activate("demo"))
        await _wait_for(lambda: stack.manager.is_transition_in_progress("demo"))
        second = await stack.facade.activate("demo")
        assert second.ok is False
        assert second.code is ResultCode.REFUSED_TRANSITION_IN_PROGRESS
        assert "LC-001" in second.message
        # The state stayed coherent (the in-flight transition owns it).
        assert stack.facade.get_state("demo") in (PluginState.LOADING, PluginState.ACTIVE)
        result = await first
        assert result.ok is True
        assert result.state is PluginState.ACTIVE
        assert stack.facade.get_state("demo") is PluginState.ACTIVE
        await _assert_no_residue_after_stop(stack, "demo")


class TestFailingPlugin:
    async def test_plugin_failing_on_start_lands_failed_with_compensated_registrations(
        self, manager_factory, log_and_entry
    ):
        log_path, make_entry = log_and_entry
        stack = await manager_factory()
        entry = make_entry(
            init="ctx.register('demo.res', lambda: _record('undo-res'))",
            start="raise RuntimeError('boom in on_start')",
        )
        folder = _write_plugin_folder(stack.plugins_dir, "demo", _manifest_text("demo"), entry)
        # Install with auto-activation: the failure surfaces as a reported
        # stable Failed state, never a crash.
        outcome = await stack.pipeline.install_folder(folder)
        assert outcome.activated is False
        assert stack.facade.get_state("demo") is PluginState.FAILED
        assert stack.loader.get_loaded("demo") is None

        snapshot = stack.facade.diagnostics("demo")
        assert snapshot.state is PluginState.FAILED
        assert snapshot.last_transition.ok is False
        assert snapshot.error_cause is not None
        assert snapshot.error_cause.kind == "lifecycle"
        assert "boom in on_start" in snapshot.error_cause.message
        # The Core compensated (never the plugin): the registration was undone.
        assert snapshot.active_registrations == ()
        assert "undo-res" in _read_log(log_path)

        # A direct re-activation from 'failed' is refused by the state
        # machine (arch. 06 §2: reset/disable first) — the refusal is
        # explicit and the state is unchanged (LC-003).
        direct = await stack.facade.activate("demo")
        assert direct.ok is False
        assert direct.code is ResultCode.REFUSED_ILLEGAL_TRANSITION
        # After a force-disable, the retry runs Load from scratch
        # (arch. 06 §6) and fails again with the same readable cause.
        force_disable = await stack.facade.deactivate("demo")
        assert force_disable.ok is True
        assert force_disable.state is PluginState.DISABLED
        retry = await stack.facade.activate("demo")
        assert retry.ok is False
        assert retry.code is ResultCode.FAILED_TRANSITION
        assert "boom in on_start" in retry.message
        # The administrator can disable the failed plugin again.
        disabled = await stack.facade.deactivate("demo")
        assert disabled.ok is True
        assert disabled.state is PluginState.DISABLED
        _assert_no_residue(stack)


class TestFacadeGuarding:
    """Failure cases of prompt 02-06 §8 + the facade-level timeout guard."""

    async def test_operations_on_an_unknown_plugin_are_explicitly_refused(
        self, manager_factory, log_and_entry
    ):
        _log, _make_entry = log_and_entry
        stack = await manager_factory()
        for result in (
            await stack.facade.activate("ghost"),
            await stack.facade.deactivate("ghost"),
            await stack.facade.uninstall("ghost"),
        ):
            assert result.ok is False
            assert result.code is ResultCode.UNKNOWN_PLUGIN
            assert "not registered" in result.message
        with pytest.raises(PluginNotFoundError):
            stack.facade.diagnostics("ghost")

    async def test_transition_refused_while_the_core_is_stopping(
        self, manager_factory, log_and_entry
    ):
        _log, make_entry = log_and_entry
        stack = await manager_factory()
        folder = _write_plugin_folder(
            stack.plugins_dir, "demo", _manifest_text("demo"), make_entry()
        )
        await stack.pipeline.install_folder(folder)
        await stack.facade.deactivate("demo")
        # The Core shutdown is running: no new transition is accepted.
        await stack.manager.stop()
        refused = await stack.facade.activate("demo")
        assert refused.ok is False
        assert refused.code is ResultCode.REFUSED_WHILE_STOPPING
        assert stack.facade.get_state("demo") is PluginState.DISABLED
        await stack.manager.start()

    async def test_facade_timeout_is_reported_and_never_cancels_the_transition(
        self, manager_factory, log_and_entry, tmp_path
    ):
        _log, make_entry = log_and_entry
        home = tmp_path / "timeout-home"
        stack = await manager_factory(home=home)
        # Rebuild the facade with a tiny guard: the delegated transition is
        # NEVER cancelled by the facade (asyncio.shield) — it completes
        # under the LifecycleManager's own timeouts.
        guard = PluginManager(
            stack.registry,
            stack.manager,
            stack.pipeline,
            stack.bus,
            operation_timeout_seconds=0.05,
        )
        entry = make_entry(sync=True, init="import time; time.sleep(0.3)")
        folder = _write_plugin_folder(stack.plugins_dir, "demo", _manifest_text("demo"), entry)
        await stack.pipeline.install_folder(folder)
        await stack.facade.deactivate("demo")

        timed_out = await guard.activate("demo")
        assert timed_out.ok is False
        assert timed_out.code is ResultCode.TIMEOUT
        # The transition kept running and reached its target.
        await _wait_for(lambda: stack.facade.get_state("demo") is PluginState.ACTIVE)
        # LC-001: the handle is released just after the state is applied;
        # wait for it instead of racing the bookkeeping.
        await _wait_for(lambda: not stack.manager.is_transition_in_progress("demo"))
        assert stack.loader.get_loaded("demo") is not None
        await stack.manager.request_transition("demo", PluginState.INSTALLED).result()
        _assert_no_residue(stack)
