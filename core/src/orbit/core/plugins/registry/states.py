"""Plugin state model of the PluginRegistry (prompt 02-02, arch. 06 §1).

Three families of states:

- **persistent** (arch. 06 §1.1): durable, they survive an Orbit restart and
  are the states an administrator sees — ``Absent``, ``Installed``,
  ``InstalledInvalid``, ``Disabled``, ``Active``, ``Paused`` and
  ``UninstalledData`` (folder removed, data kept — DEC-V17);
- **transient** (arch. 06 §1.2): always bounded by a lifecycle transition
  (and, from prompt 02-04, by a timeout); they never survive a restart — at
  startup the registry resolves every residual transient state to a
  documented stable state so that a crash during a transition never leaves a
  ghost "starting" plugin (prompt 02-02 §12);
- **failure** (arch. 06 §1.2): ``Failed`` is a *stable* state (the cause is
  kept until an action: retry, disable, uninstall); ``Degraded`` describes an
  active plugin with failing capabilities, so a residual ``Degraded`` is also
  resolved at startup (nothing is active after a restart).

This module carries the model only: the transition legality rules are the
LifecycleManager's state machine (prompt 02-04) and are deliberately **not**
implemented here.
"""

from __future__ import annotations

from enum import StrEnum

__all__ = [
    "FAILURE_STATES",
    "PERSISTENT_STATES",
    "RESIDUAL_TRANSIENT_RESOLUTION",
    "TRANSIENT_STATES",
    "PluginState",
]


class PluginState(StrEnum):
    """Every plugin state of arch. 06 §1 (persistent, transient, failure)."""

    # --- Persistent states (arch. 06 §1.1) ---------------------------------
    #: The plugin does not exist for Orbit (never stored in the registry:
    #: ``Absent`` is represented by the absence of a row).
    ABSENT = "absent"
    #: Validated folder, registered, **not loaded** (DEC-V10: zero capability
    #: exposed).
    INSTALLED = "installed"
    #: Folder present but manifest/structure invalid; a readable cause is
    #: kept (arch. 08 §3).
    INSTALLED_INVALID = "installed_invalid"
    #: Installed, activable, deliberately stopped — a durable administration
    #: decision that survives restarts (arch. 06 §1.3).
    DISABLED = "disabled"
    #: In service: capabilities exposed, API answering, events published.
    ACTIVE = "active"
    #: Paused: useful work suspended, capabilities unavailable, resources
    #: kept; resumed by Resume (arch. 06 §1.1).
    PAUSED = "paused"
    #: Folder removed, data kept (DEC-V17, arch. 08 §6) — written by the
    #: installation pipeline (prompt 02-05).
    UNINSTALLED_DATA = "uninstalled_data"

    # --- Transient states (arch. 06 §1.2) ----------------------------------
    LOADING = "loading"  #: Initialize in progress.
    STARTING = "starting"  #: Start in progress.
    STOPPING = "stopping"  #: Stop in progress.
    PAUSING = "pausing"  #: Pause transition in progress.
    RESUMING = "resuming"  #: Resume transition in progress.
    UNLOADING = "unloading"  #: Module unload in progress.

    # --- Failure states (arch. 06 §1.2) ------------------------------------
    #: Last transition failed; the cause is kept until an action (retry,
    #: disable, uninstall). Stable state.
    FAILED = "failed"
    #: Active with failing capabilities (health checks in error, arch. 16).
    DEGRADED = "degraded"


#: Durable states (survive an Orbit restart). ``Absent`` is the absence of a
#: row but belongs to the documented persistent model (arch. 06 §1.1).
PERSISTENT_STATES: frozenset[PluginState] = frozenset(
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

#: States always bounded by a transition (and by a timeout from prompt 02-04);
#: they are resolved at startup when found residual in the base.
TRANSIENT_STATES: frozenset[PluginState] = frozenset(
    {
        PluginState.LOADING,
        PluginState.STARTING,
        PluginState.STOPPING,
        PluginState.PAUSING,
        PluginState.RESUMING,
        PluginState.UNLOADING,
    }
)

#: ``Failed`` (stable, cause kept until action) and ``Degraded`` (active with
#: failing capabilities).
FAILURE_STATES: frozenset[PluginState] = frozenset({PluginState.FAILED, PluginState.DEGRADED})


def _resolutions() -> dict[PluginState, tuple[PluginState, str]]:
    """Build the post-crash resolution policy (arch. 06 §1.2 example).

    Principle: a residual transient resolves to the durable state that
    reflects what is *actually* on disk after a crash — never an assumed
    running/loaded state:

    - a plugin being loaded/started/stopped/unloaded is, after a restart, a
      validated folder that is not loaded → ``Installed``;
    - a plugin being paused or resumed keeps its durable pause decision
      (``Paused``): after a restart nothing runs anyway, and a Pause is an
      administration-grade durable state (arch. 06 §1.3).
    """
    installed_reason = (
        "Residual transient state '{state}' resolved to 'installed' at startup: "
        "the previous Orbit run was interrupted during a lifecycle transition "
        "(arch. 06 §1.2); the folder is treated as installed and not loaded"
    )
    paused_reason = (
        "Residual transient state '{state}' resolved to 'paused' at startup: "
        "the previous Orbit run was interrupted during a pause/resume "
        "transition (arch. 06 §1.2); nothing runs after a restart, the "
        "durable pause decision is kept"
    )
    return {
        PluginState.LOADING: (
            PluginState.INSTALLED,
            installed_reason.format(state="loading"),
        ),
        PluginState.STARTING: (
            PluginState.INSTALLED,
            installed_reason.format(state="starting"),
        ),
        PluginState.STOPPING: (
            PluginState.INSTALLED,
            installed_reason.format(state="stopping"),
        ),
        PluginState.UNLOADING: (
            PluginState.INSTALLED,
            installed_reason.format(state="unloading"),
        ),
        PluginState.PAUSING: (PluginState.PAUSED, paused_reason.format(state="pausing")),
        PluginState.RESUMING: (PluginState.PAUSED, paused_reason.format(state="resuming")),
        # Degraded describes an active plugin (arch. 06 §1.2): after a
        # restart nothing is active, so a residual Degraded is a ghost too.
        PluginState.DEGRADED: (
            PluginState.INSTALLED,
            installed_reason.format(state="degraded"),
        ),
    }


#: Resolution of every residual non-stable state at startup (transient states
#: plus ``Degraded``): target stable state and the journalised cause of the
#: resolution. ``Failed`` is NOT in this mapping — it is a stable state whose
#: cause is kept until an action (arch. 06 §1.2).
RESIDUAL_TRANSIENT_RESOLUTION: dict[PluginState, tuple[PluginState, str]] = _resolutions()
