"""Unit tests for the plugin state model (prompt 02-02, arch. 06 §1).

Scenarios: the fifteen states of arch. 06 §1 exist, the persistent /
transient / failure categories match §1.1 and §1.2, the categories are
complete and disjoint, and every residual transient state has a documented
stable resolution target for the post-crash startup recovery.
"""

from __future__ import annotations

import pytest

from orbit.core.plugins.registry.states import (
    FAILURE_STATES,
    PERSISTENT_STATES,
    RESIDUAL_TRANSIENT_RESOLUTION,
    TRANSIENT_STATES,
    PluginState,
)

pytestmark = pytest.mark.unit


class TestStateEnumeration:
    def test_all_documented_states_exist(self) -> None:
        # arch. 06 §1.1 (persistent) + §1.2 (transient and failure).
        expected = {
            "absent",
            "installed",
            "installed_invalid",
            "disabled",
            "active",
            "paused",
            "uninstalled_data",
            "loading",
            "starting",
            "stopping",
            "pausing",
            "resuming",
            "unloading",
            "failed",
            "degraded",
        }
        assert {state.value for state in PluginState} == expected

    def test_states_are_string_enumeration_members(self) -> None:
        assert PluginState("installed") is PluginState.INSTALLED
        assert PluginState.INSTALLED_INVALID.value == "installed_invalid"


class TestStateCategories:
    def test_persistent_states_match_arch_06_1_1(self) -> None:
        assert (
            frozenset(
                {
                    PluginState.ABSENT,
                    PluginState.INSTALLED,
                    PluginState.INSTALLED_INVALID,
                    PluginState.DISABLED,
                    PluginState.ACTIVE,
                    PluginState.PAUSED,
                    PluginState.UNINSTALLED_DATA,
                }
            )
            == PERSISTENT_STATES
        )

    def test_transient_states_match_arch_06_1_2(self) -> None:
        assert (
            frozenset(
                {
                    PluginState.LOADING,
                    PluginState.STARTING,
                    PluginState.STOPPING,
                    PluginState.PAUSING,
                    PluginState.RESUMING,
                    PluginState.UNLOADING,
                }
            )
            == TRANSIENT_STATES
        )

    def test_failure_states_match_arch_06_1_2(self) -> None:
        # Failed is stable (cause kept until action); Degraded is active with
        # failing capabilities — both belong to the failure family of §1.2.
        assert frozenset({PluginState.FAILED, PluginState.DEGRADED}) == FAILURE_STATES

    def test_categories_are_complete_and_disjoint(self) -> None:
        every = set(PluginState)
        assert every == PERSISTENT_STATES | TRANSIENT_STATES | FAILURE_STATES
        assert not (PERSISTENT_STATES & TRANSIENT_STATES)
        assert not (PERSISTENT_STATES & FAILURE_STATES)
        assert not (TRANSIENT_STATES & FAILURE_STATES)


class TestResidualTransientResolution:
    def test_every_transient_state_has_a_resolution_target(self) -> None:
        for state in TRANSIENT_STATES:
            assert state in RESIDUAL_TRANSIENT_RESOLUTION

    def test_resolution_targets_are_stable_non_running_states(self) -> None:
        # A crash must never leave Orbit believing a plugin is running or
        # being loaded: the resolved state is durable and never active.
        for _state, (target, _reason) in RESIDUAL_TRANSIENT_RESOLUTION.items():
            assert target in PERSISTENT_STATES
            assert target is not PluginState.ABSENT
            assert target is not PluginState.ACTIVE

    def test_documented_resolution_pairs(self) -> None:
        # arch. 06 §1.2 example: a residual `loading` resolves to `installed`
        # (or a failure) — never back to an assumed running state.
        assert RESIDUAL_TRANSIENT_RESOLUTION[PluginState.LOADING][0] is PluginState.INSTALLED
        assert RESIDUAL_TRANSIENT_RESOLUTION[PluginState.STARTING][0] is PluginState.INSTALLED
        assert RESIDUAL_TRANSIENT_RESOLUTION[PluginState.STOPPING][0] is PluginState.INSTALLED
        assert RESIDUAL_TRANSIENT_RESOLUTION[PluginState.UNLOADING][0] is PluginState.INSTALLED
        # Pausing/Resuming are interrupted toward their durable pause state:
        # after a crash nothing runs anyway.
        assert RESIDUAL_TRANSIENT_RESOLUTION[PluginState.PAUSING][0] is PluginState.PAUSED
        assert RESIDUAL_TRANSIENT_RESOLUTION[PluginState.RESUMING][0] is PluginState.PAUSED

    def test_resolution_reasons_are_readable_and_non_empty(self) -> None:
        for _state, (_target, reason) in RESIDUAL_TRANSIENT_RESOLUTION.items():
            assert reason.strip()

    def test_degraded_is_resolved_at_startup_too(self) -> None:
        # Degraded describes an *active* plugin (arch. 06 §1.2); after a
        # restart nothing is active, so a residual Degraded is resolved like
        # the transients instead of surviving as a ghost.
        assert PluginState.DEGRADED in RESIDUAL_TRANSIENT_RESOLUTION
