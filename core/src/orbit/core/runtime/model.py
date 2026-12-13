"""Data model of the Core RuntimeManager (prompt 03-05, arch. 09 §3).

The RuntimeManager owns the satellite processes only: this module carries the
handles, statuses and termination reports exchanged with the LifecycleManager.
It never resolves dependencies and never executes a plugin: the venv is
prepared by the installation pipeline (arch. 08 §5) and the plugin code runs in
the SDK Host Agent (arch. 09 §4).

The public surface is intentionally small (arch. 09 §3):
``spawn`` → :class:`SubprocessHandle`, ``terminate`` →
:class:`TerminationReport`, ``status`` → :class:`SubprocessStatus`.  The handle
carries the authenticated IPC connection so the LifecycleManager can drive the
identical lifecycle dialogue in-process and subprocess without knowing the
transport (ARCH-002).
"""

from __future__ import annotations

import math
import os
import signal
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal

from orbit.ipc.connection import IpcConnection

if TYPE_CHECKING:
    from orbit.core.runtime.ipc_bridge import HostAgentBridge

__all__ = [
    "PluginIdentity",
    "ProcessExit",
    "RuntimeLimits",
    "SubprocessHandle",
    "SubprocessStatus",
    "TerminationReport",
]

#: Keys of ``[plugins.overrides.<id>]`` driving the subprocess rlimits.  They
#: are Core-reserved exactly like the lifecycle timeout keys (arch. 15 §2.2).
RLIMIT_MEMORY_MB: Final[str] = "rlimit_memory_mb"
RLIMIT_CPU_NICE: Final[str] = "rlimit_cpu_nice"
RLIMIT_NOFILE: Final[str] = "rlimit_nofile"
RLIMIT_NPROC: Final[str] = "rlimit_nproc"

#: Honest platform note (ARCH-007): ``resource``-based limits are POSIX only.
#: ``RLIMIT_NPROC`` is ignored for root on Linux and is not enforced at all on
#: macOS; a nice value is advisory, not a hard CPU quota.  Windows gets no
#: simulated limit — the absence is reported instead.
PLATFORM_LIMIT_NOTE: Final[str] = (
    "rlimits are applied with the POSIX resource module when available "
    "(RLIMIT_AS, RLIMIT_NOFILE, RLIMIT_NPROC, nice). Linux RLIMIT_NPROC is "
    "not enforced for root and macOS does not enforce it; nice is advisory, "
    "not a cgroup CPU quota. On Windows no equivalent is simulated (ARCH-007)."
)


@dataclass(frozen=True, slots=True)
class PluginIdentity:
    """Authenticated identity passed to the spawned Host Agent (RT-003,
    DEC-P08).

    Attributes:
        plugin_id: Declared plugin identifier (the Host Agent checks it against
            the manifest at ``lifecycle/initialize``).
        instance_id: Unique activation/session instance identifier.
        token: Identity token given to ``python -m orbit.sdk.host``.
        session: IPC session identifier used on every message.
        plugin_dir: Folder of the plugin (the venv lives under its ``.orbit/``).
        manifest_path: Manifest passed on the CLI; defaults to
            ``plugin_dir/orbit.plugin.yaml``.
        peer_token: Token expected on the Core side. Defaults to ``token``; the
            explicit field exists so a mismatched peer can be tested without
            patching private IPC state.
    """

    plugin_id: str
    instance_id: str
    token: str = field(repr=False)
    session: str
    plugin_dir: Path
    manifest_path: Path | None = None
    peer_token: str | None = None

    @property
    def effective_manifest(self) -> Path:
        """Manifest path handed to the Host Agent CLI."""
        return self.manifest_path or self.plugin_dir / "orbit.plugin.yaml"

    @property
    def core_token(self) -> str:
        """Token the Core expects on the IPC channel."""
        return self.peer_token if self.peer_token is not None else self.token


@dataclass(frozen=True, slots=True)
class RuntimeLimits:
    """Resource limits applied at spawn, subprocess only (arch. 16 §6).

    ``None`` means "not applied"; the v1 defaults are deliberately absent
    rather than a guessed hard limit: the limits are PROPOSED in arch. 16 and
    must be configured explicitly per plugin.  ``PLATFORM_LIMIT_NOTE``
    documents what each platform actually enforces.

    Per-plugin overrides are Core-reserved keys of
    ``[plugins.overrides.<id>]``: ``rlimit_memory_mb``, ``rlimit_cpu_nice``,
    ``rlimit_nofile`` and ``rlimit_nproc``.
    """

    memory_mb: int | None = None
    cpu_nice: int | None = None
    max_open_files: int | None = None
    max_processes: int | None = None

    @classmethod
    def from_configuration(cls, plugin_id: str, configuration: Any | None) -> RuntimeLimits:
        """Resolve the defaults plus the Core-reserved per-plugin overrides."""
        if configuration is None:
            return cls()
        try:
            global_config = configuration.get_global()
            override = global_config.plugins.overrides.get(plugin_id)
        except Exception:  # pragma: no cover - defensive: never block a spawn
            return cls()
        if override is None:
            return cls()
        values = override.model_extra or {}
        return cls(
            memory_mb=values.get(RLIMIT_MEMORY_MB),
            cpu_nice=values.get(RLIMIT_CPU_NICE),
            max_open_files=values.get(RLIMIT_NOFILE),
            max_processes=values.get(RLIMIT_NPROC),
        )

    @property
    def configured(self) -> bool:
        """Whether at least one limit was requested."""
        return any(
            value is not None
            for value in (
                self.memory_mb,
                self.cpu_nice,
                self.max_open_files,
                self.max_processes,
            )
        )


@dataclass(frozen=True, slots=True)
class SubprocessStatus:
    """Snapshot of one satellite (arch. 09 §3 and arch. 16 §2).

    RSS and CPU are best-effort: they are read from ``/proc`` where available
    and are ``None`` elsewhere (no psutil dependency, no pretence).
    """

    plugin_id: str
    pid: int
    alive: bool
    up_since: datetime
    rss_bytes: int | None = None
    cpu_percent: float | None = None
    limits_applied: tuple[str, ...] = ()
    limits_unavailable: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ProcessExit:
    """Structured observation of a process exit (arch. 16 §2/§9)."""

    plugin_id: str
    pid: int
    exit_code: int | None
    signal: int | None
    reason: Literal["clean", "exit", "signal"]

    @property
    def description(self) -> str:
        """Readable cause for logs and incident payloads."""
        if self.reason == "signal":
            name = signal.Signals(self.signal).name if self.signal else "unknown"
            return f"terminated by signal {name}"
        if self.reason == "clean":
            return "exited cleanly"
        return f"exited with code {self.exit_code}"

    def to_details(self) -> dict[str, Any]:
        """JSON-ready details attached to the ``process_killed`` incident."""
        return {
            "plugin_id": self.plugin_id,
            "pid": self.pid,
            "exit_code": self.exit_code,
            "signal": self.signal,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class TerminationReport:
    """Result of ``terminate``: grace vs force, signals and reaping."""

    plugin_id: str
    pid: int
    graceful: bool
    forced: bool
    exit_code: int | None
    signal: int | None
    duration_seconds: float
    process_group_signalled: bool = False


@dataclass(slots=True)
class SubprocessHandle:
    """Ownership handle of one Host Agent process.

    The RuntimeManager creates it; the LifecycleManager drives it over IPC and
    may install observers for registrations and unexpected exits.  The process
    itself is never re-parented to another component (CORE-001).
    """

    plugin_id: str
    process: subprocess.Popen[bytes]
    connection: IpcConnection
    started_at: datetime
    limits_applied: tuple[str, ...] = ()
    limits_unavailable: tuple[str, ...] = ()
    registration_observer: Callable[[Mapping[str, Any]], Any] | None = None
    exit_observer: Callable[[ProcessExit], None] | None = None
    bridge: HostAgentBridge | None = None
    registrations: dict[str, str] = field(default_factory=dict)
    expected_exit: bool = False
    terminated: bool = False
    stderr_buffer: deque[str] = field(default_factory=lambda: deque(maxlen=50))
    _serve_thread: threading.Thread | None = None
    _last_cpu_ticks: int | None = None
    _last_cpu_time: float = field(default_factory=time.monotonic)

    @property
    def pid(self) -> int:
        """Operating-system process identifier."""
        return self.process.pid

    @property
    def alive(self) -> bool:
        """Whether the process has not been reaped yet."""
        return self.process.poll() is None

    def request(self, method: str, params: Mapping[str, Any], *, timeout_ms: int) -> Any:
        """Send one bounded IPC request (blocking; call from a worker thread)."""
        return self.connection.request(method, params, timeout_ms=timeout_ms)

    def notify(self, method: str, params: Mapping[str, Any]) -> None:
        """Send one IPC notification (blocking; call from a worker thread)."""
        self.connection.notify(method, params)

    def close_stdin(self) -> None:
        """Close the agent's stdin — the documented graceful-exit trigger."""
        stdin = self.process.stdin
        if stdin is not None and not stdin.closed:
            with suppress(OSError):  # pragma: no cover - process already gone
                stdin.close()

    def rss_bytes(self) -> int | None:
        """Resident set size from ``/proc`` when the platform exposes it."""
        statm = Path(f"/proc/{self.pid}/statm")
        try:
            fields = statm.read_text(encoding="utf-8").split()
        except (OSError, ValueError):
            return None
        if len(fields) < 2:
            return None
        try:
            return int(fields[1]) * os.sysconf("SC_PAGE_SIZE")
        except (ValueError, OSError):
            return None

    def cpu_percent(self) -> float | None:
        """CPU usage since the previous sample from ``/proc`` (best-effort)."""
        stat = Path(f"/proc/{self.pid}/stat")
        try:
            content = stat.read_text(encoding="utf-8")
        except OSError:
            return None
        try:
            fields = content[content.rfind(")") + 2 :].split()
            ticks = int(fields[11]) + int(fields[12])
        except (IndexError, ValueError):
            return None
        now = time.monotonic()
        previous = self._last_cpu_ticks
        elapsed = now - self._last_cpu_time
        self._last_cpu_ticks = ticks
        self._last_cpu_time = now
        if previous is None or elapsed <= 0:
            return 0.0
        clocks = os.sysconf("SC_CLK_TCK") or 100
        percent = (ticks - previous) / clocks / elapsed * 100.0
        if not math.isfinite(percent):  # pragma: no cover - defensive
            return None
        return max(0.0, percent)
