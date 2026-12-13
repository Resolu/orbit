"""Lifecycle failure matrix (prompt 12-02, arch. 06 §6, LC-001..LC-009).

Every failure row of arch. 06 §6 has a named test somewhere in the suite.
This module adds the rows that had no dedicated test and keeps an explicit
map of the whole matrix so the coverage is auditable:

===============================  ==========================================
arch. 06 §6 failure              test
===============================  ==========================================
Import/instanciation impossible  ``test_missing_runtime_dependency_at_load``
                                 ``tests/unit/test_plugin_loader.py::test_factory_absent...``
Timeout Initialize               ``tests/unit/test_lifecycle_manager.py::
                                 TestInitializeTimeout::test_timeout_fails_compensates_and_late_registration_is_refused``
Exception in ``on_start``        ``tests/unit/test_lifecycle_manager.py::
                                 TestOnStartFailure::test_exception_compensates_registrations_and_unloads``
Timeout ``on_stop``              ``tests/unit/test_lifecycle_manager.py::
                                 TestStopTimeout::test_forced_stop_incident_and_ungraceful_publication``
Pause failed                     ``test_pause_failure_leaves_a_stable_failed_state``
Plugin removed during a         ``tests/integration/test_plugin_manager_integration.py::
transition                       test_folder_removed_during_transition_watcher_wins``
Missing dependency at Load       ``test_missing_runtime_dependency_at_load``
===============================  ==========================================
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import LifecycleStack, register_lifecycle_plugin
from orbit.core.plugins.lifecycle.manager import LifecycleTransitionFailed
from orbit.core.plugins.registry.states import PluginState

pytestmark = [pytest.mark.integration, pytest.mark.lifecycle]


async def _result(handle: Any) -> PluginState:
    return await handle.result()


async def test_pause_failure_leaves_a_stable_failed_state(
    lifecycle_stack_factory: Callable[..., Any],
    make_lifecycle_plugin: Callable[..., Path],
    make_lifecycle_entry_source: Callable[..., str],
) -> None:
    """Pause that raises → ``Failed`` (never a transient state, LC-003) and
    the loaded resources are kept (arch. 06 §6: no compensation on pause,
    the HealthMonitor may propose Stop)."""
    stack: LifecycleStack = await lifecycle_stack_factory()
    entry = make_lifecycle_entry_source(pause='raise RuntimeError("pause broke")')
    folder = make_lifecycle_plugin(stack.plugins_dir, "pause-boom", entry=entry)
    register_lifecycle_plugin(stack, folder, "pause-boom")
    await _result(stack.manager.request_transition("pause-boom", PluginState.ACTIVE))

    with pytest.raises(LifecycleTransitionFailed) as excinfo:
        await _result(stack.manager.request_transition("pause-boom", PluginState.PAUSED))
    assert excinfo.value.failure_cause.details["kind"] == "hook-exception"
    assert "pause broke" in excinfo.value.failure_cause.message

    record = stack.registry.get("pause-boom")
    assert record.state is PluginState.FAILED
    assert record.error_cause is not None
    # No transient state is left behind and the code is still loaded: a
    # failed pause does not destroy resources (arch. 06 §2 Pausing → Failed).
    assert stack.manager.is_transition_in_progress("pause-boom") is False
    assert stack.loader.loaded_ids() == ("pause-boom",)


async def test_resume_failure_leaves_a_stable_failed_state(
    lifecycle_stack_factory: Callable[..., Any],
    make_lifecycle_plugin: Callable[..., Path],
    make_lifecycle_entry_source: Callable[..., str],
) -> None:
    stack: LifecycleStack = await lifecycle_stack_factory()
    entry = make_lifecycle_entry_source(resume='raise RuntimeError("resume broke")')
    folder = make_lifecycle_plugin(stack.plugins_dir, "resume-boom", entry=entry)
    register_lifecycle_plugin(stack, folder, "resume-boom")
    await _result(stack.manager.request_transition("resume-boom", PluginState.ACTIVE))
    await _result(stack.manager.request_transition("resume-boom", PluginState.PAUSED))

    with pytest.raises(LifecycleTransitionFailed) as excinfo:
        await _result(stack.manager.request_transition("resume-boom", PluginState.ACTIVE))
    assert excinfo.value.failure_cause.details["kind"] == "hook-exception"
    assert stack.registry.get("resume-boom").state is PluginState.FAILED
    assert stack.manager.is_transition_in_progress("resume-boom") is False


async def test_missing_runtime_dependency_at_load(
    lifecycle_stack_factory: Callable[..., Any],
    make_lifecycle_plugin: Callable[..., Path],
) -> None:
    """A module imported by the plugin entry that is not installed fails the
    Load step with a structured cause (arch. 06 §6 "Import impossible")."""
    stack: LifecycleStack = await lifecycle_stack_factory()
    entry = (
        "import orbit_test_module_that_does_not_exist_xyz\n\n"
        "def create_plugin():\n"
        "    return object()\n"
    )
    folder = make_lifecycle_plugin(stack.plugins_dir, "missing-dep", entry=entry)
    register_lifecycle_plugin(stack, folder, "missing-dep")

    with pytest.raises(LifecycleTransitionFailed) as excinfo:
        await _result(stack.manager.request_transition("missing-dep", PluginState.ACTIVE))
    cause = excinfo.value.failure_cause
    assert cause.details["kind"] == "hook-exception"
    assert "orbit_test_module_that_does_not_exist_xyz" in cause.message

    record = stack.registry.get("missing-dep")
    assert record.state is PluginState.FAILED
    assert record.error_cause is not None
    # No half-loaded code survives the failed Load (LC-003).
    assert stack.loader.loaded_ids() == ()
