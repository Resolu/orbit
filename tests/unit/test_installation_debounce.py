"""Unit tests for the folder-stability and install-marker helpers (prompt
02-05 §8, arch. 08 §2.1/§4, INSTALL-002/INSTALL-003).

Scenarios: folder fingerprint (content change visible, disk access invisible,
``.orbit/`` excluded so the Core never observes its own marker write),
install marker round-trip and corrupted-marker error, and the anti-rebond
stability wait (unstable folder waited, stable folder quick, vanished folder
immediately stable).
"""

from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

import pytest

from orbit.core.plugins.installation.debounce import (
    INSTALL_MARKER_RELATIVE,
    FolderSnapshot,
    InstallMarker,
    InstallMarkerError,
    folder_fingerprint,
    read_install_marker,
    wait_until_folder_stable,
    write_install_marker,
)


def _write(folder: Path, relative: str, content: str) -> None:
    path = folder / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class TestFolderFingerprint:
    def test_empty_folder_has_a_fingerprint(self, tmp_path: Path) -> None:
        assert folder_fingerprint(tmp_path) != ""
        assert len(folder_fingerprint(tmp_path)) == 64

    def test_missing_folder_gives_an_empty_fingerprint(self, tmp_path: Path) -> None:
        assert folder_fingerprint(tmp_path / "nope") == ""

    def test_content_change_changes_the_fingerprint(self, tmp_path: Path) -> None:
        _write(tmp_path, "orbit.plugin.yaml", "apiVersion: 1\nid: demo\n")
        before = folder_fingerprint(tmp_path)
        _write(tmp_path, "orbit.plugin.yaml", "apiVersion: 1\nid: other\n")
        assert folder_fingerprint(tmp_path) != before

    def test_disk_access_does_not_change_the_fingerprint(self, tmp_path: Path) -> None:
        # A mere disk access (mtime bump, no content change) must not look
        # like a modification: the fingerprint hashes contents only.
        _write(tmp_path, "plugin.py", "def create_plugin():\n    return None\n")
        before = folder_fingerprint(tmp_path)
        stamp = time.time() + 5000
        os.utime(tmp_path / "plugin.py", (stamp, stamp))
        assert folder_fingerprint(tmp_path) == before

    def test_orbit_directory_is_excluded(self, tmp_path: Path) -> None:
        # INSTALL-003: the Core writes .orbit/install-state.json inside the
        # folder; that write must never feed back into the fingerprint.
        _write(tmp_path, "orbit.plugin.yaml", "apiVersion: 1\n")
        before = folder_fingerprint(tmp_path)
        write_install_marker(
            tmp_path,
            InstallMarker(
                plugin_id="demo",
                version="1.0.0",
                folder_fingerprint=before,
                installed_at="2026-11-29T12:00:00+00:00",
            ),
        )
        assert (tmp_path / INSTALL_MARKER_RELATIVE).is_file()
        assert folder_fingerprint(tmp_path) == before

    def test_file_renaming_changes_the_fingerprint(self, tmp_path: Path) -> None:
        _write(tmp_path, "a.txt", "same content")
        before = folder_fingerprint(tmp_path)
        (tmp_path / "a.txt").rename(tmp_path / "b.txt")
        assert folder_fingerprint(tmp_path) != before


class TestFolderSnapshot:
    def test_snapshot_lists_files_with_sizes(self, tmp_path: Path) -> None:
        _write(tmp_path, "plugin.py", "x = 1\n")
        snapshot = FolderSnapshot.capture(tmp_path)
        assert snapshot.exists is True
        assert snapshot.entries[0][0] == "plugin.py"
        assert snapshot.entries[0][1] == len("x = 1\n")

    def test_snapshot_of_a_missing_folder(self, tmp_path: Path) -> None:
        snapshot = FolderSnapshot.capture(tmp_path / "nope")
        assert snapshot.exists is False
        assert snapshot.entries == ()


class TestWaitUntilFolderStable:
    async def test_unstable_folder_is_waited(self, tmp_path: Path) -> None:
        _write(tmp_path, "orbit.plugin.yaml", "apiVersion: 1\n")

        async def writer() -> None:
            # Keep touching the folder while the wait runs: it must not
            # report stability before the writes stop.
            for index in range(4):
                await asyncio.sleep(0.05)
                _write(tmp_path, f"part-{index}.bin", f"chunk {index}\n")

        task = asyncio.create_task(writer())
        stable = await wait_until_folder_stable(
            tmp_path, stability_seconds=0.1, probe_interval=0.02
        )
        await task
        assert stable is True

    async def test_stable_folder_returns_quickly(self, tmp_path: Path) -> None:
        loop = asyncio.get_running_loop()
        started = loop.time()
        stable = await wait_until_folder_stable(
            tmp_path, stability_seconds=0.1, probe_interval=0.02
        )
        assert stable is True
        assert loop.time() - started < 1.0

    async def test_vanished_folder_is_stable_immediately(self, tmp_path: Path) -> None:
        loop = asyncio.get_running_loop()
        started = loop.time()
        stable = await wait_until_folder_stable(
            tmp_path / "nope", stability_seconds=5.0, probe_interval=0.02
        )
        assert stable is False
        assert loop.time() - started < 1.0


class TestInstallMarker:
    def test_round_trip(self, tmp_path: Path) -> None:
        marker = InstallMarker(
            plugin_id="demo-plugin",
            version="1.2.3",
            folder_fingerprint="ab" * 32,
            installed_at="2026-11-29T12:00:00+00:00",
        )
        path = write_install_marker(tmp_path, marker)
        assert path == tmp_path / INSTALL_MARKER_RELATIVE
        assert read_install_marker(tmp_path) == marker

    def test_absent_marker_reads_none(self, tmp_path: Path) -> None:
        assert read_install_marker(tmp_path) is None

    def test_corrupted_marker_is_an_explicit_error(self, tmp_path: Path) -> None:
        (tmp_path / ".orbit").mkdir()
        (tmp_path / INSTALL_MARKER_RELATIVE).write_text("not json", encoding="utf-8")
        with pytest.raises(InstallMarkerError, match="Corrupted install marker"):
            read_install_marker(tmp_path)

    def test_marker_write_error_is_explicit(self, tmp_path: Path) -> None:
        # .orbit is created as a *file*: the marker write fails explicitly.
        (tmp_path / ".orbit").write_text("blocked", encoding="utf-8")
        with pytest.raises(InstallMarkerError):
            write_install_marker(
                tmp_path,
                InstallMarker(
                    plugin_id="demo",
                    version="1.0.0",
                    folder_fingerprint="ab" * 32,
                    installed_at="2026-11-29T12:00:00+00:00",
                ),
            )
