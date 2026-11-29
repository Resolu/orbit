"""PluginRegistry — persistent inventory of the installed plugins
(prompt 02-02, arch. 03 §1, arch. 11 §1).

Public surface: :class:`PluginRegistry` (the Core component), the state
model (:mod:`orbit.core.plugins.registry.states`) and the administration
view :class:`PluginSummary`.
"""

from __future__ import annotations

from orbit.core.plugins.registry.registry import (
    EXECUTION_MODES,
    LIFECYCLE_AUTHORITY,
    LifecycleManagerAuthority,
    PluginErrorCause,
    PluginIdConflictError,
    PluginNotFoundError,
    PluginRecord,
    PluginRegistry,
    PluginRegistryError,
    PluginStateMutationError,
)
from orbit.core.plugins.registry.states import (
    FAILURE_STATES,
    PERSISTENT_STATES,
    RESIDUAL_TRANSIENT_RESOLUTION,
    TRANSIENT_STATES,
    PluginState,
)
from orbit.core.plugins.registry.summary import PluginSummary

__all__ = [
    "EXECUTION_MODES",
    "FAILURE_STATES",
    "LIFECYCLE_AUTHORITY",
    "PERSISTENT_STATES",
    "RESIDUAL_TRANSIENT_RESOLUTION",
    "TRANSIENT_STATES",
    "LifecycleManagerAuthority",
    "PluginErrorCause",
    "PluginIdConflictError",
    "PluginNotFoundError",
    "PluginRecord",
    "PluginRegistry",
    "PluginRegistryError",
    "PluginState",
    "PluginStateMutationError",
    "PluginSummary",
]
