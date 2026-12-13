"""Health supervision of the Orbit Core (prompt 10-01, arch. 16).

Public surface: the :class:`~orbit.core.health.monitor.HealthMonitor` Core
component, the :class:`~orbit.core.health.policy.HealthPolicy` model, the
health levels/incident types of :mod:`orbit.core.health.model` and the
persistent bounded history of :mod:`orbit.core.health.store`.
"""

from orbit.core.health.model import (
    IN_PROCESS_LIMITS,
    HealthIncident,
    HealthLimits,
    HealthStatus,
    IncidentKind,
    PluginHealthSnapshot,
)
from orbit.core.health.monitor import HealthMonitor, IHealthMonitor
from orbit.core.health.policy import HealthAction, HealthPolicy, HealthPolicyResolver
from orbit.core.health.store import HealthHistoryStore

__all__ = [
    "IN_PROCESS_LIMITS",
    "HealthAction",
    "HealthHistoryStore",
    "HealthIncident",
    "HealthLimits",
    "HealthMonitor",
    "HealthPolicy",
    "HealthPolicyResolver",
    "HealthStatus",
    "IHealthMonitor",
    "IncidentKind",
    "PluginHealthSnapshot",
]
