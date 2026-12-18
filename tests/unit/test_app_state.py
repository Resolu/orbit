"""Unit tests for the application state machine (prompt 01-02).

Expected simple machine: ``starting → running → stopping → stopped``, with
``failed`` on startup failure, every change journaled, invalid transitions
rejected.
"""

from __future__ import annotations

import pytest

from orbit.core.app import ApplicationState, AppState, OrbitStateError


def test_initial_state_is_stopped() -> None:
    state = ApplicationState()

    assert state.value is AppState.STOPPED


def test_nominal_lifecycle_path() -> None:
    state = ApplicationState()

    state.transition(AppState.STARTING)
    state.transition(AppState.RUNNING)
    state.transition(AppState.STOPPING)
    state.transition(AppState.STOPPED)

    assert state.value is AppState.STOPPED


def test_startup_failure_path() -> None:
    state = ApplicationState()

    state.transition(AppState.STARTING)
    state.transition(AppState.FAILED)

    assert state.value is AppState.FAILED


def test_failed_allows_restart_or_stop() -> None:
    state = ApplicationState()
    state.transition(AppState.STARTING)
    state.transition(AppState.FAILED)

    state.transition(AppState.STARTING)

    assert state.value is AppState.STARTING


def test_invalid_transition_is_rejected() -> None:
    state = ApplicationState()

    with pytest.raises(OrbitStateError, match="Invalid application state transition"):
        state.transition(AppState.RUNNING)

    assert state.value is AppState.STOPPED


def test_each_transition_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    state = ApplicationState()

    import logging

    with caplog.at_level(logging.INFO, logger="orbit.core.app"):
        state.transition(AppState.STARTING)

    assert any("starting" in record.message for record in caplog.records)
