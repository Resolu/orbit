"""Integration tests for the Core startup sequence with the StorageManager
(prompt 01-06 §8, arch. 02 §4.1).

Scenarios: ``data/core/orbit.db`` created and migrated at startup, ``tmp/``
purged at every start before the other components, storage registered as a
service of the registry, migration failure blocking the startup explicitly,
and graceful shutdown closing the database.
"""

from __future__ import annotations

import socket
from collections.abc import Callable
from pathlib import Path

import pytest

from orbit.core.app import OrbitApp, OrbitStartupError
from orbit.core.paths import resolve_orbit_paths
from orbit.core.storage.core_db import MIGRATIONS, CoreDatabase
from orbit.core.storage.manager import StorageManager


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
def make_app(orbit_home: Path) -> Callable[..., OrbitApp]:
    def _make(**kwargs: object) -> OrbitApp:
        paths = resolve_orbit_paths()
        typed_kwargs = {
            "overrides": {
                "server": {"port": _free_port()},
                "plugins": {"stop_timeout_seconds": 2.0},
            },
            **kwargs,  # type: ignore[arg-type]
        }
        return OrbitApp(paths, **typed_kwargs)  # type: ignore[arg-type]

    return _make


class TestStartupWiring:
    async def test_storage_is_registered_and_running(
        self, make_app: Callable[[], OrbitApp], orbit_home: Path
    ) -> None:
        app = make_app()
        await app.start()
        try:
            storage = app.registry.get(StorageManager)
            assert storage.state.value == "running"
            assert (orbit_home / "data" / "core" / "orbit.db").exists()
            assert storage.core_database.schema_version == max(m.version for m in MIGRATIONS)
            assert app.component_states().get("storage") == "running"
        finally:
            await app.stop()

    async def test_startup_purges_plugin_tmp_directories(
        self, make_app: Callable[[], OrbitApp], orbit_home: Path
    ) -> None:
        tmp_dir = orbit_home / "data" / "plugins" / "demo" / "tmp"
        tmp_dir.mkdir(parents=True)
        (tmp_dir / "leftover.tmp").write_text("stale")

        app = make_app()
        await app.start()
        try:
            assert list(tmp_dir.rglob("*")) == []
        finally:
            await app.stop()

    async def test_storage_starts_after_config_and_logs(
        self, make_app: Callable[[], OrbitApp]
    ) -> None:
        app = make_app()
        await app.start()
        try:
            names = app.registry.names
            assert names.index("storage") > names.index("logging")
            assert names.index("storage") > names.index("configuration_manager")
        finally:
            await app.stop()

    async def test_graceful_stop_closes_the_database(
        self, make_app: Callable[[], OrbitApp], orbit_home: Path
    ) -> None:
        app = make_app()
        await app.start()
        db_path = orbit_home / "data" / "core" / "orbit.db"
        await app.stop()
        assert not CoreDatabase.is_open(db_path)
        # Restarting after a stop reopens the same base without re-migrating.
        app2 = make_app()
        await app2.start()
        try:
            storage = app2.registry.get(StorageManager)
            assert storage.core_database.schema_version == max(m.version for m in MIGRATIONS)
        finally:
            await app2.stop()


class TestBlockingFailures:
    async def test_unwritable_core_directory_blocks_the_startup(
        self, make_app: Callable[[], OrbitApp], orbit_home: Path
    ) -> None:
        core_dir = orbit_home / "data" / "core"
        core_dir.mkdir(parents=True)
        core_dir.chmod(0o500)
        app = make_app()
        try:
            with pytest.raises(OrbitStartupError):
                await app.start()
            assert app.state == "failed"
        finally:
            core_dir.chmod(0o700)
            await app.stop()

    async def test_corrupted_database_blocks_the_startup(
        self, make_app: Callable[[], OrbitApp], orbit_home: Path
    ) -> None:
        core_dir = orbit_home / "data" / "core"
        core_dir.mkdir(parents=True)
        (core_dir / "orbit.db").write_bytes(b"not a sqlite database" * 50)
        app = make_app()
        with pytest.raises(OrbitStartupError):
            await app.start()
        assert app.state == "failed"
