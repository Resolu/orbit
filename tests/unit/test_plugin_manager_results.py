"""Unit tests of the PluginManager's administration models (prompt 02-06):
``Result``/``ResultCode`` and ``PluginDiagnostics`` (results.py).

The facade behaviour itself is covered by the integration suite
(``tests/integration/test_plugin_manager_integration.py``) on the real
wired stack; these tests pin the public contract of the result/diagnostic
types the UI and the CLI consume.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from orbit.core.plugins.manager.results import (
    EventDigest,
    PluginDiagnostics,
    Result,
    ResultCode,
    TransitionSnapshot,
)
from orbit.core.plugins.registry.states import PluginState

pytestmark = pytest.mark.unit


class TestResult:
    def test_success_result_is_frozen_and_complete(self) -> None:
        result = Result(
            ok=True,
            code=ResultCode.OK,
            plugin_id="demo",
            operation="activate",
            state=PluginState.ACTIVE,
            message="Plugin 'demo' is now 'active'",
        )
        assert result.ok is True
        assert result.code is ResultCode.OK
        assert result.details == {}
        with pytest.raises(ValidationError):
            result.ok = False  # type: ignore[misc]

    def test_refusal_result_defaults(self) -> None:
        result = Result(
            ok=False,
            code=ResultCode.UNKNOWN_PLUGIN,
            plugin_id="ghost",
            operation="activate",
        )
        assert result.state is None
        assert result.message == ""

    def test_result_codes_are_explicit_strings(self) -> None:
        assert ResultCode.REFUSED_PURGE_NOT_CONFIRMED.value == "refused-purge-not-confirmed"
        assert ResultCode.REFUSED_TRANSITION_IN_PROGRESS.value == ("refused-transition-in-progress")
        assert ResultCode.FAILED_TRANSITION.value == "failed-transition"
        assert ResultCode.TIMEOUT.value == "timeout"
        assert ResultCode.NOOP.value == "noop"


class TestPluginDiagnostics:
    def test_minimal_diagnostics(self) -> None:
        snapshot = PluginDiagnostics(
            plugin_id="demo",
            state=PluginState.INSTALLED,
            last_transition=TransitionSnapshot(
                at="2026-11-29T00:00:00+00:00", state=PluginState.INSTALLED, ok=True
            ),
        )
        assert snapshot.transition_in_progress is False
        assert snapshot.error_cause is None
        assert snapshot.active_registrations == ()
        assert snapshot.recent_events == ()
        assert snapshot.load_warnings == ()
        assert snapshot.partial_unload is False
        assert snapshot.partial_unload_message is None

    def test_full_diagnostics_round_trip(self) -> None:
        digest = EventDigest(
            type="plugin.demo.state.changed",
            timestamp="2026-11-29T00:00:00+00:00",
            producer="lifecycle-manager",
            data={"old_state": "installed", "new_state": "loading"},
        )
        snapshot = PluginDiagnostics(
            plugin_id="demo",
            state=PluginState.FAILED,
            transition_in_progress=False,
            last_transition=TransitionSnapshot(
                at="2026-11-29T00:00:01+00:00",
                state=PluginState.FAILED,
                ok=False,
                cause="The 'activate' transition of plugin 'demo' failed",
            ),
            active_registrations=("ui.view:demo.panel",),
            recent_events=(digest,),
            load_warnings=("thread 'worker' started at import",),
            partial_unload=True,
            partial_unload_message="Partial unload of plugin 'demo'",
        )
        payload = snapshot.model_dump(mode="json")
        assert PluginDiagnostics.model_validate(payload) == snapshot
        assert snapshot.recent_events[0].type == "plugin.demo.state.changed"
