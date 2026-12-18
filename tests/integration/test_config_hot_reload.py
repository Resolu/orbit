"""Integration tests: configuration hot reload wired to the event bus
(prompt 01-04, arch. 15 §2.3).

Scenarios (prompt §8): a valid hot change updates the active configuration,
publishes ``core.config.changed`` (payload verified) and calls the
subscribers; an invalid hot change keeps the previous configuration active,
publishes ``core.config.invalid``, does not crash and never rewrites the file.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest

from orbit.core.config.manager import ConfigurationManager
from orbit.core.config.schema import OrbitConfig
from orbit.core.events.bus import EventBus
from orbit.core.paths import OrbitPaths


@pytest.fixture
def paths(tmp_path: Path) -> OrbitPaths:
    return OrbitPaths(home=tmp_path / "orbit-home", plugins_dir=tmp_path / "orbit-home" / "plugins")


def write_config(paths: OrbitPaths, content: str) -> Path:
    config_dir = paths.home / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / "orbit.toml"
    path.write_text(content, encoding="utf-8")
    return path


async def make_running_manager(
    paths: OrbitPaths,
) -> tuple[ConfigurationManager, EventBus]:
    bus = EventBus()
    await bus.start()
    manager = ConfigurationManager(
        paths,
        event_bus=bus,
        poll_interval_seconds=0.05,
        debounce_seconds=0.1,
    )
    manager.load()
    await manager.start()
    return manager, bus


async def wait_for(predicate: Callable[[], bool], timeout: float = 3.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            pytest.fail("condition not met within timeout")
        await asyncio.sleep(0.02)


async def test_valid_hot_change_updates_config_and_publishes(paths: OrbitPaths) -> None:
    write_config(paths, "[server]\nport = 9000\n")
    manager, bus = await make_running_manager(paths)
    try:
        received: list[object] = []
        done = asyncio.Event()

        async def handler(event: object) -> None:
            received.append(event)
            done.set()

        bus.subscribe("core.config.changed", handler, consumer="core.test")
        subscriber_calls: list[OrbitConfig] = []
        manager.subscribe("server", subscriber_calls.append)

        write_config(paths, "[server]\nport = 9001\n")
        await wait_for(lambda: manager.get_global().server.port == 9001)
        await asyncio.wait_for(done.wait(), timeout=2.0)

        event = received[0]
        assert event.data["changed_keys"] == ["server.port"]  # type: ignore[attr-defined]
        changes = event.data["changes"]  # type: ignore[attr-defined]
        assert changes == [{"path": "server.port", "old": 9000, "new": 9001}]
        assert event.meta.producer == "core.configuration_manager"  # type: ignore[attr-defined]
        assert subscriber_calls and subscriber_calls[-1].server.port == 9001
    finally:
        await manager.stop()
        await bus.stop()


async def test_invalid_hot_change_keeps_previous_config_and_notifies(
    paths: OrbitPaths,
) -> None:
    write_config(paths, "[server]\nport = 9000\n")
    manager, bus = await make_running_manager(paths)
    try:
        received: list[object] = []
        done = asyncio.Event()

        async def handler(event: object) -> None:
            received.append(event)
            done.set()

        bus.subscribe("core.config.invalid", handler, consumer="core.test")
        subscriber_calls: list[OrbitConfig] = []
        manager.subscribe("global", subscriber_calls.append)

        config_file = write_config(paths, "[server]\nport = = broken\n")
        content_before = config_file.read_text(encoding="utf-8")

        await asyncio.wait_for(done.wait(), timeout=3.0)

        # CFG-002: previous configuration still active, no crash.
        assert manager.get_global().server.port == 9000
        event = received[0]
        assert event.data["source"] == "orbit.toml"  # type: ignore[attr-defined]
        assert any("toml-syntax" in v for v in event.data["violations"])  # type: ignore[attr-defined]
        # The Core never rewrites the file; the invalid content is untouched.
        assert config_file.read_text(encoding="utf-8") == content_before
        # Subscribers are not called for an invalid change.
        assert subscriber_calls == []
    finally:
        await manager.stop()
        await bus.stop()


async def test_invalid_hot_change_recovers_on_next_valid_change(
    paths: OrbitPaths,
) -> None:
    write_config(paths, "[server]\nport = 9000\n")
    manager, bus = await make_running_manager(paths)
    try:
        # Invalid change: previous configuration stays active (CFG-002).
        write_config(paths, "[server]\nport = 9001\nbad_field = true\n")
        await asyncio.sleep(0.5)
        assert manager.get_global().server.port == 9000

        # A later valid change is picked up normally.
        write_config(paths, "[server]\nport = 9002\n")
        await wait_for(lambda: manager.get_global().server.port == 9002)
    finally:
        await manager.stop()
        await bus.stop()


async def test_successive_changes_publish_one_event_each(paths: OrbitPaths) -> None:
    write_config(paths, "[server]\nport = 9000\n")
    manager, bus = await make_running_manager(paths)
    try:
        received: list[object] = []
        first = asyncio.Event()
        second = asyncio.Event()

        async def handler(_event: object) -> None:
            received.append(_event)
            if len(received) == 1:
                first.set()
            else:
                second.set()

        bus.subscribe("core.config.changed", handler, consumer="core.test")

        write_config(paths, "[server]\nport = 9001\n")
        await asyncio.wait_for(first.wait(), timeout=3.0)
        assert manager.get_global().server.port == 9001

        write_config(paths, "[server]\nport = 9003\n")
        await asyncio.wait_for(second.wait(), timeout=3.0)
        assert manager.get_global().server.port == 9003
        assert len(received) == 2
    finally:
        await manager.stop()
        await bus.stop()
