"""Unit tests for the configuration file watcher (prompt 01-04).

Scenarios: change detection with anti-rebounce (a partially written file
triggers exactly one callback once stable), deletion treated as a change, and
no spurious fire at start.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from orbit.core.config.watch import ConfigFileWatcher

POLL = 0.05
DEBOUNCE = 0.15


@pytest.fixture
def config_file(tmp_path: Path) -> Path:
    path = tmp_path / "orbit.toml"
    path.write_text("[server]\nport = 8420\n", encoding="utf-8")
    return path


async def _settle(seconds: float) -> None:
    await asyncio.sleep(seconds)


async def test_no_spurious_fire_without_change(config_file: Path) -> None:
    fired: list[None] = []
    watcher = ConfigFileWatcher(
        config_file,
        lambda: fired.append(None),
        poll_interval_seconds=POLL,
        debounce_seconds=DEBOUNCE,
    )
    await watcher.start()
    await _settle(POLL * 6)
    await watcher.stop()
    assert fired == []


async def test_stable_change_fires_once(config_file: Path) -> None:
    fired: list[None] = []
    watcher = ConfigFileWatcher(
        config_file,
        lambda: fired.append(None),
        poll_interval_seconds=POLL,
        debounce_seconds=DEBOUNCE,
    )
    await watcher.start()
    config_file.write_text("[server]\nport = 9000\n", encoding="utf-8")
    await _settle(POLL * 8)
    await watcher.stop()
    assert len(fired) == 1


async def test_partial_writes_are_debounced_into_one_fire(config_file: Path) -> None:
    """Anti-rebounce: successive writes inside the stability window fire once."""
    fired: list[None] = []
    watcher = ConfigFileWatcher(
        config_file,
        lambda: fired.append(None),
        poll_interval_seconds=POLL,
        debounce_seconds=DEBOUNCE,
    )
    await watcher.start()
    # Simulate an editor writing the file in several steps.
    config_file.write_text("[server]\n", encoding="utf-8")
    await _settle(POLL / 2)
    config_file.write_text("[server]\nport = =\n", encoding="utf-8")
    await _settle(POLL / 2)
    config_file.write_text("[server]\nport = 9001\n", encoding="utf-8")
    await _settle(POLL * 8)
    await watcher.stop()
    assert len(fired) == 1


async def test_deletion_is_treated_as_a_change(config_file: Path) -> None:
    fired: list[None] = []
    watcher = ConfigFileWatcher(
        config_file,
        lambda: fired.append(None),
        poll_interval_seconds=POLL,
        debounce_seconds=DEBOUNCE,
    )
    await watcher.start()
    config_file.unlink()
    await _settle(POLL * 8)
    await watcher.stop()
    assert len(fired) == 1


async def test_stop_cancels_polling(config_file: Path) -> None:
    fired: list[None] = []
    watcher = ConfigFileWatcher(
        config_file,
        lambda: fired.append(None),
        poll_interval_seconds=POLL,
        debounce_seconds=DEBOUNCE,
    )
    await watcher.start()
    await watcher.stop()
    assert not watcher.running
    config_file.write_text("[server]\nport = 9002\n", encoding="utf-8")
    await _settle(POLL * 6)
    assert fired == []


async def test_invalid_construction_parameters(config_file: Path) -> None:
    with pytest.raises(ValueError, match="poll_interval"):
        ConfigFileWatcher(config_file, lambda: None, poll_interval_seconds=0)
    with pytest.raises(ValueError, match="debounce"):
        ConfigFileWatcher(config_file, lambda: None, debounce_seconds=-1)
