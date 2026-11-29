"""Unit tests for ORBIT_HOME / ORBIT_PLUGINS_DIR resolution (prompt 01-02).

Rules under test (architecture 02 §3):
- ``ORBIT_HOME`` from the environment, default ``~/.orbit`` (Windows:
  ``%APPDATA%/orbit``).
- ``ORBIT_PLUGINS_DIR`` from the environment, default ``<orbit-home>/plugins``.
- ``~`` is expanded; missing directories are created on demand; a non-writable
  path is an explicit error.
"""

from __future__ import annotations

import stat
from pathlib import Path

import pytest

from orbit.core.paths import OrbitPathError, OrbitPaths, resolve_orbit_paths


class TestResolution:
    def test_default_home_is_dot_orbit_in_user_home(self) -> None:
        paths = resolve_orbit_paths(env={}, platform="linux")
        assert paths.home == Path.home() / ".orbit"
        assert paths.plugins_dir == Path.home() / ".orbit" / "plugins"

    def test_orbit_home_env_override(self) -> None:
        paths = resolve_orbit_paths(env={"ORBIT_HOME": "/tmp/orbit-custom"}, platform="linux")
        assert paths.home == Path("/tmp/orbit-custom")
        assert paths.plugins_dir == Path("/tmp/orbit-custom/plugins")

    def test_orbit_plugins_dir_env_override(self) -> None:
        paths = resolve_orbit_paths(
            env={"ORBIT_HOME": "/tmp/orbit-home", "ORBIT_PLUGINS_DIR": "/tmp/orbit-plugins"},
            platform="linux",
        )
        assert paths.plugins_dir == Path("/tmp/orbit-plugins")

    def test_tilde_is_expanded(self) -> None:
        paths = resolve_orbit_paths(env={"ORBIT_HOME": "~/.orbit-unit-tests"}, platform="linux")
        assert "~" not in str(paths.home)
        assert paths.home == Path.home() / ".orbit-unit-tests"

    def test_windows_default_uses_appdata(self) -> None:
        paths = resolve_orbit_paths(
            env={},
            platform="win32",
            appdata=Path("/fake/AppData/Roaming"),
        )
        assert paths.home == Path("/fake/AppData/Roaming/orbit")
        assert paths.plugins_dir == Path("/fake/AppData/Roaming/orbit/plugins")

    def test_windows_without_appdata_is_an_explicit_error(self) -> None:
        with pytest.raises(OrbitPathError, match="APPDATA"):
            resolve_orbit_paths(env={}, platform="win32", appdata=None)

    def test_read_from_os_environ_by_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ORBIT_HOME", "/tmp/orbit-from-os-env")
        paths = resolve_orbit_paths()
        assert paths.home == Path("/tmp/orbit-from-os-env")


class TestEnsureDirectories:
    def test_creates_missing_directories(self, tmp_path: Path) -> None:
        home = tmp_path / "orbit-home"
        paths = OrbitPaths(home=home, plugins_dir=home / "plugins")

        paths.ensure_directories()

        assert home.is_dir()
        assert (home / "plugins").is_dir()

    def test_existing_directories_are_kept(self, tmp_path: Path) -> None:
        home = tmp_path / "orbit-home"
        home.mkdir()
        (home / "plugins").mkdir()
        paths = OrbitPaths(home=home, plugins_dir=home / "plugins")

        paths.ensure_directories()

        assert home.is_dir()
        assert (home / "plugins").is_dir()

    def test_unwritable_home_is_an_explicit_error(self, tmp_path: Path) -> None:
        home = tmp_path / "orbit-home"
        home.mkdir()
        home.chmod(stat.S_IRUSR | stat.S_IXUSR)
        paths = OrbitPaths(home=home, plugins_dir=home / "plugins")
        try:
            with pytest.raises(OrbitPathError, match="not writable"):
                paths.ensure_directories()
        finally:
            home.chmod(stat.S_IRWXU)

    def test_unwritable_plugins_dir_is_an_explicit_error(self, tmp_path: Path) -> None:
        home = tmp_path / "orbit-home"
        plugins = home / "plugins"
        plugins.mkdir(parents=True)
        plugins.chmod(stat.S_IRUSR | stat.S_IXUSR)
        paths = OrbitPaths(home=home, plugins_dir=plugins)
        try:
            with pytest.raises(OrbitPathError, match="not writable"):
                paths.ensure_directories()
        finally:
            plugins.chmod(stat.S_IRWXU)
