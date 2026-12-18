"""Integration tests of the installation pipeline (prompt 02-05 §8,
arch. 08): the scenarios run on the real wired stack (storage -> registry ->
loader -> bus -> lifecycle manager -> pipeline -> watcher), parametrised on
the two watcher backends (``watchdog`` and ``polling`` — same scenarios,
same results, prompt 02-05 task 1).

Covered: anti-rebond of a folder copied in stages (INSTALL-002), corrupted
manifest then correction (installed_invalid -> installed), duplicate
identifier (first wins), dependency conflict (RT-005), folder removal while
active (graceful stop, data kept, UninstalledData), modification during a
transition (LC-009 deferral), replacement by an Orbit-incompatible version,
update v1 -> v2 with re-activation (UPDATE-001 event sequence and a single
factory call per activation), downgrade (UPDATE-002), INSTALL-003 (the Core
only writes .orbit/install-state.json inside the folder) and the
disappearance/re-appearance of the same identifier.
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import LIFECYCLE_LOG_ENV
from orbit.core.plugins.registry.states import PluginState

pytestmark = pytest.mark.integration


async def _wait_for(predicate: Callable[[], bool], timeout: float = 5.0) -> None:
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
    plugin_id: str = "demo-plugin",
    version: str = "0.1.0",
    *,
    orbit_min: str = "0.1.0",
    packages: list[dict[str, Any]] | None = None,
) -> str:
    """A valid manifest targeting the real Core/SDK versions, with optional
    ``dependencies.packages`` declarations."""
    lines = [
        "apiVersion: 1",
        f"id: {plugin_id}",
        "name: Demo Plugin",
        f"version: {version}",
        "description: Fake plugin for the installation tests.",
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
            if package.get("optional"):
                lines.append("      optional: true")
    return "\n".join(lines) + "\n"


@pytest.fixture(name="stack_and_log")
async def _stack_and_log(
    installation_stack_factory: Callable[..., Any],
    make_lifecycle_entry_source: Callable[..., str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
):
    """A started stack (backend parametrised) with the lifecycle log wired
    and a hook-recording entry source for the fake plugins."""
    log_path = tmp_path / "lifecycle-log.jsonl"
    monkeypatch.setenv(LIFECYCLE_LOG_ENV, str(log_path))
    stack = await installation_stack_factory(backend=backend)
    return stack, log_path, make_lifecycle_entry_source()


@pytest.fixture(name="backend")
def _backend(request: pytest.FixtureRequest) -> str:
    return request.node.callspec.params["backend"]


def _write_folder(plugins_dir: Path, name: str, manifest: str, entry: str) -> Path:
    folder = plugins_dir / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "orbit.plugin.yaml").write_text(manifest, encoding="utf-8")
    (folder / "plugin.py").write_text(entry, encoding="utf-8")
    return folder


@pytest.mark.parametrize("backend", ["watchdog", "polling"])
class TestInstallationFlow:
    async def test_folder_copied_in_stages_is_installed_only_when_stable(
        self, stack_and_log
    ) -> None:
        # INSTALL-002: a folder still being copied is never installed.
        stack, _, entry = stack_and_log
        folder = stack.plugins_dir / "demo-plugin"
        folder.mkdir()
        (folder / "orbit.plugin.yaml").write_text(_manifest_text(), encoding="utf-8")
        await asyncio.sleep(0.05)  # inside the stability window
        assert stack.registry.get("demo-plugin") is None
        (folder / "plugin.py").write_text(entry, encoding="utf-8")
        (folder / "data.bin").write_text("payload\n", encoding="utf-8")
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state in (PluginState.INSTALLED, PluginState.ACTIVE)
            )
        )
        record = stack.registry.get("demo-plugin")
        assert record.version == "0.1.0"
        assert (folder / ".orbit" / "install-state.json").is_file()

    async def test_corrupted_manifest_then_correction(self, stack_and_log) -> None:
        stack, _, entry = stack_and_log
        folder = stack.plugins_dir / "demo-plugin"
        folder.mkdir()
        (folder / "orbit.plugin.yaml").write_text(
            "apiVersion: 1\nid: [unclosed\n", encoding="utf-8"
        )
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state is PluginState.INSTALLED_INVALID
            )
        )
        invalid = stack.registry.get("demo-plugin")
        assert invalid.error_cause is not None
        # Correction of the folder: the plugin is promoted back to Installed.
        (folder / "orbit.plugin.yaml").write_text(_manifest_text(), encoding="utf-8")
        (folder / "plugin.py").write_text(entry, encoding="utf-8")
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state in (PluginState.INSTALLED, PluginState.ACTIVE)
            )
        )
        record = stack.registry.get("demo-plugin")
        assert record.error_cause is None
        assert record.version == "0.1.0"

    async def test_two_folders_with_the_same_id_first_wins(self, stack_and_log) -> None:
        stack, _, entry = stack_and_log
        first = _write_folder(stack.plugins_dir, "demo-plugin", _manifest_text(), entry)
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state in (PluginState.INSTALLED, PluginState.ACTIVE)
            )
        )
        _write_folder(stack.plugins_dir, "demo-copy", _manifest_text(), entry)
        await asyncio.sleep(1.0)  # the second folder goes through the pipeline
        record = stack.registry.get("demo-plugin")
        assert record.folder_path == str(first)
        matching = [
            summary.plugin_id
            for summary in stack.registry.list_summaries()
            if summary.folder_path == str(stack.plugins_dir / "demo-copy")
        ]
        assert matching == []

    async def test_dependency_conflict_blocks_with_an_explicit_report(self, stack_and_log) -> None:
        # RT-005: an unsatisfied requirement blocks the installation.
        stack, _, entry = stack_and_log
        manifest = _manifest_text(packages=[{"name": "pydantic", "version": ">=999"}])
        folder = _write_folder(stack.plugins_dir, "demo-plugin", manifest, entry)
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state is PluginState.INSTALLED_INVALID
            )
        )
        record = stack.registry.get("demo-plugin")
        assert record.error_cause is not None
        assert record.error_cause.control == "dependencies"
        assert "RT-005" in record.error_cause.message
        assert "pydantic" in record.error_cause.message
        assert folder.exists()  # the folder is left in place, not deleted

    async def test_folder_removal_uninstalls_but_keeps_the_data(self, stack_and_log) -> None:
        # arch. 08 §6: removal of an active plugin folder -> graceful stop,
        # withdrawal from the registry, data kept, UninstalledData.
        stack, log, entry = stack_and_log
        folder = _write_folder(stack.plugins_dir, "demo-plugin", _manifest_text(), entry)
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state is PluginState.ACTIVE
            )
        )
        data_file = stack.home / "data" / "plugins" / "demo-plugin" / "user-data.txt"
        data_file.parent.mkdir(parents=True, exist_ok=True)
        data_file.write_text("keep me", encoding="utf-8")

        shutil.rmtree(folder)
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state is PluginState.UNINSTALLED_DATA
            )
        )
        record = stack.registry.get("demo-plugin")
        assert record.state is PluginState.UNINSTALLED_DATA
        assert data_file.exists()  # DATA-001: the data survive
        assert "stop" in _read_log(log)  # the active version was stopped first

    async def test_modification_during_a_transition_is_deferred(
        self, stack_and_log, make_lifecycle_entry_source: Callable[..., str]
    ) -> None:
        # LC-009: a folder change concerning a plugin in transition is
        # deferred, then applied once the transition ended.
        stack, _, _ = stack_and_log
        # A slow stop hook keeps the transition in progress while the folder
        # content changes.
        slow_entry = make_lifecycle_entry_source(stop="await asyncio.sleep(0.4)")
        folder = _write_folder(stack.plugins_dir, "demo-plugin", _manifest_text(), slow_entry)
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state is PluginState.ACTIVE
            )
        )
        handle = stack.manager.request_transition("demo-plugin", PluginState.INSTALLED)
        # The stop hook sleeps: the transition is still in progress when the
        # folder content changes (manifest bumped to 0.2.0).
        (folder / "orbit.plugin.yaml").write_text(_manifest_text(version="0.2.0"), encoding="utf-8")
        await _wait_for(lambda: stack.watcher.deferred_count("demo-plugin") >= 1)
        # The change is held: nothing was applied while the transition runs
        # (the state may already be 'stopping' — the stop is in flight).
        await handle.result()
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.version == "0.2.0"
            )
        )
        record = stack.registry.get("demo-plugin")
        assert record.state is PluginState.INSTALLED
        assert stack.watcher.deferred_count() == 0

    async def test_replacement_by_an_incompatible_version_invalidates(self, stack_and_log) -> None:
        # arch. 08 §8: replacement by a version incompatible with Orbit ->
        # the old version is stopped, the plugin lands installed_invalid
        # with the compatibility cause.
        stack, log, entry = stack_and_log
        folder = _write_folder(stack.plugins_dir, "demo-plugin", _manifest_text(), entry)
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state is PluginState.ACTIVE
            )
        )
        (folder / "orbit.plugin.yaml").write_text(
            _manifest_text(orbit_min="9.9.9"), encoding="utf-8"
        )
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state is PluginState.INSTALLED_INVALID
            )
        )
        record = stack.registry.get("demo-plugin")
        assert record.error_cause is not None
        assert record.error_cause.control == "compatibility"
        assert "stop" in _read_log(log)  # the running version was stopped first

    async def test_update_v1_to_v2_stops_reloads_and_reactivates(self, stack_and_log) -> None:
        # UPDATE-001: update of an active plugin — graceful stop, identity
        # refresh, re-activation; the sequence of published states is the
        # documented one and the factory ran once per activation.
        stack, log, entry = stack_and_log
        folder = _write_folder(stack.plugins_dir, "demo-plugin", _manifest_text(), entry)
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state is PluginState.ACTIVE
            )
        )
        events: list[tuple[str, str]] = []
        stack.bus.subscribe(
            "plugin.*.state.changed",
            lambda event: events.append((event.data["old_state"], event.data["new_state"])),
            consumer="test",
        )
        (folder / "orbit.plugin.yaml").write_text(_manifest_text(version="0.2.0"), encoding="utf-8")
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.version == "0.2.0"
                and record.state is PluginState.ACTIVE
            )
        )
        await _wait_for(lambda: len(events) >= 6)
        # UPDATE-001 sequence — the graceful stop of 02-04 goes through its
        # unload transient (stopping -> unloading -> installed).
        assert events == [
            ("active", "stopping"),
            ("stopping", "unloading"),
            ("unloading", "installed"),
            ("installed", "loading"),
            ("loading", "starting"),
            ("starting", "active"),
        ]
        # The factory was called once per activation (two instances in all).
        assert _read_log(log).count("initialize") == 2

    async def test_downgrade_is_allowed_but_journalised(
        self, stack_and_log, caplog: pytest.LogCaptureFixture
    ) -> None:
        # UPDATE-002: a downgrade is applied but warned about.
        stack, _, entry = stack_and_log
        folder = _write_folder(
            stack.plugins_dir, "demo-plugin", _manifest_text(version="0.2.0"), entry
        )
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state is PluginState.ACTIVE
            )
        )
        caplog.set_level(logging.WARNING)
        (folder / "orbit.plugin.yaml").write_text(_manifest_text(version="0.1.0"), encoding="utf-8")
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.version == "0.1.0"
                and record.state is PluginState.ACTIVE
            )
        )
        assert any("UPDATE-002" in record.message for record in caplog.records)

    async def test_installation_writes_only_the_install_marker(self, stack_and_log) -> None:
        # INSTALL-003: the only Core write inside a plugin folder is
        # .orbit/install-state.json.
        stack, _, entry = stack_and_log
        folder = _write_folder(stack.plugins_dir, "demo-plugin", _manifest_text(), entry)

        def snapshot() -> set[str]:
            return {
                path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()
            }

        before = snapshot()
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state in (PluginState.INSTALLED, PluginState.ACTIVE)
            )
        )
        # INSTALL-003: the Core itself writes only the install marker; the
        # __pycache__/ entry is the Python interpreter's bytecode cache on
        # import (loader mechanics), not a Core write.
        added = snapshot() - before
        assert added == {".orbit/install-state.json"} | {
            extra for extra in added if extra.startswith("__pycache__/")
        }
        assert ".orbit/install-state.json" in added

    async def test_disappearance_then_reappearance_of_the_same_id(self, stack_and_log) -> None:
        # A quick removal/re-creation of the same identifier: uninstall
        # (tombstone) then coherent reinstallation over the same data space.
        stack, _, entry = stack_and_log
        folder = _write_folder(stack.plugins_dir, "demo-plugin", _manifest_text(), entry)
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state is PluginState.ACTIVE
            )
        )
        data_file = stack.home / "data" / "plugins" / "demo-plugin" / "user-data.txt"
        data_file.parent.mkdir(parents=True, exist_ok=True)
        data_file.write_text("kept", encoding="utf-8")
        shutil.rmtree(folder)
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state is PluginState.UNINSTALLED_DATA
            )
        )
        recreated = _write_folder(stack.plugins_dir, "demo-plugin", _manifest_text(), entry)
        await _wait_for(
            lambda: (
                (record := stack.registry.get("demo-plugin")) is not None
                and record.state is PluginState.ACTIVE
            )
        )
        record = stack.registry.get("demo-plugin")
        assert record.version == "0.1.0"
        assert record.folder_path == str(recreated)
        assert (recreated / ".orbit" / "install-state.json").is_file()
        assert data_file.exists()  # the data space was re-adopted
        assert len(stack.registry.list_summaries()) == 1  # no ghost row
