"""Subprocess resource limits (prompt 03-05, arch. 16 §6, ARCH-007).

The limits are applied in a POSIX ``preexec_fn`` so the Host Agent starts with
them already in force. Nothing is simulated on platforms that lack the
mechanism: each requested-but-unavailable limit is reported in
``SubprocessHandle.limits_unavailable`` and documented in
:data:`~orbit.core.runtime.model.PLATFORM_LIMIT_NOTE`.

In-process plugins get **no** per-plugin limit (arch. 16 §6, RT-006): this
module is only called by the RuntimeManager at subprocess spawn.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Final

from orbit.core.runtime.model import RuntimeLimits

__all__ = ["apply_preexec_limits", "build_preexec", "supported_limits"]

try:  # POSIX only (ARCH-007: no silent simulation on Windows)
    import resource as _resource
except ImportError:  # pragma: no cover - Windows path
    _resource = None  # type: ignore[assignment]


#: Mechanisms present in this interpreter, for diagnostics/reporting.
SUPPORTED_POSIX: Final[tuple[str, ...]] = tuple(
    name
    for name in ("RLIMIT_AS", "RLIMIT_NOFILE", "RLIMIT_NPROC")
    if _resource is not None and hasattr(_resource, name)
)


def supported_limits() -> tuple[str, ...]:
    """Names of the POSIX rlimits this platform can actually set."""
    return SUPPORTED_POSIX


def _requested_names(limits: RuntimeLimits) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Partition the requested mechanisms into applied and unavailable names."""
    applied: list[str] = []
    unavailable: list[str] = []
    if not limits.configured:
        return (), ()
    candidates = (
        ("RLIMIT_AS", limits.memory_mb is not None, hasattr(_resource, "RLIMIT_AS")),
        ("RLIMIT_NOFILE", limits.max_open_files is not None, hasattr(_resource, "RLIMIT_NOFILE")),
        ("RLIMIT_NPROC", limits.max_processes is not None, hasattr(_resource, "RLIMIT_NPROC")),
        ("nice", limits.cpu_nice is not None, hasattr(os, "nice")),
    )
    for name, requested, present in candidates:
        if requested:
            (applied if present else unavailable).append(name)
    return tuple(applied), tuple(unavailable)


def apply_preexec_limits(limits: RuntimeLimits) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return the applied/unavailable names for one spawn (ARCH-007)."""
    if _resource is None:
        requested = (
            ("RLIMIT_AS", limits.memory_mb is not None),
            ("RLIMIT_NOFILE", limits.max_open_files is not None),
            ("RLIMIT_NPROC", limits.max_processes is not None),
            ("nice", limits.cpu_nice is not None),
        )
        return (), tuple(name for name, asked in requested if asked)
    return _requested_names(limits)


def build_preexec(limits: RuntimeLimits) -> Callable[[], None]:
    """Build the child-side closure executed before ``exec``."""
    if _resource is None or not limits.configured:

        def _noop() -> None:
            return None

        return _noop

    def _preexec() -> None:
        if limits.cpu_nice is not None and hasattr(os, "nice"):
            os.nice(limits.cpu_nice)
        if limits.memory_mb is not None and hasattr(_resource, "RLIMIT_AS"):
            ceiling = limits.memory_mb * 1024 * 1024
            _resource.setrlimit(_resource.RLIMIT_AS, (ceiling, ceiling))
        if limits.max_open_files is not None and hasattr(_resource, "RLIMIT_NOFILE"):
            ceiling = limits.max_open_files
            _resource.setrlimit(_resource.RLIMIT_NOFILE, (ceiling, ceiling))
        if limits.max_processes is not None and hasattr(_resource, "RLIMIT_NPROC"):
            ceiling = limits.max_processes
            _resource.setrlimit(_resource.RLIMIT_NPROC, (ceiling, ceiling))

    return _preexec
