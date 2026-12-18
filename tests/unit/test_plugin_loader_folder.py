"""Unit tests for the plugins-directory scan (prompt 02-03 §5.1, arch. 08
§2.2/§4): raw states, causes, hidden/partial folders, subprocess cause —
never an import of plugin code."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from orbit.core.plugins.loader.folder import (
    CAUSE_SUBPROCESS_MODE,
    INSTALL_MARKER,
    PluginFolder,
    RawFolderState,
    scan_plugin_folders,
)

pytestmark = pytest.mark.unit


def test_missing_plugins_dir_yields_empty_scan(tmp_path: Path) -> None:
    assert scan_plugin_folders(tmp_path / "nowhere") == []


def test_empty_plugins_dir_yields_empty_scan(tmp_path: Path) -> None:
    (tmp_path / "plugins").mkdir()
    assert scan_plugin_folders(tmp_path / "plugins") == []


def test_ready_folder_is_listed_with_no_cause(
    tmp_path: Path, make_manifest, make_entry_source, write_plugin_dir
) -> None:
    plugins = tmp_path / "plugins"
    write_plugin_dir(plugins, "fake-a", manifest=make_manifest("fake-a"), entry=make_entry_source())
    folders = scan_plugin_folders(plugins)
    assert len(folders) == 1
    folder = folders[0]
    assert isinstance(folder, PluginFolder)
    assert folder.name == "fake-a"
    assert folder.path == plugins / "fake-a"
    assert folder.manifest_present is True
    assert folder.raw_state is RawFolderState.READY
    assert folder.execution_mode == "in-process"
    assert folder.cause is None
    assert folder.install_marker_present is False


def test_install_marker_is_detected_informationally(
    tmp_path: Path, make_manifest, make_entry_source, write_plugin_dir
) -> None:
    plugins = tmp_path / "plugins"
    write_plugin_dir(
        plugins,
        "fake-a",
        manifest=make_manifest("fake-a"),
        entry=make_entry_source(),
        extra_files={INSTALL_MARKER: "{}"},
    )
    (folders,) = scan_plugin_folders(plugins)
    assert folders.install_marker_present is True


def test_folder_without_manifest_is_listed_with_cause(
    tmp_path: Path, make_entry_source, write_plugin_dir
) -> None:
    plugins = tmp_path / "plugins"
    write_plugin_dir(plugins, "no-manifest", entry=make_entry_source())
    (folders,) = scan_plugin_folders(plugins)
    assert folders.raw_state is RawFolderState.NO_MANIFEST
    assert folders.manifest_present is False
    assert folders.cause is not None
    assert "manifest" in folders.cause


def test_unreadable_manifest_is_listed_with_cause(tmp_path: Path, write_plugin_dir) -> None:
    plugins = tmp_path / "plugins"
    write_plugin_dir(plugins, "broken-yaml", manifest="apiVersion: 1\nid: [unclosed\n", entry=None)
    (folders,) = scan_plugin_folders(plugins)
    assert folders.raw_state is RawFolderState.UNREADABLE_MANIFEST
    assert folders.manifest_present is True
    assert folders.cause is not None
    assert "parsed" in folders.cause


def test_hidden_folders_and_files_are_ignored(
    tmp_path: Path, make_manifest, write_plugin_dir
) -> None:
    plugins = tmp_path / "plugins"
    write_plugin_dir(plugins, ".hidden", manifest=make_manifest("hidden"))
    write_plugin_dir(plugins, "visible", manifest=make_manifest("visible"))
    (plugins / "stray-file.txt").write_text("not a folder", encoding="utf-8")
    folders = scan_plugin_folders(plugins)
    assert [folder.name for folder in folders] == ["visible"]


def test_subprocess_mode_is_listed_with_explicit_cause(
    tmp_path: Path, make_manifest, make_entry_source, write_plugin_dir
) -> None:
    plugins = tmp_path / "plugins"
    write_plugin_dir(
        plugins,
        "sub",
        manifest=make_manifest("sub", mode="subprocess"),
        entry=make_entry_source(),
    )
    (folders,) = scan_plugin_folders(plugins)
    assert folders.raw_state is RawFolderState.READY
    assert folders.execution_mode == "subprocess"
    assert folders.cause == CAUSE_SUBPROCESS_MODE


def test_scan_never_imports_plugin_code(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, make_manifest, write_plugin_dir
) -> None:
    """A trap entry module is never executed by the scan (INSTALL-001)."""
    plugins = tmp_path / "plugins"
    marker = tmp_path / "scan-trap.txt"
    write_plugin_dir(
        plugins,
        "trap",
        manifest=make_manifest("trap"),
        entry=f"open({str(marker)!r}, 'w').write('imported')\n",
    )
    with caplog.at_level(logging.DEBUG, logger="orbit.core.plugins.loader"):
        scan_plugin_folders(plugins)
    assert not marker.exists()
