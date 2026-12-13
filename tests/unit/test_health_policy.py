"""Unit tests of the HealthPolicy model and its configuration resolution
(prompt 10-01, arch. 16 §3, MON-004)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from orbit.core.config.schema import HealthPolicyConfig, HealthPolicyOverride
from orbit.core.health.policy import HealthAction, HealthPolicy, HealthPolicyResolver

pytestmark = pytest.mark.unit


def _configuration(defaults: HealthPolicyConfig, overrides: dict[str, HealthPolicyOverride]):
    """Minimal ConfigurationManager look-alike (only ``get_global``)."""
    health = SimpleNamespace(defaults=defaults, overrides=overrides)
    return SimpleNamespace(get_global=lambda: SimpleNamespace(health=health))


class TestDefaults:
    def test_reference_values_of_arch_16_3(self) -> None:
        policy = HealthPolicy()
        assert policy.heartbeat_interval == 10.0
        assert policy.check_interval == 30.0
        assert policy.miss_tolerance == 3
        assert policy.on_degraded is HealthAction.ALERT
        assert policy.on_failure is HealthAction.RESTART
        assert policy.restart_backoff == 2.0
        assert policy.max_consecutive_failures == 5

    def test_resolver_without_configuration_returns_defaults(self) -> None:
        policy = HealthPolicyResolver(None).for_plugin("anything")
        assert policy == HealthPolicy()


class TestBackoff:
    def test_backoff_is_exponential(self) -> None:
        policy = HealthPolicy(restart_backoff=2.0, restart_backoff_max=60.0)
        assert [policy.restart_delay(n) for n in range(5)] == [2.0, 4.0, 8.0, 16.0, 32.0]

    def test_backoff_is_capped_then_alerts(self) -> None:
        policy = HealthPolicy(restart_backoff=2.0, restart_backoff_max=60.0)
        # attempts=5 → 64 > 60: no further restart, MON-004 requires an alert.
        assert policy.restart_delay(5) is None
        assert policy.restart_delay(6) is None

    def test_exact_cap_is_still_a_restart(self) -> None:
        policy = HealthPolicy(restart_backoff=30.0, restart_backoff_max=60.0)
        assert policy.restart_delay(1) == 60.0


class TestResolution:
    def test_global_defaults_replace_the_reference_values(self) -> None:
        config = _configuration(
            HealthPolicyConfig(on_failure="alert", max_consecutive_failures=2), {}
        )
        policy = HealthPolicyResolver(config).for_plugin("demo")  # type: ignore[arg-type]
        assert policy.on_failure is HealthAction.ALERT
        assert policy.max_consecutive_failures == 2
        assert policy.heartbeat_interval == 10.0

    def test_per_plugin_override_is_partial(self) -> None:
        config = _configuration(
            HealthPolicyConfig(),
            {"demo": HealthPolicyOverride(on_degraded="disable", restart_backoff=5.0)},
        )
        resolver = HealthPolicyResolver(config)  # type: ignore[arg-type]
        policy = resolver.for_plugin("demo")
        assert policy.on_degraded is HealthAction.DISABLE
        assert policy.restart_backoff == 5.0
        assert policy.on_failure is HealthAction.RESTART
        assert resolver.configured("demo") is True
        assert resolver.configured("other") is False
