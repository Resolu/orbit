"""Integration tests for the PluginRegistry on a real Core startup
(prompt 02-02 §8).

Scenarios: the registry is a Core component wired after the StorageManager,
plugins and their persistent states survive an Orbit restart on the real
``data/core/orbit.db``, residual transient states injected by a simulated
crash are resolved to documented stable states at startup (with a logged
cause), a missing base is created by migrations and a previous-schema base
is migrated forward without losing its rows.
"""

from __future__ import annotations

import socket
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from orbit.core.app import OrbitApp
from orbit.core.manifest.validation import InstalledInvalidCause
from orbit.core.paths import resolve_orbit_paths
from orbit.core.plugins.installation.debounce import folder_fingerprint
from orbit.core.plugins.registry.registry import LIFECYCLE_AUTHORITY, PluginRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.storage.core_db import MIGRATIONS, CoreDatabase
from orbit.core.storage.manager import StorageManager

pytestmark = pytest.mark.integration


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


def _write_demo_folder(home: Path, name: str, *, broken_manifest: bool = False) -> Path:
    """Create the real plugin folder of a fake registration.

    Since prompt 02-05 the startup inventory reconciles the registry rows
    against the filesystem (the folder is the source of truth of the
    *presence*): a row whose folder is gone becomes ``UninstalledData`` at
    the next start. These tests register rows directly; they therefore back
    them with a real folder so the persisted states stay observable across
    the restart.
    """
    folder = home / "plugins" / name
    folder.mkdir(parents=True, exist_ok=True)
    if broken_manifest:
        (folder / "orbit.plugin.yaml").write_text(
            "apiVersion: 1\nid: [unclosed\n", encoding="utf-8"
        )
    else:
        (folder / "orbit.plugin.yaml").write_text(
            "apiVersion: 1\n"
            f"id: {name}\n"
            "name: Demo Plugin\n"
            "version: 1.0.0\n"
            "description: Fake plugin for the registry persistence tests.\n"
            'orbit:\n  min: "0.1.0"\n'
            'sdk:\n  min: "0.1.0"\n'
            "entry:\n  module: plugin\n  factory: create_plugin\n",
            encoding="utf-8",
        )
        (folder / "plugin.py").write_text(
            "def create_plugin():\n    return object()\n", encoding="utf-8"
        )
    return folder


def _register_demo(
    registry: PluginRegistry, home: Path, *, state: PluginState | None = None
) -> Path:
    folder = _write_demo_folder(home, "demo-plugin")
    summary = registry.register_installed(
        plugin_id="demo-plugin",
        name="Demo Plugin",
        version="1.0.0",
        execution_mode="in-process",
        folder_path=str(folder),
        # The fingerprint of a real installation: the startup inventory of
        # prompt 02-05 re-reads the folder and keeps this value stable.
        folder_fingerprint=folder_fingerprint(folder),
    )
    if state is not None and state is not PluginState.INSTALLED:
        registry.apply_state_change(summary.plugin_id, state, authority=LIFECYCLE_AUTHORITY)
    return folder


class TestStartupWiring:
    async def test_registry_is_registered_after_storage(
        self, make_app: Callable[[], OrbitApp], orbit_home: Path
    ) -> None:
        app = make_app()
        await app.start()
        try:
            registry = app.registry.get(PluginRegistry)
            assert registry.state.value == "running"
            assert app.registry.names.index("plugin-registry") > app.registry.names.index("storage")
            assert app.component_states().get("plugin-registry") == "running"
        finally:
            await app.stop()


class TestPersistenceAcrossRestart:
    async def test_installed_plugin_survives_a_restart(
        self, make_app: Callable[[], OrbitApp], orbit_home: Path
    ) -> None:
        app = make_app()
        await app.start()
        folder = _register_demo(app.registry.get(PluginRegistry), orbit_home)
        await app.stop()

        app2 = make_app()
        await app2.start()
        try:
            record = app2.registry.get(PluginRegistry).get("demo-plugin")
            assert record is not None
            assert record.state is PluginState.INSTALLED
            assert record.name == "Demo Plugin"
            assert record.version == "1.0.0"
            # The startup inventory of prompt 02-05 reconciles the row with
            # the folder (source of truth of the presence) and keeps the
            # fingerprint of the real installation.
            assert record.folder_fingerprint == folder_fingerprint(folder)
        finally:
            await app2.stop()

    async def test_persistent_states_survive_a_restart(
        self, make_app: Callable[[], OrbitApp], orbit_home: Path
    ) -> None:
        app = make_app()
        await app.start()
        registry = app.registry.get(PluginRegistry)
        _register_demo(registry, orbit_home, state=PluginState.DISABLED)
        broken_folder = _write_demo_folder(orbit_home, "broken-plugin", broken_manifest=True)
        registry.register_installed_invalid(
            plugin_id="broken-plugin",
            name="Broken",
            version="0.1.0",
            execution_mode="in-process",
            folder_path=str(broken_folder),
            folder_fingerprint="fp-broken",
            cause=InstalledInvalidCause(
                control="structure",
                field="entry.module",
                message="Entry module 'main' not found in the plugin directory",
                details={},
                detected_at="2026-11-29T12:00:00+00:00",
            ),
        )
        await app.stop()

        app2 = make_app()
        await app2.start()
        try:
            registry2 = app2.registry.get(PluginRegistry)
            disabled = registry2.get("demo-plugin")
            assert disabled is not None
            assert disabled.state is PluginState.DISABLED
            invalid = registry2.get("broken-plugin")
            assert invalid is not None
            assert invalid.state is PluginState.INSTALLED_INVALID
            assert invalid.error_cause is not None
            assert invalid.error_cause.control == "structure"
            assert (
                invalid.error_cause.message
                == "Entry module 'main' not found in the plugin directory"
            )
        finally:
            await app2.stop()


class TestResidualTransientResolution:
    def _inject_residual_state(self, db_path: Path, plugin_id: str, state: str) -> None:
        # Simulated crash: the raw connection is used while Orbit is stopped
        # (test injection only — the Core itself keeps its single connection).
        connection = sqlite3.connect(db_path)
        try:
            connection.execute(
                "UPDATE plugin_registry SET state = ? WHERE plugin_id = ?",
                (state, plugin_id),
            )
            connection.commit()
        finally:
            connection.close()

    async def test_residual_transient_states_are_resolved_at_startup(
        self, make_app: Callable[[], OrbitApp], orbit_home: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        db_path = orbit_home / "data" / "core" / "orbit.db"
        app = make_app()
        await app.start()
        registry = app.registry.get(PluginRegistry)
        _register_demo(registry, orbit_home, state=PluginState.DISABLED)
        loading_folder = _write_demo_folder(orbit_home, "loading-plugin")
        registry.register_installed(
            plugin_id="loading-plugin",
            name="Loading",
            version="1.0.0",
            execution_mode="in-process",
            folder_path=str(loading_folder),
            folder_fingerprint="fp-2",
        )
        await app.stop()

        self._inject_residual_state(db_path, "demo-plugin", "stopping")
        self._inject_residual_state(db_path, "loading-plugin", "loading")

        app2 = make_app()
        await app2.start()
        try:
            registry2 = app2.registry.get(PluginRegistry)
            stopped = registry2.get("demo-plugin")
            assert stopped is not None
            assert stopped.state is PluginState.INSTALLED
            assert stopped.error_cause is not None
            assert "stopping" in stopped.error_cause.message
            loading = registry2.get("loading-plugin")
            assert loading is not None
            assert loading.state is PluginState.INSTALLED
            assert loading.error_cause is not None
            assert "loading" in loading.error_cause.message
            # The resolution cause is journalised (prompt 02-02 §8).
            assert any("residual" in record.message.lower() for record in caplog.records)
        finally:
            await app2.stop()


class TestMigrationCases:
    async def test_missing_base_is_created_by_migrations(
        self, make_app: Callable[[], OrbitApp], orbit_home: Path
    ) -> None:
        app = make_app()
        await app.start()
        try:
            db_path = orbit_home / "data" / "core" / "orbit.db"
            assert db_path.exists()
            assert app.registry.get(StorageManager).core_database.schema_version == max(
                migration.version for migration in MIGRATIONS
            )
        finally:
            await app.stop()

    async def test_previous_schema_version_is_migrated_incrementally(
        self, make_app: Callable[[], OrbitApp], orbit_home: Path
    ) -> None:
        # A base left at the previous schema version (v2, i.e. before the
        # registry columns of this prompt) is migrated forward on startup and
        # its pre-existing rows survive.
        core_dir = orbit_home / "data" / "core"
        core_dir.mkdir(parents=True)
        db_path = core_dir / "orbit.db"
        previous = MIGRATIONS[-2]
        database = CoreDatabase.open(
            db_path, backups_dir=orbit_home / "backups", target_version=previous.version
        )
        try:
            with database.connect() as connection:
                connection.execute(
                    "INSERT INTO plugin_registry (plugin_id, state, updated_at) "
                    "VALUES ('legacy-plugin', 'installed', '2026-11-29T00:00:00+00:00')"
                )
        finally:
            database.close()

        app = make_app()
        await app.start()
        try:
            storage = app.registry.get(StorageManager)
            assert storage.core_database.schema_version == max(
                migration.version for migration in MIGRATIONS
            )
            record = app.registry.get(PluginRegistry).get("legacy-plugin")
            assert record is not None
            assert record.state is PluginState.INSTALLED
        finally:
            await app.stop()
