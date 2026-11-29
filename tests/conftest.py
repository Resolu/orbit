"""Shared fixtures and fake-plugin builders for the PluginLoader tests
(prompt 02-03 §8: fake plugins created in temporary directories, never in
``examples/``)."""

from __future__ import annotations

from pathlib import Path
from typing import Final

import pytest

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
