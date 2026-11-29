"""Loader refusal for an incompatible orbit.ui contract major."""

from __future__ import annotations

from pathlib import Path

import pytest

from orbit.core.manifest.model import SemVer
from orbit.core.plugins.loader.loaded import LoadFailureKind
from orbit.core.plugins.loader.loader import PluginLoader, PluginLoadError

pytestmark = pytest.mark.unit


def test_loader_refuses_incompatible_orbit_ui_major(
    tmp_path: Path, write_plugin_dir, make_entry_source
) -> None:
    manifest = """\
apiVersion: 1
id: ui-v2
name: UI v2
version: 0.1.0
description: Incompatible UI fixture.
orbit:
  min: "1.2.0"
sdk:
  min: "1.2.0"
entry:
  module: plugin
  factory: create_plugin
ui:
  version: "2.0.0"
"""
    plugins = tmp_path / "plugins"
    write_plugin_dir(
        plugins,
        "ui-v2",
        manifest=manifest,
        entry=make_entry_source(),
    )
    loader = PluginLoader(
        plugins,
        core_version=SemVer.parse("1.2.0"),
        sdk_version=SemVer.parse("1.2.0"),
    )
    folder = loader.scan_directory()[0]
    validation = loader.validate_manifest(folder)
    assert validation.ok and validation.manifest is not None
    with pytest.raises(PluginLoadError) as excinfo:
        loader.load(validation.manifest, plugins / "ui-v2")
    assert excinfo.value.cause.kind is LoadFailureKind.UI_COMPATIBILITY
    assert "orbit.ui" in excinfo.value.cause.message
    assert loader.loaded_ids() == ()
