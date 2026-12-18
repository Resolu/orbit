"""Integration tests for the LifecycleManager on real components (prompt
02-04 §8): a real ``orbit.db``, a real EventBus and PluginLoader, fake
plugins in a temporary plugins directory.

Scenarios: the complete install → activate → stop → deactivate cycle with
state publication and persistence, the durability of ``Disabled`` across an
Orbit restart (LC-007), the timeouts configured through the ConfigurationManager
mechanism of prompt 01-04 (per-plugin reserved override keys), and the
core-shutdown wait for an in-flight transition.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import LIFECYCLE_LOG_ENV, register_lifecycle_plugin
from orbit.core.config.manager import ConfigurationManager
from orbit.core.paths import resolve_orbit_paths
from orbit.core.plugins.lifecycle.manager import LifecycleTransitionFailed
from orbit.core.plugins.registry.states import PluginState

pytestmark = pytest.mark.integration


async def _wait_for(predicate: Callable[[], bool], timeout: float = 3.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() > deadline:
            msg = "condition not reached in time"
            raise AssertionError(msg)
        await asyncio.sleep(0.01)


def _read_log(path: Path) -> list[str]:
    if not path.exists():
        return []
    return [json.loads(line)["event"] for line in path.read_text().splitlines() if line.strip()]


@pytest.fixture
def orbit_home_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "orbit-home"
    monkeypatch.setenv("ORBIT_HOME", str(home))
    monkeypatch.delenv(LIFECYCLE_LOG_ENV, raising=False)
    return home


class TestFullCycleOnRealComponents:
    async def test_install_activate_stop_deactivate(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        orbit_home_env: Path,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        stack = await lifecycle_stack_factory(home=orbit_home_env)
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        manager = stack.manager

        # activate: Installed → Load → Initialize → Start → Active
        handle = manager.request_transition("demo-plugin", PluginState.ACTIVE)
        assert await handle.result() is PluginState.ACTIVE
        record = stack.registry.get("demo-plugin")
        assert record.state is PluginState.ACTIVE
        assert record.state_changed_at is not None

        # pause/resume round trip
        await manager.request_transition("demo-plugin", PluginState.PAUSED).result()
        assert stack.registry.get("demo-plugin").state is PluginState.PAUSED
        await manager.request_transition("demo-plugin", PluginState.ACTIVE).result()

        # stop: back to the chargeable Installed state
        await manager.request_transition("demo-plugin", PluginState.INSTALLED).result()
        assert stack.registry.get("demo-plugin").state is PluginState.INSTALLED

        # deactivate: Stop + Unload + the durable Disabled state (LC-007)
        await manager.request_transition("demo-plugin", PluginState.DISABLED).result()
        assert stack.registry.get("demo-plugin").state is PluginState.DISABLED

        # activate again from Disabled (a deactivation is reversible)
        await manager.request_transition("demo-plugin", PluginState.ACTIVE).result()
        assert stack.registry.get("demo-plugin").state is PluginState.ACTIVE

    async def test_state_events_are_published_on_the_real_bus(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        orbit_home_env: Path,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        stack = await lifecycle_stack_factory(home=orbit_home_env)
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        events: list[Any] = []
        stack.bus.subscribe(
            "plugin.*.state.changed", lambda event: events.append(event), consumer="test"
        )
        await stack.manager.request_transition("demo-plugin", PluginState.ACTIVE).result()
        await _wait_for(lambda: len(events) >= 3)
        assert [(event.data["old_state"], event.data["new_state"]) for event in events[:3]] == [
            ("installed", "loading"),
            ("loading", "starting"),
            ("starting", "active"),
        ]


class TestDisabledSurvivesRestart:
    async def test_deactivated_plugin_stays_disabled_after_restart(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        orbit_home_env: Path,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        first = await lifecycle_stack_factory(home=orbit_home_env)
        folder = make_lifecycle_plugin(first.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(first, folder, "demo-plugin")
        await first.manager.request_transition("demo-plugin", PluginState.ACTIVE).result()
        await first.manager.request_transition("demo-plugin", PluginState.DISABLED).result()
        assert first.registry.get("demo-plugin").state is PluginState.DISABLED
        await first.aclose()

        # Orbit restarts (same home, same orbit.db, same plugins/ folder):
        # the durable Disabled decision is kept — no automatic restart.
        second = await lifecycle_stack_factory(home=orbit_home_env)
        record = second.registry.get("demo-plugin")
        assert record.state is PluginState.DISABLED
        assert second.loader.loaded_ids() == ()
        # And the administrator can still activate it.
        await second.manager.request_transition("demo-plugin", PluginState.ACTIVE).result()
        assert second.registry.get("demo-plugin").state is PluginState.ACTIVE


class TestConfiguredTimeouts:
    async def test_per_plugin_timeout_from_the_configuration(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        orbit_home_env: Path,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        """Timeouts resolved through the 01-04 mechanism: the Core-reserved
        override key ``[plugins.overrides.slow-init] initialize_timeout_seconds``."""
        entry = make_lifecycle_entry_source(
            init="import time\ntime.sleep(1.0)\n_record('initialize')", sync=True
        )
        folder = make_lifecycle_plugin(orbit_home_env / "plugins", "slow-init", entry=entry)
        configuration = ConfigurationManager(
            resolve_orbit_paths(),
            overrides={
                "plugins": {"overrides": {"slow-init": {"initialize_timeout_seconds": 0.2}}}
            },
        )
        configuration.load()
        await configuration.start()
        try:
            stack = await lifecycle_stack_factory(home=orbit_home_env, configuration=configuration)
            register_lifecycle_plugin(stack, folder, "slow-init")
            with pytest.raises(LifecycleTransitionFailed) as excinfo:
                await stack.manager.request_transition("slow-init", PluginState.ACTIVE).result()
            cause = excinfo.value.failure_cause
            assert cause.details["kind"] == "timeout"
            assert "timed out" in cause.message
            assert stack.registry.get("slow-init").state is PluginState.FAILED
        finally:
            await configuration.stop()

    async def test_global_stop_timeout_from_the_configuration(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        orbit_home_env: Path,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        """The global ``[plugins] stop_timeout_seconds`` drives the graceful
        stop timeout (reference default 20 s, arch. 06 §4)."""
        entry = make_lifecycle_entry_source(stop="import time\ntime.sleep(1.0)", sync=True)
        folder = make_lifecycle_plugin(orbit_home_env / "plugins", "slow-stop", entry=entry)
        configuration = ConfigurationManager(
            resolve_orbit_paths(), overrides={"plugins": {"stop_timeout_seconds": 0.2}}
        )
        configuration.load()
        await configuration.start()
        try:
            stack = await lifecycle_stack_factory(home=orbit_home_env, configuration=configuration)
            register_lifecycle_plugin(stack, folder, "slow-stop")
            await stack.manager.request_transition("slow-stop", PluginState.ACTIVE).result()
            await stack.manager.request_transition("slow-stop", PluginState.INSTALLED).result()
            record = stack.registry.get("slow-stop")
            assert record.state is PluginState.FAILED
            assert "timed out" in (record.error_cause.message if record.error_cause else "")
        finally:
            await configuration.stop()


class TestCoreShutdownDuringTransition:
    async def test_shutdown_waits_for_an_in_flight_activation(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        orbit_home_env: Path,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        entry = make_lifecycle_entry_source(start="await asyncio.sleep(0.3)")
        folder = make_lifecycle_plugin(orbit_home_env / "plugins", "demo-plugin", entry=entry)
        stack = await lifecycle_stack_factory(home=orbit_home_env)
        register_lifecycle_plugin(stack, folder, "demo-plugin")

        handle = stack.manager.request_transition("demo-plugin", PluginState.ACTIVE)
        # The stack teardown itself calls manager.stop(): assert it waits for
        # the in-flight transition instead of stopping behind the registry.
        await stack.manager.stop()
        assert handle.done
        assert stack.registry.get("demo-plugin").state is PluginState.ACTIVE
        # Idempotent: the rest of the teardown closes the remaining services.
        await stack.aclose()
