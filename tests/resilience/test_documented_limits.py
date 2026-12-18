"""Resilience scenarios (prompt 12-02, arch. 16 §9 and 08 §8).

The reference scenarios of arch. 16 §9 and the error scenarios of arch. 08 §8
are covered across the phase suites; this module adds the two documented
limits that had no explicit test:

- a blocking sync ``on_start`` cannot be interrupted in-process (MON-005,
  arch. 06 §3.2) but the Start timeout still bounds the transition and the
  Core compensates (LC-005);
- the in-process supervision is best-effort and the implementation says so
  (``HealthLimits``), recommending subprocess mode instead of pretending to
  isolate.

The scenario index (existing coverage) is kept in
``prompts/reports/12-02-test-suite-report.md``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import LifecycleStack, register_lifecycle_plugin
from orbit.core.health.model import IN_PROCESS_LIMITS, HealthLimits
from orbit.core.plugins.lifecycle.manager import LifecycleTransitionFailed
from orbit.core.plugins.lifecycle.timeouts import LifecycleTimeouts, TimeoutPolicy
from orbit.core.plugins.registry.states import PluginState

pytestmark = [pytest.mark.integration, pytest.mark.resilience]


async def test_blocking_sync_start_hook_is_bounded_by_the_timeout_and_compensated(
    lifecycle_stack_factory: Callable[..., Any],
    make_lifecycle_plugin: Callable[..., Path],
    make_lifecycle_entry_source: Callable[..., str],
) -> None:
    """A sync ``on_start`` that blocks cannot be killed (documented limit)
    but the Start timeout fails the transition and the Core compensates:
    the plugin never stays half-active."""
    policy = TimeoutPolicy(defaults=LifecycleTimeouts(initialize=0.5, start=0.1, stop=0.5))
    stack: LifecycleStack = await lifecycle_stack_factory(timeout_policy=policy)
    entry = make_lifecycle_entry_source(start="import time\ntime.sleep(0.6)", sync=True)
    folder = make_lifecycle_plugin(stack.plugins_dir, "blocking-start", entry=entry)
    register_lifecycle_plugin(stack, folder, "blocking-start")

    with pytest.raises(LifecycleTransitionFailed) as excinfo:
        await stack.manager.request_transition("blocking-start", PluginState.ACTIVE).result()
    assert excinfo.value.failure_cause.details["kind"] == "timeout"

    record = stack.registry.get("blocking-start")
    assert record.state is PluginState.FAILED  # LC-003: stable, never Starting
    assert stack.loader.loaded_ids() == ()  # compensation unloaded the code
    assert stack.manager.is_transition_in_progress("blocking-start") is False


def test_in_process_supervision_is_best_effort_and_recommends_subprocess() -> None:
    """MON-005/ARCH-007: the limits are explicit, not hidden."""
    limits = HealthLimits()
    assert limits.mode == "in-process"
    assert limits.best_effort is True
    assert limits.subprocess_recommended is True
    assert any("not isolation" in note for note in limits.notes)
    assert any("native crash" in note for note in limits.notes)
    assert any("cannot be detected from inside" in note for note in limits.notes)
    assert limits.notes == IN_PROCESS_LIMITS
