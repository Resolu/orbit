"""Internal Core interface of the satellite-process owner (arch. 03 §1).

``IRuntimeManager`` is deliberately narrow: spawn, terminate, status.  It owns
the Host Agent processes and their authenticated IPC channel; dependency
resolution belongs to the installation pipeline (DEC-V05) and lifecycle
transitions to the LifecycleManager (LC-002).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from orbit.core.manifest.model import PluginManifest
from orbit.core.runtime.model import (
    PluginIdentity,
    RuntimeLimits,
    SubprocessHandle,
    SubprocessStatus,
    TerminationReport,
)

__all__ = ["IRuntimeManager"]


@runtime_checkable
class IRuntimeManager(Protocol):
    """Contract consumed by the LifecycleManager (no SDK plugin sees it)."""

    async def spawn(
        self,
        manifest: PluginManifest,
        data_dir: object,
        identity: PluginIdentity,
        *,
        limits: RuntimeLimits | None = None,
    ) -> SubprocessHandle:
        """Start one Host Agent in its verified plugin venv."""
        ...

    async def terminate(self, handle: SubprocessHandle, grace: float) -> TerminationReport:
        """Close stdin, grant ``grace`` seconds, then kill the process group."""
        ...

    def status(self, plugin_id: str) -> SubprocessStatus | None:
        """Return the current process snapshot, or ``None`` when unknown."""
        ...
