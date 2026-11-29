"""E2E tests of the ``orbit plugins`` validation CLI (prompt 02-06 §8).

Two levels:

- **in-process**: the exact command path of the CLI
  (:func:`orbit.core.cli._run_plugins_command`) is driven against a real
  :class:`orbit.core.app.OrbitApp` booted on a temporary Orbit home —
  full bootstrap (HTTP server included), real PluginManager facade;
- **subprocess**: the ``orbit`` console script entry point
  (``orbit.core.cli:main``) is run in a fresh interpreter with
  ``ORBIT_HOME`` pointing at a temporary home — the scenario a human
  operator would run.

The CLI boots the Core in-process (v1 is single-process, STOR-002; the
admin HTTP API arrives in phase 04): a free HTTP port is written into
``<home>/config/orbit.toml`` for every scenario.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import LIFECYCLE_LOG_ENV, _make_lifecycle_entry_source
from orbit.core.app import OrbitApp
from orbit.core.cli import _run_plugins_command

pytestmark = pytest.mark.e2e


def _manifest_text(plugin_id: str = "demo", version: str = "0.1.0") -> str:
    return (
        "apiVersion: 1\n"
        f"id: {plugin_id}\n"
        "name: Demo Plugin\n"
        f"version: {version}\n"
        "description: Fake plugin for the CLI E2E tests.\n"
        "orbit:\n"
        '  min: "0.1.0"\n'
        "sdk:\n"
        '  min: "0.1.0"\n'
        "entry:\n"
        "  module: plugin\n"
        "  factory: create_plugin\n"
    )


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _prepare_home(tmp_path: Path, *, plugin_id: str | None = None) -> Path:
    """A temporary Orbit home with a free-port configuration (and the fake
    plugin folder when ``plugin_id`` is given)."""
    home = tmp_path / "orbit-home"
    (home / "config").mkdir(parents=True)
    (home / "config" / "orbit.toml").write_text(
        f"[server]\nhost = '127.0.0.1'\nport = {_free_port()}\n", encoding="utf-8"
    )
    if plugin_id is not None:
        folder = home / "plugins" / plugin_id
        folder.mkdir(parents=True)
        (folder / "orbit.plugin.yaml").write_text(_manifest_text(plugin_id), encoding="utf-8")
        (folder / "plugin.py").write_text(_make_lifecycle_entry_source(), encoding="utf-8")
    return home


def _args(command: str, plugin_id: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(plugins_command=command, plugin_id=plugin_id)


@pytest.fixture(name="cli_home")
def _cli_home(tmp_path: Path):
    return _prepare_home(tmp_path, plugin_id="demo")


class TestInProcessCommands:
    async def test_list_reflects_the_registry_on_a_started_core(self, cli_home, monkeypatch):
        monkeypatch.setenv(LIFECYCLE_LOG_ENV, str(cli_home / "hooks.jsonl"))
        app = OrbitApp(_paths(cli_home))
        exit_code = await _run_plugins_command(app, _args("list"))
        assert exit_code == 0
        # The command shut the core down cleanly.
        assert app.state.value == "stopped"

    async def test_deactivate_then_activate_persist_through_the_facade(
        self, cli_home, monkeypatch, capsys
    ):
        monkeypatch.setenv(LIFECYCLE_LOG_ENV, str(cli_home / "hooks.jsonl"))
        # Auto-activated at startup: the plugin is Active.
        app = OrbitApp(_paths(cli_home))
        assert await _run_plugins_command(app, _args("deactivate", "demo")) == 0
        # A fresh boot sees the durable Disabled decision (LC-007)...
        app = OrbitApp(_paths(cli_home))
        assert await _run_plugins_command(app, _args("list")) == 0
        out = capsys.readouterr().out
        assert "demo" in out
        assert "disabled" in out
        # ...and `activate` brings it back to Active, durably.
        app = OrbitApp(_paths(cli_home))
        assert await _run_plugins_command(app, _args("activate", "demo")) == 0
        app = OrbitApp(_paths(cli_home))
        assert await _run_plugins_command(app, _args("list")) == 0
        out = capsys.readouterr().out
        assert "active" in out

    async def test_unknown_plugin_fails_with_an_explicit_error(self, cli_home, capsys):
        # One Core boot per command (the in-process bootstrap does not
        # support a restart of the same OrbitApp instance).
        app = OrbitApp(_paths(cli_home))
        assert await _run_plugins_command(app, _args("activate", "ghost")) == 1
        captured = capsys.readouterr()
        assert "ghost" in captured.out
        assert "not registered" in captured.out
        app = OrbitApp(_paths(cli_home))
        assert await _run_plugins_command(app, _args("diagnostics", "ghost")) == 1
        assert "not registered" in capsys.readouterr().err

    async def test_diagnostics_output(self, cli_home, monkeypatch, capsys):
        monkeypatch.setenv(LIFECYCLE_LOG_ENV, str(cli_home / "hooks.jsonl"))
        app = OrbitApp(_paths(cli_home))
        assert await _run_plugins_command(app, _args("diagnostics", "demo")) == 0
        out = capsys.readouterr().out
        assert "plugin: demo" in out
        assert "state: active" in out
        assert "last transition:" in out
        assert "recent events:" in out


class TestSubprocessCli:
    """The real ``orbit`` console script, fresh interpreter per command."""

    def _run(self, home: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
        env = {"ORBIT_HOME": str(home), "PATH": "/usr/bin:/bin"}
        return subprocess.run(
            [sys.executable, "-m", "orbit.core.cli", "plugins", *arguments],
            capture_output=True,
            text=True,
            cwd=str(Path(__file__).resolve().parents[2]),
            env={**os.environ, **env},
            timeout=120,
            check=False,
        )

    def test_list_shows_the_installed_plugin(self, cli_home):
        completed = self._run(cli_home, "list")
        assert completed.returncode == 0, completed.stderr
        assert "demo" in completed.stdout
        assert "active" in completed.stdout

    def test_deactivate_activate_round_trip(self, cli_home):
        assert self._run(cli_home, "deactivate", "demo").returncode == 0
        listed = self._run(cli_home, "list")
        assert listed.returncode == 0
        assert "disabled" in listed.stdout
        assert self._run(cli_home, "activate", "demo").returncode == 0
        listed = self._run(cli_home, "list")
        assert listed.returncode == 0
        assert "active" in listed.stdout

    def test_unknown_plugin_exits_non_zero_with_a_readable_error(self, cli_home):
        completed = self._run(cli_home, "activate", "ghost")
        assert completed.returncode == 1
        assert "ghost" in completed.stdout + completed.stderr


def _paths(home: Path) -> Any:
    from orbit.core.paths import OrbitPaths

    return OrbitPaths(home=home, plugins_dir=home / "plugins")
