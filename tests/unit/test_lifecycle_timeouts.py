"""Unit tests for the lifecycle timeouts (prompt 02-04, arch. 06 §4).

Scenarios: the reference defaults (Initialize 30 s, Start 60 s, Pause/Resume
15 s, Stop 20 s), the documented non-configurable forced-stop grace (+10 s),
the per-plugin override policy and the validation of the values.
"""

from __future__ import annotations

import pytest

from orbit.core.plugins.lifecycle.timeouts import (
    DEFAULT_TIMEOUTS,
    FORCED_STOP_GRACE_SECONDS,
    LifecycleTimeouts,
    TimeoutPolicy,
)

pytestmark = pytest.mark.unit


class TestReferenceDefaults:
    def test_defaults_match_arch_06_4(self) -> None:
        assert (
            LifecycleTimeouts(initialize=30.0, start=60.0, pause=15.0, resume=15.0, stop=20.0)
            == DEFAULT_TIMEOUTS
        )

    def test_forced_stop_grace_is_not_configurable_and_not_a_field(self) -> None:
        assert FORCED_STOP_GRACE_SECONDS == 10.0
        assert not hasattr(LifecycleTimeouts(), "forced_stop")


class TestPerPluginPolicy:
    def test_without_entry_the_defaults_apply(self) -> None:
        policy = TimeoutPolicy()
        assert policy.for_plugin("any-plugin") is DEFAULT_TIMEOUTS

    def test_a_per_plugin_entry_overrides_only_that_plugin(self) -> None:
        custom = LifecycleTimeouts(initialize=1.0, start=2.0)
        policy = TimeoutPolicy(per_plugin={"slow-plugin": custom})
        assert policy.for_plugin("slow-plugin") is custom
        assert policy.for_plugin("other-plugin") is DEFAULT_TIMEOUTS

    def test_explicit_defaults_are_honoured(self) -> None:
        defaults = LifecycleTimeouts(stop=3.0)
        policy = TimeoutPolicy(defaults=defaults)
        assert policy.for_plugin("any-plugin").stop == 3.0


class TestValidation:
    @pytest.mark.parametrize("field", ["initialize", "start", "pause", "resume", "stop"])
    def test_non_positive_timeouts_are_refused(self, field: str) -> None:
        with pytest.raises(ValueError, match=field):
            LifecycleTimeouts(**{field: 0.0})
