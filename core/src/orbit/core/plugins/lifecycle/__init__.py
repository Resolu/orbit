"""Plugin Lifecycle — the plugin state machine (prompt 02-04, arch. 06).

Public surface:

- :class:`LifecycleManager` — the only component executing the lifecycle
  transitions and mutating plugin states (LC-002, CORE-002);
- :class:`TransitionHandle` — handle of a running transition;
- :class:`PluginLifecycleContext` — the minimal plugin context (identity +
  generic reversible registrations, invalidated on Destroy);
- the transition table of arch. 06 §2 (:mod:
  ``orbit.core.plugins.lifecycle.machine``);
- the reference/per-plugin timeouts (arch. 06 §4, :mod:
  ``orbit.core.plugins.lifecycle.timeouts``);
- the generic reversible-registration mechanism (:mod:
  ``orbit.core.plugins.lifecycle.registrations``) — the infrastructure the
  registries of the later phases (views 03-02, tools 06-01, routes 07-01,
  capabilities 05-01) will reuse.

Not implemented here, by scope: the installation pipeline and the watcher
(02-05), the PluginManager facade (02-06), the capability/tool/route/view
registries (phases 05-07), the HealthMonitor and its automatic restarts
(phase 10), the subprocess mode (03-05).
"""

from __future__ import annotations

from orbit.core.plugins.lifecycle.machine import (
    ALLOWED_TRANSITIONS,
    IllegalTransitionError,
    assert_transition,
    is_allowed,
)
from orbit.core.plugins.lifecycle.manager import (
    IllegalTransitionRefused,
    LifecycleError,
    LifecycleManager,
    LifecycleReconciliationGap,
    LifecycleTransitionFailed,
    PluginLifecycleContext,
    PluginUnloadedError,
    TransitionHandle,
    TransitionInProgressError,
    TransitionRefusedWhileStopping,
)
from orbit.core.plugins.lifecycle.registrations import (
    ActivationLedger,
    ActivationLedgerError,
    DuplicateRegistrationError,
    LedgerClosedError,
    PluginRegistration,
)
from orbit.core.plugins.lifecycle.timeouts import (
    DEFAULT_TIMEOUTS,
    FORCED_STOP_GRACE_SECONDS,
    LifecycleTimeouts,
    TimeoutPolicy,
)

__all__ = [
    "ALLOWED_TRANSITIONS",
    "DEFAULT_TIMEOUTS",
    "FORCED_STOP_GRACE_SECONDS",
    "ActivationLedger",
    "ActivationLedgerError",
    "DuplicateRegistrationError",
    "IllegalTransitionError",
    "IllegalTransitionRefused",
    "LedgerClosedError",
    "LifecycleError",
    "LifecycleManager",
    "LifecycleReconciliationGap",
    "LifecycleTimeouts",
    "LifecycleTransitionFailed",
    "PluginLifecycleContext",
    "PluginRegistration",
    "PluginUnloadedError",
    "TimeoutPolicy",
    "TransitionHandle",
    "TransitionInProgressError",
    "TransitionRefusedWhileStopping",
    "assert_transition",
    "is_allowed",
]
