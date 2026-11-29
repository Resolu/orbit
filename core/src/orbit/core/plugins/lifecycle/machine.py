"""State machine of the plugin lifecycle (prompt 02-04, arch. 06 §2).

This module carries the **transition legality table** of arch. 06 §2 and the
LC-001 gate primitives; the orchestration of the sequences (Activate, Stop,
Pause, ...) belongs to :mod:`orbit.core.plugins.lifecycle.manager`, the only
component allowed to mutate plugin states (LC-002, CORE-002).

Edges beyond the mermaid diagram of arch. 06 §2 (documented refinements, each
implied by the documented sequences):

- ``Disabled → Loading`` — ``activate`` from ``Disabled`` passes through the
  same Load → Initialize → Start sequence (arch. 06 §3.3);
- ``Stopping → Disabled`` — ``deactivate`` is Stop + Unload + the durable
  ``Disabled`` state (arch. 06 §1.3/§5, LC-007);
- ``Stopping → Unloading`` and ``Unloading → Disabled`` — the Stop sequence
  always ends with the Unload step (arch. 06 §3.1), whatever the final state;
- ``Unloading → Failed`` — a failed unload journals an incident; the plugin
  must not be left in the transient ``Unloading`` state (LC-003);
- every transient state may fail to ``Failed`` (arch. 06 §6 table);
- ``Failed → Installed`` (reset after correction) and ``Failed → Disabled``
  (forced disable) are the two documented exits of the stable ``Failed``
  state (arch. 06 §2, prompt 02-04 task 11).

Edges intentionally **not** driven by this prompt: ``Absent → Installed`` /
``Absent → InstalledInvalid`` / ``* → Absent`` / ``Absent →
UninstalledData`` belong to the installation pipeline (prompt 02-05), which
registers/unregisters plugins in the PluginRegistry. They are part of the
table so that the machine is complete against arch. 06 §2, and the
LifecycleManager refuses them (its operations never target these edges).
``Degraded`` is represented but terminal here: only the HealthMonitor
(phase 10) feeds and leaves it.
"""

from __future__ import annotations

from orbit.core.plugins.registry.states import PluginState

__all__ = [
    "ALLOWED_TRANSITIONS",
    "IllegalTransitionError",
    "LifecycleMachineError",
    "assert_transition",
    "is_allowed",
]


class LifecycleMachineError(RuntimeError):
    """Base class of the state-machine errors."""


class IllegalTransitionError(LifecycleMachineError):
    """A transition not listed by the arch. 06 §2 diagram was requested."""

    def __init__(self, current: PluginState, target: PluginState) -> None:
        super().__init__(
            f"Illegal plugin transition {current.value!r} -> {target.value!r}: "
            "only the transitions of the arch. 06 §2 diagram are allowed"
        )
        self.current = current
        self.target = target


def _edges(*targets: PluginState) -> frozenset[PluginState]:
    return frozenset(targets)


#: The transition table of arch. 06 §2 (plus the documented refinements of
#: this module's docstring). Keys are source states.
ALLOWED_TRANSITIONS: dict[PluginState, frozenset[PluginState]] = {
    # --- Edges driven by the installation pipeline (prompt 02-05) ---------
    PluginState.ABSENT: _edges(
        PluginState.INSTALLED,
        PluginState.INSTALLED_INVALID,
        PluginState.UNINSTALLED_DATA,  # purge refused/retarded (DEC-V17)
    ),
    PluginState.INSTALLED_INVALID: _edges(PluginState.INSTALLED),
    # --- Durable states (LifecycleManager + pipeline) ----------------------
    PluginState.INSTALLED: _edges(
        PluginState.LOADING,  # activate (Load step)
        PluginState.DISABLED,  # disable (no code loaded yet)
        PluginState.UNLOADING,  # explicit unload of a residual instance
        PluginState.ABSENT,  # uninstall (pipeline, prompt 02-05)
    ),
    PluginState.DISABLED: _edges(
        PluginState.LOADING,  # activate (same Load → Initialize → Start)
        PluginState.ABSENT,  # uninstall (pipeline, prompt 02-05)
    ),
    # --- Transient states, success and failure exits (arch. 06 §2/§6) -----
    PluginState.ACTIVE: _edges(PluginState.PAUSING, PluginState.STOPPING),
    PluginState.LOADING: _edges(PluginState.STARTING, PluginState.FAILED),
    PluginState.STARTING: _edges(PluginState.ACTIVE, PluginState.FAILED),
    PluginState.STOPPING: _edges(
        PluginState.INSTALLED,  # stop ok (then Unload — diagram edge)
        PluginState.UNLOADING,  # graceful or forced, the Unload step follows
        PluginState.DISABLED,  # deactivate without an Unload step (no instance)
        PluginState.FAILED,  # stop failed after the forced stop (arch. 06 §6)
    ),
    PluginState.PAUSING: _edges(PluginState.PAUSED, PluginState.FAILED),
    PluginState.PAUSED: _edges(PluginState.ACTIVE, PluginState.RESUMING, PluginState.STOPPING),
    PluginState.RESUMING: _edges(PluginState.ACTIVE, PluginState.FAILED),
    PluginState.UNLOADING: _edges(
        PluginState.INSTALLED,  # unload ok
        PluginState.DISABLED,  # deactivate ends on the durable Disabled state
        PluginState.FAILED,  # unload failed (residual references, §3.2)
    ),
    # --- Failure state: stable, two documented exits (arch. 06 §2) --------
    PluginState.FAILED: _edges(
        PluginState.INSTALLED,  # reset (after correction/timeout)
        PluginState.DISABLED,  # forced disable
    ),
    # --- Terminal at this phase -------------------------------------------
    #: ``Degraded`` is fed and left by the HealthMonitor only (phase 10).
    PluginState.DEGRADED: frozenset(),
    #: ``UninstalledData`` is left by the explicit purge only (pipeline).
    PluginState.UNINSTALLED_DATA: frozenset(),
}


def is_allowed(current: PluginState, target: PluginState) -> bool:
    """Whether the edge ``current → target`` is listed by the state machine."""
    return target in ALLOWED_TRANSITIONS.get(current, frozenset())


def assert_transition(current: PluginState, target: PluginState) -> None:
    """Raise :class:`IllegalTransitionError` when the edge is not listed.

    Raises:
        IllegalTransitionError: The transition is outside the arch. 06 §2
            diagram (plus the documented refinements).
    """
    if not is_allowed(current, target):
        raise IllegalTransitionError(current, target)
