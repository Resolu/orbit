"""Unit tests for the LifecycleManager (prompt 02-04 §8).

Scenarios on a wired stack (real EventBus, PluginRegistry on a temporary
``orbit.db``, PluginLoader on a temporary plugins directory) with fake
plugins whose hooks are instrumented (JSON-lines log):

- full cycle, hook order, plugin.started/stopped publication;
- deactivate → durable ``Disabled``; activate from ``Disabled``;
- Initialize timeout → ``Failed``, partial registrations undone, no
  half-exposed state, late registration refused cleanly;
- ``on_start`` exception → compensation, never half-active;
- LC-006: registrations withdrawn **before** ``on_stop``;
- concurrent transitions rejected (LC-001, documented policy);
- LC-004: every state change published (payload checked) and persisted;
- stop timeout → forced stop, incident journalised, ``graceful: false``;
- pause/resume cycle and pause timeout;
- failure cases: activation of an ``InstalledInvalid`` plugin refused,
  unknown transition refused, ``Failed`` reset and force-disable;
- Core shutdown waits for the in-flight transition.
"""

from __future__ import annotations

import asyncio
import json
import textwrap
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import LIFECYCLE_LOG_ENV, LifecycleStack, register_lifecycle_plugin
from orbit.core.plugins.lifecycle.manager import (
    IllegalTransitionError,
    IllegalTransitionRefused,
    LifecycleTransitionFailed,
    PluginLifecycleContext,
    PluginUnloadedError,
    TransitionHandle,
    TransitionInProgressError,
    TransitionRefusedWhileStopping,
)
from orbit.core.plugins.lifecycle.registrations import ActivationLedger
from orbit.core.plugins.lifecycle.timeouts import LifecycleTimeouts, TimeoutPolicy
from orbit.core.plugins.registry.registry import LIFECYCLE_AUTHORITY
from orbit.core.plugins.registry.states import PluginState

pytestmark = pytest.mark.unit


async def _wait_for(predicate: Callable[[], bool], timeout: float = 3.0) -> None:
    """Poll an eventually-true condition (event-bus delivery is async)."""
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


async def _result(handle: TransitionHandle) -> PluginState:
    return await handle.result()


# --- Fixtures ------------------------------------------------------------------


@pytest.fixture
async def stack(
    lifecycle_stack_factory: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[LifecycleStack]:
    monkeypatch.delenv(LIFECYCLE_LOG_ENV, raising=False)
    return await lifecycle_stack_factory()


@pytest.fixture
def lifecycle_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The JSON-lines log the fake hooks append to."""
    path = tmp_path / "lifecycle-log.jsonl"
    monkeypatch.setenv(LIFECYCLE_LOG_ENV, str(path))
    return path


def _registering_init(key: str, *, late: str = "") -> str:
    """An ``on_initialize`` body registering ``key`` (undo recorded), with an
    optional ``late`` snippet run afterwards."""
    return (
        f'_record("initialize")\n'
        f'ctx.register("{key}", lambda: _record("undo:{key}"))\n'
        f'_record("registered:{key}")\n'
        f"{late}"
    )


# --- Full cycle ------------------------------------------------------------------


class TestFullCycle:
    async def test_activate_then_stop(
        self,
        stack: LifecycleStack,
        lifecycle_log: Path,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")

        handle = stack.manager.request_transition("demo-plugin", PluginState.ACTIVE)
        assert await handle.result() is PluginState.ACTIVE
        assert stack.registry.get("demo-plugin").state is PluginState.ACTIVE
        assert stack.loader.loaded_ids() == ("demo-plugin",)

        stop_handle = stack.manager.request_transition("demo-plugin", PluginState.INSTALLED)
        assert await stop_handle.result() is PluginState.INSTALLED
        assert stack.registry.get("demo-plugin").state is PluginState.INSTALLED
        assert stack.loader.loaded_ids() == ()  # unloaded after the stop

        # Hooks ran in the documented order (Load → Initialize → Start, then
        # Stop; the Unload step calls no hook).
        assert _read_log(lifecycle_log) == ["initialize", "start", "stop"]

    async def test_plugin_started_and_stopped_events(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        started: list[Any] = []
        stack.bus.subscribe(
            "plugin.*.started", lambda event: started.append(event), consumer="test"
        )
        stopped: list[Any] = []
        stack.bus.subscribe(
            "plugin.*.stopped", lambda event: stopped.append(event), consumer="test"
        )
        await _result(stack.manager.request_transition("demo-plugin", PluginState.ACTIVE))
        await _wait_for(lambda: len(started) == 1)
        assert started[0].data == {"plugin_id": "demo-plugin"}
        assert started[0].meta.producer == "lifecycle-manager"

        await _result(stack.manager.request_transition("demo-plugin", PluginState.INSTALLED))
        await _wait_for(lambda: len(stopped) == 1)
        assert stopped[0].data == {"plugin_id": "demo-plugin", "graceful": True}

    async def test_deactivate_is_durable_disabled(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        await _result(stack.manager.request_transition("demo-plugin", PluginState.ACTIVE))
        await _result(stack.manager.request_transition("demo-plugin", PluginState.DISABLED))
        record = stack.registry.get("demo-plugin")
        assert record.state is PluginState.DISABLED  # durable administration decision
        assert stack.loader.loaded_ids() == ()

    async def test_activate_from_disabled(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        stack.registry.apply_state_change(
            "demo-plugin", PluginState.DISABLED, authority=LIFECYCLE_AUTHORITY
        )
        await _result(stack.manager.request_transition("demo-plugin", PluginState.ACTIVE))
        assert stack.registry.get("demo-plugin").state is PluginState.ACTIVE

    async def test_disable_an_installed_plugin_without_loading(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        await _result(stack.manager.request_transition("demo-plugin", PluginState.DISABLED))
        assert stack.registry.get("demo-plugin").state is PluginState.DISABLED
        assert stack.loader.loaded_ids() == ()  # never loaded

    async def test_pause_resume_cycle(
        self,
        stack: LifecycleStack,
        lifecycle_log: Path,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        await _result(stack.manager.request_transition("demo-plugin", PluginState.ACTIVE))

        await _result(stack.manager.request_transition("demo-plugin", PluginState.PAUSED))
        assert stack.registry.get("demo-plugin").state is PluginState.PAUSED
        assert stack.loader.loaded_ids() == ("demo-plugin",)  # resources kept

        await _result(stack.manager.request_transition("demo-plugin", PluginState.ACTIVE))
        assert stack.registry.get("demo-plugin").state is PluginState.ACTIVE
        assert _read_log(lifecycle_log) == ["initialize", "start", "pause", "resume"]


# --- LC-004: publication + persistence of every state change ---------------------


class TestStatePublicationAndPersistence:
    async def test_every_transition_is_published_and_persisted(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        events: list[Any] = []
        stack.bus.subscribe(
            "plugin.*.state.changed", lambda event: events.append(event), consumer="test"
        )

        await _result(stack.manager.request_transition("demo-plugin", PluginState.ACTIVE))
        await _result(stack.manager.request_transition("demo-plugin", PluginState.INSTALLED))
        await _wait_for(lambda: len(events) >= 6)

        sequence = [(event.data["old_state"], event.data["new_state"]) for event in events]
        assert sequence == [
            ("installed", "loading"),
            ("loading", "starting"),
            ("starting", "active"),
            ("active", "stopping"),
            ("stopping", "unloading"),
            ("unloading", "installed"),
        ]
        for event in events:
            assert event.data["plugin_id"] == "demo-plugin"
            assert event.data["cause"] is None
        # Persisted side (LC-004): the registry holds the final state.
        assert stack.registry.get("demo-plugin").state is PluginState.INSTALLED

    async def test_failure_events_carry_the_cause(
        self,
        stack: LifecycleStack,
        lifecycle_log: Path,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        folder = make_lifecycle_plugin(
            stack.plugins_dir,
            "boom-plugin",
            entry=make_lifecycle_entry_source(start='raise ValueError("boom")'),
        )
        register_lifecycle_plugin(stack, folder, "boom-plugin")
        events: list[Any] = []
        stack.bus.subscribe(
            "plugin.*.state.changed", lambda event: events.append(event), consumer="test"
        )
        with pytest.raises(LifecycleTransitionFailed):
            await _result(stack.manager.request_transition("boom-plugin", PluginState.ACTIVE))
        await _wait_for(lambda: len(events) >= 3)
        failed_event = events[-1]
        assert failed_event.data["new_state"] == "failed"
        assert "ValueError" in failed_event.data["cause"]
        assert stack.registry.get("boom-plugin").error_cause is not None


# --- Timeout of Initialize: compensation of the partial registrations ------------


class TestInitializeTimeout:
    async def test_timeout_fails_compensates_and_late_registration_is_refused(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        lifecycle_log: Path,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        late_snippet = """
        import time
        time.sleep(0.4)
        try:
            ctx.register("late.key", lambda: None)
            _record("late-registered")
        except Exception as error:
            _record("late-refused:" + type(error).__name__)
        """
        # Sync hooks: the blocking sleep runs off the loop (asyncio.to_thread)
        # and the timeout can actually fire while the thread keeps running.
        policy = TimeoutPolicy(defaults=LifecycleTimeouts(initialize=0.1, start=0.5, stop=0.5))
        stack = await lifecycle_stack_factory(timeout_policy=policy)
        folder = make_lifecycle_plugin(
            stack.plugins_dir,
            "slow-init",
            entry=make_lifecycle_entry_source(
                init=_registering_init(
                    "partial.cap", late=textwrap.dedent(late_snippet).strip("\n")
                ),
                sync=True,
            ),
        )
        register_lifecycle_plugin(stack, folder, "slow-init")

        with pytest.raises(LifecycleTransitionFailed) as excinfo:
            await _result(stack.manager.request_transition("slow-init", PluginState.ACTIVE))
        cause = excinfo.value.failure_cause
        assert cause.details["kind"] == "timeout", cause.message
        assert "timed out" in cause.message

        # Stable Failed state, never a transient (LC-003).
        record = stack.registry.get("slow-init")
        assert record.state is PluginState.FAILED
        assert record.error_cause is not None

        # Core compensation: the partial registration was undone, the code
        # unloaded — nothing is half-exposed (arch. 06 §6).
        assert stack.loader.loaded_ids() == ()
        events = _read_log(lifecycle_log)
        assert "registered:partial.cap" in events
        assert "undo:partial.cap" in events

        # The late registration of the still-running hook failed cleanly:
        # wait for the hook thread to wake up (t ≈ 0.4 s > timeout 0.1 s).
        await _wait_for(
            lambda: any(
                event.startswith("late-refused:") or event == "late-registered"
                for event in _read_log(lifecycle_log)
            )
        )
        events = _read_log(lifecycle_log)
        late_index = next(
            index for index, event in enumerate(events) if event.startswith("late-refused:")
        )
        assert events.index("undo:partial.cap") < late_index

        # The context is invalidated at compensation time, so the late
        # thread hits PluginUnloadedError first (the closed ledger would
        # raise LedgerClosedError only for an on_stop hook thread, whose
        # context is still valid while the ledger closes first).
        assert any(event == "late-refused:PluginUnloadedError" for event in events), events
        assert "late-registered" not in events


# --- Exception in on_start: compensation, never half-active ----------------------


class TestOnStartFailure:
    async def test_exception_compensates_registrations_and_unloads(
        self,
        stack: LifecycleStack,
        lifecycle_log: Path,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        entry = make_lifecycle_entry_source(
            init=_registering_init("cap.x"), start='raise ValueError("start failed")'
        )
        folder = make_lifecycle_plugin(stack.plugins_dir, "boom-plugin", entry=entry)
        register_lifecycle_plugin(stack, folder, "boom-plugin")

        with pytest.raises(LifecycleTransitionFailed) as excinfo:
            await _result(stack.manager.request_transition("boom-plugin", PluginState.ACTIVE))
        assert excinfo.value.failure_cause.details["kind"] == "hook-exception"
        assert "ValueError" in excinfo.value.failure_cause.message

        record = stack.registry.get("boom-plugin")
        assert record.state is PluginState.FAILED
        # The plugin was never active: the registration is undone, code gone.
        assert stack.loader.loaded_ids() == ()
        events = _read_log(lifecycle_log)
        assert "undo:cap.x" in events
        # The start hook never completed: it recorded nothing.
        assert "start" not in events


# --- LC-006: registrations withdrawn before on_stop ------------------------------


class TestCapabilitiesWithdrawnBeforeOnStop:
    async def test_on_stop_sees_no_registration(
        self,
        stack: LifecycleStack,
        lifecycle_log: Path,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        entry = make_lifecycle_entry_source(
            init=_registering_init("cap.y"),
            stop=(
                'visible = ",".join(ctx.registrations()) or "none"\n'
                '_record("stop-visible:" + visible)\n'
                '_record("stop")'
            ),
        )
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin", entry=entry)
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        await _result(stack.manager.request_transition("demo-plugin", PluginState.ACTIVE))

        # While active, the registration is visible (the hook recorded it).
        assert _read_log(lifecycle_log) == [
            "initialize",
            "registered:cap.y",
            "start",
        ]

        await _result(stack.manager.request_transition("demo-plugin", PluginState.INSTALLED))
        events = _read_log(lifecycle_log)
        # LC-006 evidence: the undo ran BEFORE on_stop, which sees nothing.
        assert events.index("undo:cap.y") < events.index("stop-visible:none")
        assert events[-1] == "stop"

    async def test_register_during_on_stop_is_refused(
        self,
        stack: LifecycleStack,
        lifecycle_log: Path,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        entry = make_lifecycle_entry_source(
            init=_registering_init("cap.z"),
            stop="""
            try:
                ctx.register("late.stop", lambda: None)
                _record("late-stop-registered")
            except Exception as error:
                _record("late-stop-refused:" + type(error).__name__)
            """,
        )
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin", entry=entry)
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        await _result(stack.manager.request_transition("demo-plugin", PluginState.ACTIVE))
        await _result(stack.manager.request_transition("demo-plugin", PluginState.INSTALLED))
        # The ledger was closed by the LC-006 withdrawal before on_stop.
        assert any(event.startswith("late-stop-refused:") for event in _read_log(lifecycle_log))


# --- LC-001: concurrent transitions ----------------------------------------------


class TestConcurrentTransitions:
    async def test_second_concurrent_activate_is_rejected(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        entry = make_lifecycle_entry_source(start="await asyncio.sleep(0.4)")
        folder = make_lifecycle_plugin(stack.plugins_dir, "slow-start", entry=entry)
        register_lifecycle_plugin(stack, folder, "slow-start")

        first = stack.manager.request_transition("slow-start", PluginState.ACTIVE)
        assert stack.manager.is_transition_in_progress("slow-start") is True
        with pytest.raises(TransitionInProgressError) as excinfo:
            stack.manager.request_transition("slow-start", PluginState.ACTIVE)
        assert excinfo.value.target is PluginState.ACTIVE

        assert await first.result() is PluginState.ACTIVE  # the first completes
        assert stack.manager.is_transition_in_progress("slow-start") is False
        assert stack.manager.transition_in_progress_ids() == ()

    async def test_lc009_information_is_exposed(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        entry = make_lifecycle_entry_source(start="await asyncio.sleep(0.2)")
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin", entry=entry)
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        handle = stack.manager.request_transition("demo-plugin", PluginState.ACTIVE)
        assert stack.manager.transition_in_progress_ids() == ("demo-plugin",)
        await handle.result()
        assert stack.manager.transition_in_progress_ids() == ()


# --- Stop timeout: forced stop ---------------------------------------------------


class TestStopTimeout:
    async def test_forced_stop_incident_and_ungraceful_publication(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        lifecycle_log: Path,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        policy = TimeoutPolicy(defaults=LifecycleTimeouts(initialize=0.5, start=0.5, stop=0.2))
        stack = await lifecycle_stack_factory(timeout_policy=policy)
        entry = make_lifecycle_entry_source(stop="import time\ntime.sleep(1.0)", sync=True)
        folder = make_lifecycle_plugin(stack.plugins_dir, "slow-stop", entry=entry)
        register_lifecycle_plugin(stack, folder, "slow-stop")
        stopped: list[Any] = []
        stack.bus.subscribe(
            "plugin.*.stopped", lambda event: stopped.append(event), consumer="test"
        )

        await _result(stack.manager.request_transition("slow-stop", PluginState.ACTIVE))
        await _result(stack.manager.request_transition("slow-stop", PluginState.INSTALLED))
        await _wait_for(lambda: len(stopped) == 1)

        # Forced stop: ungraceful publication, stable Failed state (arch. 06
        # §2/§6), code unloaded, incident journalised.
        assert stopped[0].data == {"plugin_id": "slow-stop", "graceful": False}
        record = stack.registry.get("slow-stop")
        assert record.state is PluginState.FAILED
        assert record.error_cause is not None
        assert "timed out" in record.error_cause.message
        assert stack.loader.loaded_ids() == ()
        assert any("Forced stop" in record_msg for record_msg in caplog.messages)


# --- Failure cases -----------------------------------------------------------------


class TestFailureCases:
    async def test_activation_of_installed_invalid_is_refused(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        from orbit.core.manifest.validation import InstalledInvalidCause

        folder = make_lifecycle_plugin(stack.plugins_dir, "broken-plugin")
        stack.registry.register_installed_invalid(
            plugin_id="broken-plugin",
            name="Broken",
            version="0.1.0",
            execution_mode="in-process",
            folder_path=str(folder),
            folder_fingerprint="fp",
            cause=InstalledInvalidCause(
                control="structure",
                field=None,
                message="structure invalide",
                details={},
                detected_at="2026-11-29T00:00:00+00:00",
            ),
        )
        # Refused at the request (INSTALLED_INVALID → LOADING is off-diagram):
        # no transition runs, the state is never mutated (LC-003).
        with pytest.raises(IllegalTransitionError) as excinfo:
            stack.manager.request_transition("broken-plugin", PluginState.ACTIVE)
        assert excinfo.value.current is PluginState.INSTALLED_INVALID
        assert stack.registry.get("broken-plugin").state is PluginState.INSTALLED_INVALID

    async def test_unknown_transition_target_is_refused(
        self, stack: LifecycleStack, make_lifecycle_plugin: Callable[..., Path]
    ) -> None:
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        with pytest.raises(IllegalTransitionRefused):
            stack.manager.request_transition("demo-plugin", PluginState.LOADING)
        with pytest.raises(IllegalTransitionRefused):
            stack.manager.request_transition("demo-plugin", PluginState.ABSENT)

    async def test_activate_an_active_plugin_is_refused(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        await _result(stack.manager.request_transition("demo-plugin", PluginState.ACTIVE))
        with pytest.raises(IllegalTransitionError) as excinfo:
            stack.manager.request_transition("demo-plugin", PluginState.ACTIVE)
        assert excinfo.value.current is PluginState.ACTIVE
        # Still Active, no state churn.
        assert stack.registry.get("demo-plugin").state is PluginState.ACTIVE

    async def test_failed_reset_then_activate(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        # First activation fails (on_start exception)...
        bad_entry = make_lifecycle_entry_source(start='raise ValueError("nope")')
        folder = make_lifecycle_plugin(stack.plugins_dir, "flaky", entry=bad_entry)
        register_lifecycle_plugin(stack, folder, "flaky")
        with pytest.raises(LifecycleTransitionFailed):
            await _result(stack.manager.request_transition("flaky", PluginState.ACTIVE))
        assert stack.registry.get("flaky").state is PluginState.FAILED

        # ...the plugin is corrected (the same folder now passes), reset, and
        # the next activate re-runs Load from scratch (arch. 06 §6).
        (folder / "plugin.py").write_text(make_lifecycle_entry_source(), encoding="utf-8")
        await _result(stack.manager.request_transition("flaky", PluginState.INSTALLED))
        assert stack.registry.get("flaky").state is PluginState.INSTALLED
        assert stack.registry.get("flaky").error_cause is None  # cause cleared
        await _result(stack.manager.request_transition("flaky", PluginState.ACTIVE))
        assert stack.registry.get("flaky").state is PluginState.ACTIVE

    async def test_failed_force_disable_keeps_the_cause(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        entry = make_lifecycle_entry_source(start='raise ValueError("nope")')
        folder = make_lifecycle_plugin(stack.plugins_dir, "flaky", entry=entry)
        register_lifecycle_plugin(stack, folder, "flaky")
        with pytest.raises(LifecycleTransitionFailed):
            await _result(stack.manager.request_transition("flaky", PluginState.ACTIVE))

        await _result(stack.manager.request_transition("flaky", PluginState.DISABLED))
        record = stack.registry.get("flaky")
        assert record.state is PluginState.DISABLED
        assert record.error_cause is not None  # the failure cause stays readable


# --- MANIFEST-001 reconciliation ----------------------------------------------------


class TestManifestReconciliation:
    async def test_declared_and_registered_capability_activates(
        self,
        stack: LifecycleStack,
        lifecycle_log: Path,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        entry = make_lifecycle_entry_source(init=_registering_init("weather.api"))
        folder = make_lifecycle_plugin(
            stack.plugins_dir,
            "weather",
            entry=entry,
            capabilities=[("api", "weather.api")],
        )
        register_lifecycle_plugin(stack, folder, "weather")
        await _result(stack.manager.request_transition("weather", PluginState.ACTIVE))
        assert stack.registry.get("weather").state is PluginState.ACTIVE

    async def test_declared_but_unregistered_capability_fails(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        folder = make_lifecycle_plugin(
            stack.plugins_dir,
            "weather",
            capabilities=[("api", "weather.api"), ("tool", "weather.lookup")],
        )
        register_lifecycle_plugin(stack, folder, "weather")
        handle = stack.manager.request_transition("weather", PluginState.ACTIVE)
        with pytest.raises(LifecycleTransitionFailed) as excinfo:
            await handle.result()
        cause = excinfo.value.failure_cause
        assert cause.details["kind"] == "manifest-reconciliation"
        assert "weather.lookup" in cause.message
        assert stack.registry.get("weather").state is PluginState.FAILED


# --- Core shutdown during a transition ----------------------------------------------


class TestCoreShutdown:
    async def test_stop_waits_for_the_in_flight_transition(
        self,
        stack: LifecycleStack,
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        entry = make_lifecycle_entry_source(start="await asyncio.sleep(0.3)")
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin", entry=entry)
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        handle = stack.manager.request_transition("demo-plugin", PluginState.ACTIVE)
        assert not handle.done

        # The Core shutdown waits for the in-flight transition to finish (or
        # compensate) before returning — never stops behind the registry.
        await stack.manager.stop()
        assert handle.done
        assert stack.registry.get("demo-plugin").state is PluginState.ACTIVE

        # New transitions are refused after the shutdown began.
        with pytest.raises(TransitionRefusedWhileStopping):
            stack.manager.request_transition("demo-plugin", PluginState.ACTIVE)


# --- Minimal plugin context -----------------------------------------------------------


class TestPluginLifecycleContext:
    def test_identity_is_carried(self) -> None:
        ledger = ActivationLedger()
        context = PluginLifecycleContext(ledger, plugin_id="demo", version="1.2.3")
        assert context.plugin_id == "demo"
        assert context.version == "1.2.3"

    def test_registration_round_trip(self) -> None:
        ledger = ActivationLedger()
        context = PluginLifecycleContext(ledger, plugin_id="demo", version="1.0.0")
        undone: list[str] = []
        context.register("cap.a", lambda: undone.append("cap.a"))
        assert context.registrations() == ("cap.a",)
        ledger.undo_all()
        assert undone == ["cap.a"]

    def test_duplicate_registration_is_refused(self) -> None:
        from orbit.core.plugins.lifecycle.registrations import DuplicateRegistrationError

        context = PluginLifecycleContext(ActivationLedger(), plugin_id="d", version="1")
        context.register("k", lambda: None)
        with pytest.raises(DuplicateRegistrationError):
            context.register("k", lambda: None)

    def test_invalidated_context_fails_with_plugin_unloaded(self) -> None:
        context = PluginLifecycleContext(ActivationLedger(), plugin_id="d", version="1")
        context._invalidate()
        with pytest.raises(PluginUnloadedError):
            context.register("k", lambda: None)
        with pytest.raises(PluginUnloadedError):
            context.registrations()

    def test_closed_ledger_fails_cleanly_for_a_late_registration(self) -> None:
        from orbit.core.plugins.lifecycle.registrations import LedgerClosedError

        ledger = ActivationLedger()
        context = PluginLifecycleContext(ledger, plugin_id="d", version="1")
        context.register("k", lambda: None)
        ledger.undo_all()
        with pytest.raises(LedgerClosedError):
            context.register("late", lambda: None)
