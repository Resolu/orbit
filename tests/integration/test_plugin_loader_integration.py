"""Integration tests for the PluginLoader on a real Core startup (prompt
02-03 §8): the loader is wired after the PluginRegistry, scans the real
``plugins/`` directory of the Orbit home, and the scan → validate → load →
unload flow runs end to end with fake plugins — including the registry
delegation (identity unicity read from the persistent registry, no state
mutation by the loader, PLUGIN-CLS-001) and the namespace-collision
isolation."""

from __future__ import annotations

import socket
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from orbit.core.app import OrbitApp
from orbit.core.manifest.model import PluginManifest
from orbit.core.manifest.validation import ValidationControl
from orbit.core.paths import resolve_orbit_paths
from orbit.core.plugins.loader.loader import (
    PluginAlreadyLoadedError,
    PluginLoader,
)
from orbit.core.plugins.registry.states import PluginState

pytestmark = pytest.mark.integration

#: The fake manifests must target the real Core/SDK versions (0.1.0) to pass
#: the compatibility control of the real startup (prompt 02-01, control 3).
REAL_VERSIONS: dict[str, str] = {"orbit_min": "0.1.0", "sdk_min": "0.1.0"}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
def orbit_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "orbit-home"
    monkeypatch.setenv("ORBIT_HOME", str(home))
    monkeypatch.delenv("ORBIT_PLUGINS_DIR", raising=False)
    return home


@pytest.fixture
def make_app(orbit_home: Path) -> Callable[[], OrbitApp]:
    def _make() -> OrbitApp:
        return OrbitApp(
            resolve_orbit_paths(),
            overrides={
                "server": {"port": _free_port()},
                "plugins": {"stop_timeout_seconds": 2.0},
            },
        )

    return _make


def _manifest(make_manifest: Any, plugin_id: str, **overrides: Any) -> str:
    return make_manifest(plugin_id, **{**REAL_VERSIONS, **overrides})


class TestStartupWiring:
    async def test_loader_is_registered_after_the_registry(
        self, make_app: Callable[[], OrbitApp], orbit_home: Path
    ) -> None:
        app = make_app()
        await app.start()
        try:
            loader = app.registry.get(PluginLoader)
            assert loader.state.value == "running"
            assert app.registry.names.index("plugin-loader") > app.registry.names.index(
                "plugin-registry"
            )
            assert app.component_states().get("plugin-loader") == "running"
            assert app.plugin_loader is loader
            # The real plugins directory of the Orbit home is wired.
            assert loader.scan_directory() == []
        finally:
            await app.stop()


class TestScanValidateLoadFlow:
    async def test_full_flow_with_fake_plugins(
        self,
        make_app: Callable[[], OrbitApp],
        orbit_home: Path,
        make_manifest,
        make_entry_source,
        write_plugin_dir,
    ) -> None:
        plugins_dir = orbit_home / "plugins"
        write_plugin_dir(
            plugins_dir,
            "fake-a",
            manifest=_manifest(make_manifest, "fake-a"),
            entry=make_entry_source(instance_tag="fake-a"),
        )
        app = make_app()
        await app.start()
        try:
            loader = app.plugin_loader
            folders = loader.scan_directory()
            assert [folder.name for folder in folders] == ["fake-a"]
            (folder,) = folders
            validation = loader.validate_manifest(folder)
            assert validation.ok and validation.manifest is not None

            # The loader does not mutate the registry states (CORE-002):
            # the plugin is unknown to the registry until the pipeline
            # (02-05) registers it; the loader only reads.
            registry = app.plugin_registry
            assert registry.get("fake-a") is None

            loaded = loader.load(validation.manifest, folder.path)
            assert loaded.instance == ("fake-a", 1)
            assert loader.loaded_ids() == ("fake-a",)
            assert registry.get("fake-a") is None  # still untouched

            result = loader.unload("fake-a")
            assert result.partial is False
            assert loader.loaded_ids() == ()
        finally:
            await app.stop()

    async def test_identity_unicity_is_checked_against_the_persistent_registry(
        self,
        make_app: Callable[[], OrbitApp],
        orbit_home: Path,
        make_manifest,
        make_entry_source,
        write_plugin_dir,
    ) -> None:
        """A second folder declaring an id already registered fails the
        identity control (MANIFEST-002) — the registry is consulted — and a
        second load of the same id is refused (PLUGIN-CLS-001). The
        conflicting code is never imported."""
        plugins_dir = orbit_home / "plugins"
        write_plugin_dir(
            plugins_dir,
            "first",
            manifest=_manifest(make_manifest, "same-id"),
            entry=make_entry_source(instance_tag="first"),
        )
        write_plugin_dir(
            plugins_dir,
            "second",
            manifest=_manifest(make_manifest, "same-id"),
            entry=make_entry_source(instance_tag="second"),
        )
        app = make_app()
        await app.start()
        try:
            loader = app.plugin_loader
            registry = app.plugin_registry
            folders = {folder.name: folder for folder in loader.scan_directory()}
            first = loader.validate_manifest(folders["first"])
            assert first.ok and first.manifest is not None

            # Simulate the pipeline registering the first folder, then load it.
            registry.register_installed(
                plugin_id="same-id",
                name="First",
                version="0.1.0",
                execution_mode="in-process",
                folder_path=str(plugins_dir / "first"),
                folder_fingerprint="fp-first",
            )
            loaded = loader.load(first.manifest, folders["first"].path)
            assert loaded.instance == ("first", 1)

            # The second folder: standalone validation fails the identity
            # control against the persistent registry (MANIFEST-002).
            second = loader.validate_manifest(folders["second"])
            assert not second.ok
            (issue,) = second.issues
            assert issue.control is ValidationControl.IDENTITY
            assert "same-id" in issue.message

            # And a load attempt for the already-loaded id is refused
            # (PLUGIN-CLS-001); its code is never imported (INSTALL-001).
            with pytest.raises(PluginAlreadyLoadedError):
                loader.load(_same_id_manifest(), folders["second"].path)
            assert not any(
                name.startswith("_orbit_plugin_same_id") and "second" in name
                for name in sys.modules
            )
            assert sys.modules.get(f"{loaded.namespace_root}.plugin") is not None
        finally:
            # Hygiene: a loaded plugin must be unloaded so no plugin module
            # leaks into the shared sys.modules of the next tests.
            if loader.loaded_ids():
                loader.unload("same-id")
            await app.stop()

    async def test_registered_state_is_never_touched_by_the_loader(
        self,
        make_app: Callable[[], OrbitApp],
        orbit_home: Path,
        make_manifest,
        make_entry_source,
        write_plugin_dir,
    ) -> None:
        """The loader delegates the state records to the registry and never
        executes lifecycle transitions: a registered Installed plugin keeps
        its state after a load/unload round trip, and the load of the
        registered plugin does not self-conflict (its own id is excluded
        from the unicity check — MANIFEST-002 is about other plugins)."""
        plugins_dir = orbit_home / "plugins"
        write_plugin_dir(
            plugins_dir,
            "fake-a",
            manifest=_manifest(make_manifest, "fake-a"),
            entry=make_entry_source(),
        )
        app = make_app()
        await app.start()
        try:
            loader = app.plugin_loader
            registry = app.plugin_registry
            (folder,) = loader.scan_directory()
            # The candidate folder is validated BEFORE the (simulated)
            # pipeline registration — afterwards its own id would count as
            # known, which is the pipeline's sequencing, not the loader's.
            validation = loader.validate_manifest(folder)
            assert validation.ok and validation.manifest is not None
            registry.register_installed(
                plugin_id="fake-a",
                name="Fake Plugin",
                version="0.1.0",
                execution_mode="in-process",
                folder_path=str(plugins_dir / "fake-a"),
                folder_fingerprint="fp-a",
            )
            loaded = loader.load(validation.manifest, folder.path)
            assert loaded.instance == ("fake-instance", 1)
            loader.unload("fake-a")
            record = registry.get("fake-a")
            assert record is not None
            assert record.state is PluginState.INSTALLED  # untouched (CORE-002)
        finally:
            await app.stop()


def _same_id_manifest() -> PluginManifest:
    """In-memory manifest of the conflicting second folder (same id, not
    loaded through its own validation)."""
    return PluginManifest.from_dict(
        {
            "apiVersion": 1,
            "id": "same-id",
            "name": "Second",
            "version": "0.1.0",
            "description": "conflicting folder",
            "orbit": {"min": "0.1.0"},
            "sdk": {"min": "0.1.0"},
            "entry": {"module": "plugin", "factory": "create_plugin"},
        }
    )
