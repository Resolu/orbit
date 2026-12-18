"""Unit tests for the LoggingSystem (prompt 01-05, arch. 03 §6).

Scenarios: JSON file handler + readable console handler, hierarchical logger
API, per-logger levels, size-based rotation, age-based retention purge
(journalisée), SEC-004 secret registration, and failure containment on a
read-only logs directory.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from orbit.core.logging.context import bind_context
from orbit.core.logging.system import (
    LOG_FILE_NAME,
    LoggingSystem,
    LoggingSystemError,
)
from orbit.core.paths import OrbitPaths

LEVEL = "debug"  # file handler captures everything for the assertions


@pytest.fixture
def paths(tmp_path: Path) -> OrbitPaths:
    home = tmp_path / "orbit-home"
    home.mkdir()
    plugins_dir = home / "plugins"
    plugins_dir.mkdir()
    return OrbitPaths(home=home, plugins_dir=plugins_dir)


@pytest.fixture
def logging_system(
    paths: OrbitPaths,
) -> Iterator[Callable[..., LoggingSystem]]:
    created: list[LoggingSystem] = []

    def _make(**kwargs: object) -> LoggingSystem:
        system = LoggingSystem(paths, level=LEVEL, **kwargs)  # type: ignore[arg-type]
        created.append(system)
        return system

    yield _make

    # Stop synchronously: handlers must never leak between tests.
    for system in created:
        for handler in list(system._root_logger.handlers):
            system._root_logger.removeHandler(handler)
            handler.close()
        system._handlers.clear()
        system._file_handler = None


def _read_json_lines(log_file: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in log_file.read_text().splitlines() if line.strip()]


class TestStartStop:
    async def test_start_writes_json_log_file(
        self, logging_system: Callable[..., LoggingSystem], paths: OrbitPaths
    ) -> None:
        system = logging_system()
        await system.start()
        logging.getLogger("orbit.core.test").info("hello file")
        await system.stop()
        entries = _read_json_lines(system.log_file)
        assert entries
        assert all(isinstance(entry, dict) for entry in entries)
        assert any(entry["message"] == "hello file" for entry in entries)

    async def test_start_journals_its_own_start(
        self, logging_system: Callable[..., LoggingSystem]
    ) -> None:
        system = logging_system()
        await system.start()
        await system.stop()
        entries = _read_json_lines(system.log_file)
        assert any("Logging system started" in str(entry["message"]) for entry in entries)

    async def test_console_handler_is_attached(
        self, logging_system: Callable[..., LoggingSystem]
    ) -> None:
        system = logging_system()
        await system.start()
        assert any(isinstance(h, logging.StreamHandler) for h in system._handlers)
        await system.stop()

    async def test_no_console_handler_when_disabled(
        self, logging_system: Callable[..., LoggingSystem]
    ) -> None:
        system = logging_system(console=False)
        await system.start()
        assert len(system._handlers) == 1
        await system.stop()

    async def test_double_start_is_refused(
        self, logging_system: Callable[..., LoggingSystem]
    ) -> None:
        system = logging_system()
        await system.start()
        with pytest.raises(LoggingSystemError, match="already started"):
            await system.start()
        await system.stop()

    async def test_stop_is_idempotent(self, logging_system: Callable[..., LoggingSystem]) -> None:
        system = logging_system()
        await system.start()
        await system.stop()
        await system.stop()  # never-started / already-stopped: no error

    async def test_unwritable_logs_dir_is_an_explicit_error(self, tmp_path: Path) -> None:
        home = tmp_path / "orbit-home"
        home.mkdir()
        (home / "logs").write_text("not a directory")
        paths = OrbitPaths(home=home, plugins_dir=home / "plugins")
        system = LoggingSystem(paths)
        with pytest.raises(LoggingSystemError, match="logs directory"):
            await system.start()


class TestHierarchicalLoggers:
    async def test_core_and_plugin_loggers(
        self, logging_system: Callable[..., LoggingSystem]
    ) -> None:
        system = logging_system()
        await system.start()
        system.core_logger("http").info("from core")
        system.plugin_logger("github-connector").info("from plugin")
        await system.stop()
        entries = _read_json_lines(system.log_file)
        assert any(entry["logger"] == "orbit.core.http" for entry in entries)
        assert any(entry["logger"] == "orbit.plugins.github-connector" for entry in entries)

    def test_logger_outside_orbit_namespaces_is_refused(
        self, logging_system: Callable[..., LoggingSystem]
    ) -> None:
        system = logging_system()
        with pytest.raises(LoggingSystemError, match="namespaces"):
            system.get_logger("myapp.component")

    def test_invalid_plugin_logger_id_is_refused(
        self, logging_system: Callable[..., LoggingSystem]
    ) -> None:
        system = logging_system()
        with pytest.raises(LoggingSystemError, match="plugin id"):
            system.plugin_logger("Not_Valid")

    async def test_per_logger_levels(self, logging_system: Callable[..., LoggingSystem]) -> None:
        system = logging_system()
        await system.start()
        system.set_level("orbit.core.noisy", "error")
        logging.getLogger("orbit.core.noisy").info("hidden")
        logging.getLogger("orbit.core.noisy").error("shown")
        await system.stop()
        entries = _read_json_lines(system.log_file)
        assert not any(entry["message"] == "hidden" for entry in entries)
        assert any(entry["message"] == "shown" for entry in entries)

    def test_unknown_level_is_refused(self, tmp_path: Path) -> None:
        paths = OrbitPaths(home=tmp_path, plugins_dir=tmp_path / "plugins")
        with pytest.raises(LoggingSystemError, match="level"):
            LoggingSystem(paths, level="verbose")

    def test_invalid_retention_is_refused(self, tmp_path: Path) -> None:
        paths = OrbitPaths(home=tmp_path, plugins_dir=tmp_path / "plugins")
        with pytest.raises(LoggingSystemError, match="retention_days"):
            LoggingSystem(paths, retention_days=0)


class TestCorrelationInRecords:
    async def test_scope_fields_landed_in_the_file(
        self, logging_system: Callable[..., LoggingSystem]
    ) -> None:
        system = logging_system()
        await system.start()
        with bind_context(request_id="req_01H", plugin_id="github-connector"):
            logging.getLogger("orbit.core.test").info("correlated entry")
        await system.stop()
        entries = _read_json_lines(system.log_file)
        entry = next(e for e in entries if e["message"] == "correlated entry")
        assert entry["request_id"] == "req_01H"
        assert entry["plugin_id"] == "github-connector"
        assert entry["invocation_id"] is None
        assert entry["event_id"] is None


class TestRotationAndRetention:
    async def test_size_rotation_creates_backups(
        self, logging_system: Callable[..., LoggingSystem], paths: OrbitPaths
    ) -> None:
        system = logging_system(max_bytes=400, backup_count=3)
        await system.start()
        for index in range(50):
            logging.getLogger("orbit.core.test").info("filler entry number %03d", index)
        await system.stop()
        backups = sorted(paths.home.glob("logs/orbit.log.*"))
        assert backups, "rotation must create rotated backups"
        assert system.log_file.exists()

    async def test_retention_purge_removes_expired_files(
        self, logging_system: Callable[..., LoggingSystem], paths: OrbitPaths
    ) -> None:
        system = logging_system(retention_days=14)
        await system.start()
        logging.getLogger("orbit.core.test").info("before rotation")
        await system.stop()
        # Simulate an expired rotated file.
        expired = paths.home / "logs" / f"{LOG_FILE_NAME}.1"
        expired.write_text("{}\n")
        old = time.time() - 15 * 86_400
        os.utime(expired, (old, old))
        fresh = paths.home / "logs" / f"{LOG_FILE_NAME}.2"
        fresh.write_text("{}\n")
        removed = system.purge_expired()
        assert removed == 1
        assert not expired.exists()
        assert fresh.exists()

    async def test_active_file_is_never_purged(
        self, logging_system: Callable[..., LoggingSystem]
    ) -> None:
        system = logging_system(retention_days=1)
        await system.start()
        logging.getLogger("orbit.core.test").info("active stays")
        # Age the active file artificially: the purge must still skip it.
        old = time.time() - 30 * 86_400
        os.utime(system.log_file, (old, old))
        assert system.purge_expired() == 0
        assert system.log_file.exists()
        await system.stop()


class TestSecretRegistration:
    async def test_registered_secret_never_reaches_the_file(
        self, logging_system: Callable[..., LoggingSystem]
    ) -> None:
        system = logging_system()
        await system.start()
        system.register_secret("sk-live-topsecret")
        logging.getLogger("orbit.core.test").info("auth with sk-live-topsecret failed")
        await system.stop()
        text = system.log_file.read_text()
        assert "sk-live-topsecret" not in text
        assert "[REDACTED]" in text
