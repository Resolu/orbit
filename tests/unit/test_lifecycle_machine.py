"""Unit tests for the lifecycle state machine (prompt 02-04, arch. 06 §2).

Scenarios: every edge of the diagram is allowed (including the documented
refinements), every off-diagram transition is refused with a readable error,
and the ``Failed`` state has exactly its two documented exits.
"""

from __future__ import annotations

import pytest

from orbit.core.plugins.lifecycle.machine import (
    ALLOWED_TRANSITIONS,
    IllegalTransitionError,
    assert_transition,
    is_allowed,
)
from orbit.core.plugins.registry.states import TRANSIENT_STATES, PluginState

pytestmark = pytest.mark.unit


class TestDiagramEdges:
    def test_every_diagram_edge_is_allowed(self) -> None:
        expected = {
            (PluginState.ABSENT, PluginState.INSTALLED),
            (PluginState.ABSENT, PluginState.INSTALLED_INVALID),
            (PluginState.INSTALLED_INVALID, PluginState.INSTALLED),
            (PluginState.INSTALLED, PluginState.LOADING),
            (PluginState.INSTALLED, PluginState.DISABLED),
            (PluginState.DISABLED, PluginState.LOADING),
            (PluginState.ACTIVE, PluginState.PAUSING),
            (PluginState.PAUSING, PluginState.PAUSED),
            (PluginState.PAUSING, PluginState.FAILED),
            (PluginState.PAUSED, PluginState.ACTIVE),
            (PluginState.PAUSED, PluginState.STOPPING),
            (PluginState.ACTIVE, PluginState.STOPPING),
            (PluginState.STOPPING, PluginState.INSTALLED),
            (PluginState.STOPPING, PluginState.FAILED),
            (PluginState.FAILED, PluginState.INSTALLED),
            (PluginState.FAILED, PluginState.DISABLED),
            (PluginState.INSTALLED, PluginState.UNLOADING),
            (PluginState.UNLOADING, PluginState.INSTALLED),
            (PluginState.INSTALLED, PluginState.ABSENT),
            (PluginState.DISABLED, PluginState.ABSENT),
            (PluginState.ABSENT, PluginState.UNINSTALLED_DATA),
        }
        for current, target in expected:
            assert is_allowed(current, target), f"{current} -> {target} must be allowed"

    def test_documented_refinements_are_allowed(self) -> None:
        # deactivate = Stop + Unload + Disabled; the Unload step follows every
        # stop; a failed unload leaves a stable state (LC-003).
        assert is_allowed(PluginState.STOPPING, PluginState.DISABLED)
        assert is_allowed(PluginState.STOPPING, PluginState.UNLOADING)
        assert is_allowed(PluginState.UNLOADING, PluginState.DISABLED)
        assert is_allowed(PluginState.UNLOADING, PluginState.FAILED)

    def test_transient_states_may_fail(self) -> None:
        for transient in TRANSIENT_STATES:
            assert is_allowed(transient, PluginState.FAILED), (
                f"{transient} must be able to fail to 'failed' (arch. 06 §6)"
            )

    def test_degraded_is_terminal_at_this_phase(self) -> None:
        # Only the HealthMonitor (phase 10) feeds and leaves Degraded.
        assert ALLOWED_TRANSITIONS[PluginState.DEGRADED] == frozenset()

    def test_uninstalled_data_is_terminal_until_the_explicit_purge(self) -> None:
        assert ALLOWED_TRANSITIONS[PluginState.UNINSTALLED_DATA] == frozenset()


class TestOffDiagramRefusals:
    @pytest.mark.parametrize(
        ("current", "target"),
        [
            (PluginState.INSTALLED, PluginState.ACTIVE),  # never a direct jump
            (PluginState.DISABLED, PluginState.PAUSED),
            (PluginState.INSTALLED, PluginState.STOPPING),  # nothing to stop
            (PluginState.PAUSED, PluginState.PAUSING),
            (PluginState.FAILED, PluginState.ACTIVE),  # reset first (task 11)
            (PluginState.ACTIVE, PluginState.LOADING),
            (PluginState.LOADING, PluginState.INSTALLED),  # failure → Failed
            (PluginState.STARTING, PluginState.STOPPING),
            (PluginState.INSTALLED_INVALID, PluginState.LOADING),
        ],
    )
    def test_off_diagram_transitions_are_refused(
        self, current: PluginState, target: PluginState
    ) -> None:
        assert not is_allowed(current, target)
        with pytest.raises(IllegalTransitionError) as excinfo:
            assert_transition(current, target)
        assert excinfo.value.current is current
        assert excinfo.value.target is target

    def test_the_error_names_the_refused_edge(self) -> None:
        with pytest.raises(IllegalTransitionError, match="'installed' -> 'active'"):
            assert_transition(PluginState.INSTALLED, PluginState.ACTIVE)
