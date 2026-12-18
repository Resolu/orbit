"""Satellite-process ownership of the Orbit Core (prompt 03-05).

Public Core-internal surface: :class:`~orbit.core.runtime.manager.RuntimeManager`,
its :class:`~orbit.core.runtime.protocol.IRuntimeManager` contract and the data
model of :mod:`orbit.core.runtime.model`. No plugin imports this package.
"""

from __future__ import annotations

from orbit.core.runtime.manager import (
    RuntimeManager,
    RuntimeManagerError,
    RuntimeSpawnError,
    VenvNotPreparedError,
)
from orbit.core.runtime.model import (
    PluginIdentity,
    ProcessExit,
    RuntimeLimits,
    SubprocessHandle,
    SubprocessStatus,
    TerminationReport,
)
from orbit.core.runtime.protocol import IRuntimeManager

__all__ = [
    "IRuntimeManager",
    "PluginIdentity",
    "ProcessExit",
    "RuntimeLimits",
    "RuntimeManager",
    "RuntimeManagerError",
    "RuntimeSpawnError",
    "SubprocessHandle",
    "SubprocessStatus",
    "TerminationReport",
    "VenvNotPreparedError",
]
