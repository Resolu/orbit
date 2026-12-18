"""Unit tests for PluginLoader.load/unload (prompt 02-03 §5.5/§5.7):
nominal load, single factory call, absent factory, factory exception, PLUGIN-
CLS-001 double instantiation, PLUGIN-CLS-005 diagnostics, INSTALL-001 trap
module, subprocess-mode cause, unload and partial-unload marker."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

from orbit.core.manifest.model import PluginManifest, SemVer
from orbit.core.plugins.loader.loaded import LoadedState, LoadFailureKind
from orbit.core.plugins.loader.loader import (
    CAUSE_SUBPROCESS_MODE,
    PluginAlreadyLoadedError,
    PluginLoader,
    PluginLoadError,
    PluginNotLoadedError,
)

pytestmark = pytest.mark.unit

#: Core/SDK versions the fake manifests target (same convention as the
#: 02-01 test suite: the examples target an Orbit 1.x).
CORE_VERSION = "1.2.0"


@pytest.fixture
def loader(tmp_path: Path) -> PluginLoader:
    return PluginLoader(
        tmp_path / "plugins",
        core_version=SemVer.parse(CORE_VERSION),
        sdk_version=SemVer.parse(CORE_VERSION),
    )


def _valid_manifest_of(
    loader: PluginLoader, folder_name: str, tmp_path: Path
) -> tuple[PluginManifest, Path]:
    (folder,) = [f for f in loader.scan_directory() if f.name == folder_name]
    validation = loader.validate_manifest(folder)
    assert validation.ok and validation.manifest is not None
    return validation.manifest, tmp_path / "plugins" / folder_name


def test_nominal_load_calls_the_factory_exactly_once(
    tmp_path: Path,
    loader: PluginLoader,
    make_manifest,
    make_entry_source,
    write_plugin_dir,
) -> None:
    write_plugin_dir(
        tmp_path / "plugins",
        "fake-a",
        manifest=make_manifest("fake-a"),
        entry=make_entry_source(),
    )
    manifest, folder = _valid_manifest_of(loader, "fake-a", tmp_path)
    loaded = loader.load(manifest, folder)
    try:
        assert loaded.plugin_id == "fake-a"
        assert loaded.version == "0.1.0"
        assert loaded.state is LoadedState.LOADED
        assert loaded.manifest is not None
        assert loaded.folder == folder
        assert loaded.instance == ("fake-instance", 1)
        # The factory ran exactly once (counter inside the fake plugin).
        entry = sys.modules[f"{loaded.namespace_root}.plugin"]
        assert entry.CALLS == 1
        # The loaded plugin is tracked; a second load is refused.
        assert loader.loaded_ids() == ("fake-a",)
    finally:
        loader.unload("fake-a")


def test_factory_absent_gives_a_structured_cause_and_no_partial_state(
    tmp_path: Path,
    loader: PluginLoader,
    make_manifest,
    make_entry_source,
    write_plugin_dir,
) -> None:
    write_plugin_dir(
        tmp_path / "plugins",
        "nofactory",
        manifest=make_manifest("nofactory", factory="build_plugin"),
        entry=make_entry_source(),  # defines create_plugin, not build_plugin
    )
    manifest, folder = _valid_manifest_of(loader, "nofactory", tmp_path)
    with pytest.raises(PluginLoadError) as excinfo:
        loader.load(manifest, folder)
    cause = excinfo.value.cause
    assert cause.kind is LoadFailureKind.FACTORY_ABSENT
    assert "build_plugin" in cause.message
    # No partial state: modules removed, nothing tracked.
    assert loader.loaded_ids() == ()
    # No partial state: the namespace of this failed load is fully removed.
    assert not any("nofactory" in name for name in sys.modules)
    # The failure is not sticky: a corrected folder loads.
    write_plugin_dir(
        tmp_path / "plugins",
        "nofactory",
        manifest=make_manifest("nofactory", factory="create_plugin"),
        entry=make_entry_source(),
    )
    manifest, folder = _valid_manifest_of(loader, "nofactory", tmp_path)
    loaded = loader.load(manifest, folder)
    loader.unload("nofactory")
    assert loaded.instance is not None


def test_factory_exception_gives_a_structured_cause(
    tmp_path: Path, loader: PluginLoader, make_manifest, write_plugin_dir
) -> None:
    write_plugin_dir(
        tmp_path / "plugins",
        "failing",
        manifest=make_manifest("failing"),
        entry="def create_plugin():\n    raise ValueError('constructor boom')\n",
    )
    manifest, folder = _valid_manifest_of(loader, "failing", tmp_path)
    with pytest.raises(PluginLoadError) as excinfo:
        loader.load(manifest, folder)
    cause = excinfo.value.cause
    assert cause.kind is LoadFailureKind.FACTORY_ERROR
    assert cause.exception_type == "ValueError"
    assert "constructor boom" in cause.message
    assert excinfo.value.__cause__ is not None  # kept for the log, not propagated raw
    assert loader.loaded_ids() == ()
    assert not any("failing" in name for name in sys.modules)


def test_double_load_is_refused_plugin_cls_001(
    tmp_path: Path,
    loader: PluginLoader,
    make_manifest,
    make_entry_source,
    write_plugin_dir,
) -> None:
    write_plugin_dir(
        tmp_path / "plugins",
        "fake-a",
        manifest=make_manifest("fake-a"),
        entry=make_entry_source(),
    )
    manifest, folder = _valid_manifest_of(loader, "fake-a", tmp_path)
    loaded = loader.load(manifest, folder)
    try:
        entry = sys.modules[f"{loaded.namespace_root}.plugin"]
        with pytest.raises(PluginAlreadyLoadedError) as excinfo:
            loader.load(manifest, folder)
        assert excinfo.value.cause.kind is LoadFailureKind.ALREADY_LOADED
        # The factory was NOT called a second time (PLUGIN-CLS-001 evidence).
        assert entry.CALLS == 1
    finally:
        loader.unload("fake-a")
    # After an unload (no living instance), a load is allowed again.
    loaded_again = loader.load(manifest, folder)
    loader.unload("fake-a")
    assert loaded_again.instance == ("fake-instance", 1)


def test_invalid_manifest_never_imports_the_trap_module(
    tmp_path: Path, loader: PluginLoader, caplog: pytest.LogCaptureFixture, write_plugin_dir
) -> None:
    """INSTALL-001: an entry module that writes a file at import is never
    imported while the manifest validation fails."""
    plugins = tmp_path / "plugins"
    marker = tmp_path / "trap-marker.txt"
    write_plugin_dir(
        plugins,
        "trap",
        # Invalid manifest: the required `description` field is missing.
        manifest="apiVersion: 1\nid: trap\nname: Trap\nversion: 0.1.0\n",
        entry=f"open({str(marker)!r}, 'w', encoding='utf-8').write('imported')\n"
        "def create_plugin():\n    return ('trap',)\n",
    )
    in_memory = PluginManifest.from_dict(
        {
            "apiVersion": 1,
            "id": "trap",
            "name": "Trap",
            "version": "0.1.0",
            "description": "in-memory manifest of an invalid folder",
            "orbit": {"min": "1.0.0"},
            "sdk": {"min": "1.0.0"},
            "entry": {"module": "plugin", "factory": "create_plugin"},
        }
    )
    with (
        caplog.at_level(logging.DEBUG, logger="orbit.core.plugins.loader"),
        pytest.raises(PluginLoadError) as excinfo,
    ):
        loader.load(in_memory, plugins / "trap")
    assert excinfo.value.cause.kind is LoadFailureKind.VALIDATION
    assert not marker.exists(), "INSTALL-001 violated: the trap module was imported"
    assert loader.loaded_ids() == ()


def test_subprocess_mode_is_refused_with_an_explicit_cause(
    tmp_path: Path,
    loader: PluginLoader,
    make_manifest,
    make_entry_source,
    write_plugin_dir,
) -> None:
    write_plugin_dir(
        tmp_path / "plugins",
        "heavy",
        manifest=make_manifest("heavy", mode="subprocess"),
        entry=make_entry_source(instance_tag="heavy"),
    )
    manifest, folder = _valid_manifest_of(loader, "heavy", tmp_path)
    with pytest.raises(PluginLoadError) as excinfo:
        loader.load(manifest, folder)
    cause = excinfo.value.cause
    assert cause.kind is LoadFailureKind.UNSUPPORTED_MODE
    assert cause.message == CAUSE_SUBPROCESS_MODE
    assert loader.loaded_ids() == ()


def test_syntax_error_entry_module_gives_a_structured_cause(
    tmp_path: Path, loader: PluginLoader, make_manifest, write_plugin_dir
) -> None:
    write_plugin_dir(
        tmp_path / "plugins",
        "broken",
        manifest=make_manifest("broken"),
        entry="def create_plugin(:\n    return None\n",
    )
    manifest, folder = _valid_manifest_of(loader, "broken", tmp_path)
    with pytest.raises(PluginLoadError) as excinfo:
        loader.load(manifest, folder)
    cause = excinfo.value.cause
    assert cause.kind is LoadFailureKind.IMPORT
    assert cause.exception_type == "SyntaxError"
    assert loader.loaded_ids() == ()


def test_import_side_effects_are_reported_but_do_not_block(
    tmp_path: Path,
    loader: PluginLoader,
    caplog: pytest.LogCaptureFixture,
    make_manifest,
    make_entry_source,
    write_plugin_dir,
) -> None:
    """PLUGIN-CLS-005 (SHOULD): a thread started at import is journalised as
    a warning and the load continues; the signal is visible in the result."""
    entry = (
        "import threading\n"
        "_event = threading.Event()\n"
        "def _wait():\n"
        "    _event.wait(timeout=5)\n"
        "threading.Thread(target=_wait, name='residual-thread', daemon=True).start()\n"
        + make_entry_source(instance_tag="threaded")
    )
    write_plugin_dir(
        tmp_path / "plugins", "threaded", manifest=make_manifest("threaded"), entry=entry
    )
    manifest, folder = _valid_manifest_of(loader, "threaded", tmp_path)
    with caplog.at_level("WARNING", logger="orbit.core.plugins.loader"):
        loaded = loader.load(manifest, folder)
    try:
        assert loaded.state is LoadedState.LOADED  # not refused (SHOULD)
        assert [effect.kind for effect in loaded.side_effects] == ["thread"]
        assert any("PLUGIN-CLS-005" in record.message for record in caplog.records), (
            "the side-effect signal must be journalised"
        )
    finally:
        loader.unload("threaded")


def test_unload_removes_the_plugin_modules(
    tmp_path: Path,
    loader: PluginLoader,
    make_manifest,
    make_entry_source,
    write_plugin_dir,
) -> None:
    write_plugin_dir(
        tmp_path / "plugins",
        "fake-a",
        manifest=make_manifest("fake-a"),
        entry=make_entry_source(),
    )
    manifest, folder = _valid_manifest_of(loader, "fake-a", tmp_path)
    loaded = loader.load(manifest, folder)
    root = loaded.namespace_root
    assert f"{root}.plugin" in sys.modules
    result = loader.unload("fake-a")
    assert result.partial is False
    assert result.plugin_id == "fake-a"
    assert f"{root}.plugin" not in sys.modules
    assert not any(name.startswith(root) for name in sys.modules)
    assert loader.loaded_ids() == ()
    assert loader.get_loaded("fake-a") is None


def test_unload_of_unknown_plugin_raises(tmp_path: Path, loader: PluginLoader) -> None:
    with pytest.raises(PluginNotLoadedError):
        loader.unload("ghost")


def test_unload_with_residual_thread_is_marked_partial(
    tmp_path: Path,
    loader: PluginLoader,
    caplog: pytest.LogCaptureFixture,
    make_manifest,
    write_plugin_dir,
) -> None:
    """arch. 06 §3.2: a plugin thread still alive at unload marks the unload
    partial; the incident is journalised with the restart/subprocess
    recommendation. The test thread is a daemon and dies by timeout."""
    entry = (
        "import threading\n"
        "_event = threading.Event()\n"
        "def _wait():\n"
        "    _event.wait(timeout=10)\n"
        "threading.Thread(target=_wait, name='residual-thread', daemon=True).start()\n"
        "def create_plugin():\n    return ('residual',)\n"
    )
    write_plugin_dir(
        tmp_path / "plugins", "residual", manifest=make_manifest("residual"), entry=entry
    )
    manifest, folder = _valid_manifest_of(loader, "residual", tmp_path)
    loaded = loader.load(manifest, folder)
    with caplog.at_level("ERROR", logger="orbit.core.plugins.loader"):
        result = loader.unload("residual")
    assert result.partial is True
    assert result.residual_threads == ("residual-thread",)
    assert "Restart Orbit" in result.message
    assert "subprocess" in result.message
    assert any("Unload incident" in record.message for record in caplog.records)
    # The tombstone keeps the partial marker readable for the diagnostics.
    assert loaded.state is LoadedState.LOADED  # returned snapshot was taken at load


def test_two_plugins_with_the_same_entry_module_do_not_collide(
    tmp_path: Path,
    loader: PluginLoader,
    make_manifest,
    make_entry_source,
    write_plugin_dir,
) -> None:
    """The isolated namespace is the structural protection against module
    collisions (prompt 02-03 §12): same entry.module, distinct plugins."""
    plugins = tmp_path / "plugins"
    for plugin_id in ("coll-a", "coll-b"):
        write_plugin_dir(
            plugins,
            plugin_id,
            manifest=make_manifest(plugin_id),
            entry=make_entry_source(instance_tag=plugin_id),
        )
    instances = []
    roots = []
    for plugin_id in ("coll-a", "coll-b"):
        (folder,) = [f for f in loader.scan_directory() if f.name == plugin_id]
        validation = loader.validate_manifest(folder)
        assert validation.ok and validation.manifest is not None
        loaded = loader.load(validation.manifest, folder.path)
        instances.append(loaded.instance)
        roots.append(loaded.namespace_root)
    try:
        assert instances[0] != instances[1]
        assert roots[0] != roots[1]
        assert instances[0][0] == "coll-a"
        assert instances[1][0] == "coll-b"
        # Both entry modules coexist in sys.modules under distinct names.
        assert f"{roots[0]}.plugin" in sys.modules
        assert f"{roots[1]}.plugin" in sys.modules
    finally:
        loader.unload("coll-a")
        loader.unload("coll-b")
    assert not any(name.startswith(roots[0]) or name.startswith(roots[1]) for name in sys.modules)
