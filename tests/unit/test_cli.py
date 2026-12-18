"""Unit tests for the `orbit` CLI (prompt 01-02).

The CLI delegates to the bootstrap; these tests cover the user-facing
behaviours: argument parsing, `stop` without a running core, and `stop`
against a live process (SIGTERM delivery).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from orbit.core import cli
from orbit.core.paths import OrbitPaths


def test_missing_command_exits_with_usage_error() -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli.main([])

    assert excinfo.value.code == 2


def test_stop_without_running_core_reports_and_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ORBIT_HOME", str(tmp_path / "orbit-home"))

    exit_code = cli.main(["stop"])

    assert exit_code == 1
    assert "not running" in capsys.readouterr().out


def test_stop_with_stale_pid_file_removes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "orbit-home"
    home.mkdir()
    pid_file = home / cli.PID_FILE_NAME
    pid_file.write_text("999999999", encoding="utf-8")
    monkeypatch.setenv("ORBIT_HOME", str(home))

    exit_code = cli.main(["stop"])

    assert exit_code == 1
    assert not pid_file.exists()
    assert "stale" in capsys.readouterr().out


def test_stop_sends_sigterm_to_running_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "orbit-home"
    home.mkdir()
    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
    )
    (home / cli.PID_FILE_NAME).write_text(str(process.pid), encoding="utf-8")
    monkeypatch.setenv("ORBIT_HOME", str(home))

    def reaping_alive_check(pid: int) -> bool:
        if pid == process.pid:
            return process.poll() is None  # reap the zombie so the wait loop progresses
        return cli._process_alive(pid)

    monkeypatch.setattr(cli, "_process_alive", reaping_alive_check)
    try:
        exit_code = cli._cmd_stop(stop_wait_timeout=5.0)
        process.poll()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert exit_code == 0
    assert process.returncode == -15  # terminated by SIGTERM
    assert "stopped" in capsys.readouterr().out


def test_start_with_unwritable_home_fails_explicitly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import stat

    home = tmp_path / "orbit-home"
    home.mkdir()
    home.chmod(stat.S_IRUSR | stat.S_IXUSR)
    monkeypatch.setenv("ORBIT_HOME", str(home))
    try:
        exit_code = cli.main(["start"])
    finally:
        home.chmod(stat.S_IRWXU)

    assert exit_code == 1
    assert any("not writable" in record.message for record in caplog.records)


def test_pid_file_name_is_stable() -> None:
    assert cli.PID_FILE_NAME == "orbit.pid"
    assert cli._pid_file(OrbitPaths(home=Path("/tmp/h"), plugins_dir=Path("/tmp/h/plugins"))) == (
        Path("/tmp/h/orbit.pid")
    )


def test_cli_plugin_administration_is_the_pluginmanager_facade() -> None:
    """Since 02-06 the CLI exposes the minimal `plugins` validation group:
    list/activate/deactivate/diagnostics, delegating to the PluginManager
    facade (arch. 03 §8) — nothing beyond it (the definitive administration
    surfaces are the UI and the /api/core/plugins/* endpoints, phase 04)."""
    import argparse

    parser = cli._build_parser()
    commands = {
        action.dest: action
        for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
    }
    subparsers = next(iter(commands.values()))
    assert set(subparsers.choices) == {"start", "stop", "plugins"}
    plugins_parser = subparsers.choices["plugins"]
    plugins_commands = {
        action.dest: action
        for action in plugins_parser._actions
        if isinstance(action, argparse._SubParsersAction)
    }
    plugins_subparsers = next(iter(plugins_commands.values()))
    assert set(plugins_subparsers.choices) == {"list", "activate", "deactivate", "diagnostics"}
