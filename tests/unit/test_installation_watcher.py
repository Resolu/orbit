"""Unit tests for the InstallationWatcher (prompt 02-05 §8, arch. 08 §2).

Scenarios: normalisation of the raw feeds (``dir.appeared``,
``dir.disappeared`` after the replace window, ``dir.replaced`` for a
re-creation inside the window, ``dir.modified``), re-evaluation (a
modification whose folder vanished becomes a disappearance), LC-009
deferral (gate closed, then released and re-evaluated), initial inventory
(synthetic ``dir.appeared`` at start), the polling backend detection and a
clean stop that cancels the pending disappearances.
"""

from __future__ import annotations

import asyncio
import shutil
import time
from pathlib import Path

import pytest

from orbit.core.plugins.installation.watcher import (
    InstallationWatcher,
    NormalizedChange,
    NormalizedChangeType,
)


class ChangeRecorder:
    """Async handler collecting the normalised changes handed over."""

    def __init__(self) -> None:
        self.changes: list[NormalizedChange] = []

    async def __call__(self, change: NormalizedChange) -> None:
        self.changes.append(change)

    def of_type(self, change_type: NormalizedChangeType) -> list[NormalizedChange]:
        return [change for change in self.changes if change.change_type is change_type]

    def names(self, change_type: NormalizedChangeType) -> list[str]:
        return [change.folder_name for change in self.of_type(change_type)]


async def wait_for(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        await asyncio.sleep(0.02)
    return predicate()


def _manifest_for(folder: Path, plugin_id: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "orbit.plugin.yaml").write_text(
        "apiVersion: 1\n"
        f"id: {plugin_id}\n"
        "name: Demo\n"
        "version: 1.0.0\n"
        "description: Fake plugin for the watcher tests.\n"
        'orbit:\n  min: "0.1.0"\n'
        'sdk:\n  min: "0.1.0"\n'
        "entry:\n  module: plugin\n  factory: create_plugin\n",
        encoding="utf-8",
    )


@pytest.fixture(name="recorder")
def _recorder() -> ChangeRecorder:
    return ChangeRecorder()


@pytest.fixture(name="watcher_factory")
async def _watcher_factory(tmp_path: Path, recorder: ChangeRecorder):
    """Factory of started watchers with short delays; stopped at teardown."""
    watchers: list[InstallationWatcher] = []

    async def _make(
        *,
        backend: str = "polling",
        transition_gate=None,
        plugins_dir: Path | None = None,
        startup_scan=None,
    ) -> InstallationWatcher:
        target = plugins_dir if plugins_dir is not None else tmp_path / "plugins"
        target.mkdir(parents=True, exist_ok=True)
        watcher = InstallationWatcher(
            target,
            recorder,
            transition_gate=transition_gate,
            backend=backend,
            stability_seconds=0.05,
            probe_interval_seconds=0.01,
            poll_interval_seconds=0.05,
            replace_window_seconds=0.2,
            recheck_interval_seconds=0.02,
            startup_scan=startup_scan,
        )
        await watcher.start()
        watchers.append(watcher)
        return watcher

    yield _make
    for watcher in watchers:
        await watcher.stop()


class TestNormalisation:
    async def test_created_folder_is_dir_appeared(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        watcher = await watcher_factory()
        folder = tmp_path / "plugins" / "demo-plugin"
        _manifest_for(folder, "demo-plugin")
        watcher.feed_created("demo-plugin")
        assert await wait_for(lambda: bool(recorder.of_type(NormalizedChangeType.DIR_APPEARED)))
        assert recorder.names(NormalizedChangeType.DIR_APPEARED) == ["demo-plugin"]

    async def test_deletion_emits_dir_disappeared_after_the_replace_window(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        watcher = await watcher_factory()
        watcher.feed_deleted("demo-plugin")
        # Inside the window: the event is held, not delivered.
        await asyncio.sleep(0.05)
        assert recorder.of_type(NormalizedChangeType.DIR_DISAPPEARED) == []
        assert await wait_for(lambda: bool(recorder.of_type(NormalizedChangeType.DIR_DISAPPEARED)))
        assert recorder.names(NormalizedChangeType.DIR_DISAPPEARED) == ["demo-plugin"]

    async def test_replaced_folder_present_is_delivered_as_modified(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        # dir.replaced on a present folder is delivered as dir.modified with
        # changed content: the pipeline runs the same update path for both
        # (identical results between the watchdog and polling backends).
        watcher = await watcher_factory()
        folder = tmp_path / "plugins" / "demo-plugin"
        _manifest_for(folder, "demo-plugin")
        watcher.feed_deleted("demo-plugin")
        watcher.feed_created("demo-plugin")
        assert await wait_for(lambda: bool(recorder.of_type(NormalizedChangeType.DIR_MODIFIED)))
        assert recorder.of_type(NormalizedChangeType.DIR_DISAPPEARED) == []

    async def test_modified_folder_is_dir_modified(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        watcher = await watcher_factory()
        folder = tmp_path / "plugins" / "demo-plugin"
        _manifest_for(folder, "demo-plugin")
        watcher.feed_modified("demo-plugin")
        assert await wait_for(lambda: bool(recorder.of_type(NormalizedChangeType.DIR_MODIFIED)))
        assert recorder.names(NormalizedChangeType.DIR_MODIFIED) == ["demo-plugin"]

    async def test_modified_folder_that_vanished_is_converted_to_disappeared(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        watcher = await watcher_factory()
        folder = tmp_path / "plugins" / "demo-plugin"
        _manifest_for(folder, "demo-plugin")
        watcher.feed_modified("demo-plugin")
        shutil.rmtree(folder)  # the folder is gone before the stability ends
        assert await wait_for(lambda: bool(recorder.of_type(NormalizedChangeType.DIR_DISAPPEARED)))


class TestLc009Deferral:
    async def test_change_is_deferred_until_the_transition_ends(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        in_transition = {"demo-plugin": True}
        watcher = await watcher_factory(transition_gate=in_transition.get)
        folder = tmp_path / "plugins" / "demo-plugin"
        _manifest_for(folder, "demo-plugin")
        # The polling backend detects the folder; the LC-009 gate holds it.
        assert await wait_for(lambda: watcher.deferred_count("demo-plugin") == 1)
        await asyncio.sleep(0.1)
        assert recorder.changes == []
        in_transition["demo-plugin"] = False
        assert await wait_for(lambda: bool(recorder.changes))
        assert watcher.deferred_count() == 0

    async def test_deferred_modification_of_a_vanished_folder_is_re_evaluated(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        in_transition = {"demo-plugin": True}
        watcher = await watcher_factory(transition_gate=in_transition.get)
        folder = tmp_path / "plugins" / "demo-plugin"
        _manifest_for(folder, "demo-plugin")
        watcher.feed_modified("demo-plugin")
        assert await wait_for(lambda: watcher.deferred_count("demo-plugin") >= 1)
        shutil.rmtree(folder)  # gone during the deferral
        in_transition["demo-plugin"] = False
        assert await wait_for(lambda: bool(recorder.of_type(NormalizedChangeType.DIR_DISAPPEARED)))


class TestInventoryAndBackends:
    async def test_initial_inventory_submits_synthetic_appeared(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        _manifest_for(tmp_path / "plugins" / "present-plugin", "present-plugin")
        await watcher_factory()
        assert await wait_for(lambda: bool(recorder.of_type(NormalizedChangeType.DIR_APPEARED)))
        assert recorder.names(NormalizedChangeType.DIR_APPEARED) == ["present-plugin"]

    async def test_startup_scan_hook_runs_in_the_background(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        scanned: list[bool] = []

        async def scan() -> None:
            await asyncio.sleep(0)
            scanned.append(True)

        await watcher_factory(startup_scan=scan)
        assert await wait_for(lambda: bool(scanned))

    async def test_polling_backend_detects_created_folders(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        await watcher_factory(backend="polling")
        _manifest_for(tmp_path / "plugins" / "demo-plugin", "demo-plugin")
        assert await wait_for(lambda: bool(recorder.of_type(NormalizedChangeType.DIR_APPEARED)))

    async def test_watchdog_backend_detects_created_folders(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        await watcher_factory(backend="watchdog")
        _manifest_for(tmp_path / "plugins" / "demo-plugin", "demo-plugin")
        assert await wait_for(lambda: bool(recorder.of_type(NormalizedChangeType.DIR_APPEARED)))

    async def test_unknown_backend_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="Unknown watcher backend"):
            InstallationWatcher(tmp_path / "plugins", ChangeRecorder(), backend="inotify")


class TestStop:
    async def test_stop_cancels_the_pending_disappearances(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        watcher = await watcher_factory()
        watcher.feed_deleted("demo-plugin")
        await watcher.stop()
        await asyncio.sleep(0.3)
        assert recorder.of_type(NormalizedChangeType.DIR_DISAPPEARED) == []

    async def test_feeds_after_stop_are_ignored(
        self, tmp_path: Path, watcher_factory, recorder: ChangeRecorder
    ) -> None:
        watcher = await watcher_factory()
        await watcher.stop()
        watcher.feed_created("demo-plugin")
        watcher.feed_deleted("demo-plugin")
        watcher.feed_modified("demo-plugin")
        await asyncio.sleep(0.2)
        assert recorder.changes == []
