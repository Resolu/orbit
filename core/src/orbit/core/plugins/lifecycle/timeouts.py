"""Reference and per-plugin lifecycle timeouts (prompt 02-04, arch. 06 §4).

The defaults mirror the reference table of arch. 06 §4:

| Operation        | Default | Configurable |
|------------------|---------|--------------|
| Initialize       | 30 s    | per plugin   |
| Start            | 60 s    | per plugin   |
| Pause / Resume   | 15 s    | per plugin   |
| Stop (graceful)  | 20 s    | per plugin   |
| Stop (forced)    | +10 s then abandon | no |

The forced-stop grace (``+10 s``) is documented as
:data:`FORCED_STOP_GRACE_SECONDS` but is **not** awaited in v1: an in-process
plugin whose ``on_stop`` timed out cannot be interrupted from the Core
(documented Python limitation, arch. 06 §3.2) — the forced stop journalises
the incident and marks the stop ungraceful immediately, and the grace will
become meaningful with the subprocess mode (prompt 03-05).

Per-plugin configuration: the values come from the configuration mechanism of
prompt 01-04 — the global ``[plugins] stop_timeout_seconds`` and the
Core-reserved keys ``[plugins.overrides.<id>] {initialize,start,pause,resume,
stop}_timeout_seconds`` (see :meth:`TimeoutPolicy.for_plugin`). Values are
strictly positive seconds, capped at one hour by the configuration schema
(CFG-001).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final

__all__ = [
    "DEFAULT_TIMEOUTS",
    "FORCED_STOP_GRACE_SECONDS",
    "LifecycleTimeouts",
    "TimeoutPolicy",
]

#: Grace of the forced stop after a graceful-stop timeout (arch. 06 §4:
#: ``+10 s puis abandon``). Not awaited in v1 (see module docstring).
FORCED_STOP_GRACE_SECONDS: Final[float] = 10.0


@dataclass(frozen=True)
class LifecycleTimeouts:
    """The five configurable transition timeouts of a plugin (seconds).

    The forced-stop grace is intentionally absent: it is not configurable
    (arch. 06 §4) and is not awaited in v1 (see module docstring).
    """

    #: ``on_initialize`` timeout (default 30 s, arch. 06 §4).
    initialize: float = 30.0
    #: ``on_start`` timeout (default 60 s).
    start: float = 60.0
    #: ``on_pause`` timeout (default 15 s).
    pause: float = 15.0
    #: ``on_resume`` timeout (default 15 s).
    resume: float = 15.0
    #: Graceful ``on_stop`` timeout (default 20 s).
    stop: float = 20.0

    def __post_init__(self) -> None:
        for name in ("initialize", "start", "pause", "resume", "stop"):
            value = getattr(self, name)
            if value <= 0:
                msg = f"Timeout {name!r} must be strictly positive (got {value!r})"
                raise ValueError(msg)


#: The reference defaults of arch. 06 §4.
DEFAULT_TIMEOUTS: Final[LifecycleTimeouts] = LifecycleTimeouts()


@dataclass(frozen=True)
class TimeoutPolicy:
    """Resolution of the per-plugin lifecycle timeouts.

    Args:
        defaults: Timeouts applied to every plugin without a specific entry.
        per_plugin: Optional per-plugin timeouts (mapping ``plugin_id →
            LifecycleTimeouts``); this is the programmatic wiring point — the
            configuration-driven overrides are resolved on top by the
            LifecycleManager when it is wired with a ConfigurationManager
            (mechanism of prompt 01-04).
    """

    defaults: LifecycleTimeouts = DEFAULT_TIMEOUTS
    per_plugin: Mapping[str, LifecycleTimeouts] = field(
        default_factory=lambda: MappingProxyType({})
    )

    def __post_init__(self) -> None:
        for plugin_id, timeouts in self.per_plugin.items():
            if not plugin_id or not isinstance(plugin_id, str):
                msg = "TimeoutPolicy per-plugin keys must be non-empty plugin ids"
                raise ValueError(msg)
            if not isinstance(timeouts, LifecycleTimeouts):
                msg = f"TimeoutPolicy per-plugin entry for {plugin_id!r} is not a LifecycleTimeouts"
                raise ValueError(msg)

    def for_plugin(self, plugin_id: str) -> LifecycleTimeouts:
        """Return the timeouts of ``plugin_id`` (its entry, else the defaults)."""
        return self.per_plugin.get(plugin_id, self.defaults)
