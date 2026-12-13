"""Per-plugin ``HealthPolicy`` and its configuration resolution
(prompt 10-01 task 2, arch. 16 §3, CFG-001/CFG-002).

The policy is a plain frozen dataclass so it can be compared, logged and
returned by the administration API (UI 10-02). The :class:`HealthPolicyResolver`
is the single place where the defaults, the global ``[health.defaults]`` and
the per-plugin ``[health.overrides.<id>]`` are merged (mechanism of prompt
01-04): the effective policy is always derivable, never persisted twice.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from orbit.core.config.manager import ConfigurationManager
from orbit.core.config.schema import HealthPolicyConfig, HealthPolicyOverride
from orbit.core.defaults import (
    DEFAULT_HEALTH_CHECK_INTERVAL_SECONDS,
    DEFAULT_HEALTH_HEARTBEAT_INTERVAL_SECONDS,
    DEFAULT_HEALTH_MAX_CONSECUTIVE_FAILURES,
    DEFAULT_HEALTH_MISS_TOLERANCE,
    DEFAULT_HEALTH_RESTART_BACKOFF_MAX_SECONDS,
    DEFAULT_HEALTH_RESTART_BACKOFF_SECONDS,
)

__all__ = ["HealthAction", "HealthPolicy", "HealthPolicyResolver"]


class HealthAction(StrEnum):
    """The three policy outcomes of arch. 16 §4."""

    ALERT = "alert"
    RESTART = "restart"
    DISABLE = "disable"


@dataclass(frozen=True, slots=True)
class HealthPolicy:
    """Effective health policy of one plugin (arch. 16 §3 reference values).

    Attributes:
        heartbeat_interval: Expected heartbeat period (seconds).
        check_interval: Period of the ``health_check()`` probe (seconds).
        miss_tolerance: Missed heartbeats tolerated before an incident.
        on_degraded: Action for a degradation (``alert``/``restart``/``disable``).
        on_failure: Action for a failure (``alert``/``restart``/``disable``).
        restart_backoff: Base of the exponential restart backoff (MON-004).
        restart_backoff_max: Cap of that backoff; past it an alert replaces
            the restart (no restart loop).
        max_consecutive_failures: Consecutive failures before the automatic
            disable (MON-003).
    """

    heartbeat_interval: float = DEFAULT_HEALTH_HEARTBEAT_INTERVAL_SECONDS
    check_interval: float = DEFAULT_HEALTH_CHECK_INTERVAL_SECONDS
    miss_tolerance: int = DEFAULT_HEALTH_MISS_TOLERANCE
    on_degraded: HealthAction = HealthAction.ALERT
    on_failure: HealthAction = HealthAction.RESTART
    restart_backoff: float = DEFAULT_HEALTH_RESTART_BACKOFF_SECONDS
    restart_backoff_max: float = DEFAULT_HEALTH_RESTART_BACKOFF_MAX_SECONDS
    max_consecutive_failures: int = DEFAULT_HEALTH_MAX_CONSECUTIVE_FAILURES

    def restart_delay(self, attempts: int) -> float | None:
        """Exponential, capped delay before the ``attempts``-th restart.

        ``None`` means the cap is exceeded: MON-004 requires an alert instead
        of another restart (no endless restart loop).
        """
        raw = self.restart_backoff * (2.0**attempts)
        if raw > self.restart_backoff_max:
            return None
        return min(raw, self.restart_backoff_max)


def _policy_from_config(config: HealthPolicyConfig) -> HealthPolicy:
    return HealthPolicy(
        heartbeat_interval=config.heartbeat_interval,
        check_interval=config.check_interval,
        miss_tolerance=config.miss_tolerance,
        on_degraded=HealthAction(config.on_degraded),
        on_failure=HealthAction(config.on_failure),
        restart_backoff=config.restart_backoff,
        restart_backoff_max=config.restart_backoff_max,
        max_consecutive_failures=config.max_consecutive_failures,
    )


def _apply_override(policy: HealthPolicy, override: HealthPolicyOverride) -> HealthPolicy:
    changes = {
        key: value
        for key in (
            "heartbeat_interval",
            "check_interval",
            "miss_tolerance",
            "on_degraded",
            "on_failure",
            "restart_backoff",
            "restart_backoff_max",
            "max_consecutive_failures",
        )
        if (value := getattr(override, key)) is not None
    }
    if "on_degraded" in changes:
        changes["on_degraded"] = HealthAction(changes["on_degraded"])
    if "on_failure" in changes:
        changes["on_failure"] = HealthAction(changes["on_failure"])
    return HealthPolicy(**{**_as_dict(policy), **changes}) if changes else policy


def _as_dict(policy: HealthPolicy) -> dict[str, object]:
    return {
        "heartbeat_interval": policy.heartbeat_interval,
        "check_interval": policy.check_interval,
        "miss_tolerance": policy.miss_tolerance,
        "on_degraded": policy.on_degraded,
        "on_failure": policy.on_failure,
        "restart_backoff": policy.restart_backoff,
        "restart_backoff_max": policy.restart_backoff_max,
        "max_consecutive_failures": policy.max_consecutive_failures,
    }


class HealthPolicyResolver:
    """Merge defaults → global ``[health.defaults]`` → per-plugin override."""

    def __init__(self, configuration: ConfigurationManager | None = None) -> None:
        self._configuration = configuration

    def for_plugin(self, plugin_id: str) -> HealthPolicy:
        """Effective policy of one plugin (defaults without configuration)."""
        policy = HealthPolicy()
        configuration = self._configuration
        if configuration is None:
            return policy
        try:
            health = configuration.get_global().health
        except Exception:  # pragma: no cover - configuration not loaded yet
            return policy
        policy = _policy_from_config(health.defaults)
        override = health.overrides.get(plugin_id)
        if override is not None:
            policy = _apply_override(policy, override)
        return policy

    def configured(self, plugin_id: str) -> bool:
        """Whether an explicit per-plugin override exists."""
        configuration = self._configuration
        if configuration is None:
            return False
        try:
            return plugin_id in configuration.get_global().health.overrides
        except Exception:  # pragma: no cover - configuration not loaded yet
            return False
