"""PluginManager — the administration facade of the plugin system
(prompt 02-06, arch. 03 §1/§8).

Admin-only surface (UI/CLI, never a plugin — ARCH-002): see
:mod:`orbit.core.plugins.manager.manager`.
"""

from __future__ import annotations

from orbit.core.plugins.manager.manager import (
    DEFAULT_OPERATION_TIMEOUT_SECONDS,
    IPluginManager,
    PluginManager,
)
from orbit.core.plugins.manager.results import (
    EventDigest,
    PluginDiagnostics,
    Result,
    ResultCode,
    TransitionSnapshot,
)

__all__ = [
    "DEFAULT_OPERATION_TIMEOUT_SECONDS",
    "EventDigest",
    "IPluginManager",
    "PluginDiagnostics",
    "PluginManager",
    "Result",
    "ResultCode",
    "TransitionSnapshot",
]
