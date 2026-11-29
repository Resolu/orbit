"""LoggingSystem of the Orbit Core (prompt 01-05, arch. 03 §6,
``ILoggingSystem``).

Responsibility (CORE-001): centralised configuration of the standard-library
``logging`` — a **JSON-structured file handler** writing to
``<orbit-home>/logs/orbit.log``, a **human-readable console handler**, and the
hierarchical logger namespaces ``orbit.core.<component>`` /
``orbit.plugins.<id>`` with correlation fields (see
:mod:`orbit.core.logging.context`). Stdlib only, with internal formatters
(choice confirmed by the commanditaire on 2026-11-29; arch. 02 §5 marked the
option PROPOSED — no third-party logging dependency).

**Rotation and retention** (prompt 01-05 §5.4): rotation is **size-based**
(deterministic disk bounds: ``max_bytes`` per file, ``backup_count`` rotated
files — default 10 MiB times 5); retention is **age-based**
(``logs.retention_days``, arch. 15 §2.1, default 14): rotated files older than
the retention are purged at startup and after every rotation, and every purge
is journaled (prompt 01-05 §5.4: « purges journalisées »).

**Levels**: the global level comes from the ``[logs]`` section of the
configuration (passed by the bootstrap); per-component and per-plugin levels
are set through :meth:`set_level` (the ``[logs]`` schema of arch. 15 §2.1 has
no per-logger keys at v1 — see the prompt 01-05 report).

**NOT the AuditLog** (arch. 12 §7): these logs are *diagnostic and rotating* —
entries may be rotated out and purged. The AuditLog (phase 05, prompt 05-01)
is a separate, **append-only proof** system; this component deliberately
provides no audit mode, no tamper-evidence and no export.

**Concurrency**: handlers are the stdlib thread-safe handlers (per-emit lock);
the file handler performs synchronous writes on the calling thread (executor
threads of 01-02 and the asyncio loop both go through the same locked
``StreamHandler``/``RotatingFileHandler`` emit path, DEC-P02).
"""

from __future__ import annotations

import logging
import re
import sys
import time
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path

from orbit.core.defaults import (
    DEFAULT_LOG_BACKUP_COUNT,
    DEFAULT_LOG_LEVEL,
    DEFAULT_LOG_MAX_BYTES,
    DEFAULT_LOG_RETENTION_DAYS,
)
from orbit.core.logging import context
from orbit.core.logging.formatters import (
    CONSOLE_STREAM,
    ConsoleLogFormatter,
    StructuredJsonFormatter,
)
from orbit.core.logging.redaction import SHARED_REDACTOR
from orbit.core.paths import OrbitPaths
from orbit.core.services import Service

__all__ = [
    "DEFAULT_LOG_BACKUP_COUNT",
    "DEFAULT_LOG_MAX_BYTES",
    "LOGS_DIR_NAME",
    "LOG_FILE_NAME",
    "VALID_LOG_LEVELS",
    "LoggingSystem",
    "LoggingSystemError",
]

#: Subdirectory of ``ORBIT_HOME`` holding the log files.
LOGS_DIR_NAME: str = "logs"

#: Active log file (rotated files are ``orbit.log.1``, ``orbit.log.2``, ...).
LOG_FILE_NAME: str = "orbit.log"

#: Valid level names, aligned with the configuration schema (arch. 15 §2.1).
VALID_LOG_LEVELS: dict[str, int] = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
    "critical": logging.CRITICAL,
}

#: Valid plugin identifiers (arch. 05 §3, same rule as the ConfigurationManager).
_PLUGIN_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")

_LEVEL_NAMES = frozenset(VALID_LOG_LEVELS)


class LoggingSystemError(RuntimeError):
    """Raised on invalid LoggingSystem usage (bad logger name or level)."""


def _coerce_level(level: str) -> int:
    """Translate a level name into its stdlib value.

    Raises:
        LoggingSystemError: On an unknown level name.
    """
    numeric = VALID_LOG_LEVELS.get(level.lower())
    if numeric is None:
        msg = f"Unknown log level {level!r}: expected one of {sorted(_LEVEL_NAMES)}"
        raise LoggingSystemError(msg)
    return numeric


class _PurgingRotatingFileHandler(RotatingFileHandler):
    """Size-based rotation that runs a retention purge after each rollover.

    The purge callback must never break logging: a failure is written to
    stderr (the logging system itself is unavailable by hypothesis here) and
    swallowed deliberately — containment, prompt 01-05 §8.
    """

    def __init__(
        self,
        filename: Path,
        *,
        max_bytes: int,
        backup_count: int,
        purge: Callable[[], int],
    ) -> None:
        super().__init__(
            filename,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        self._purge = purge

    def doRollover(self) -> None:
        super().doRollover()
        try:
            self._purge()
        except Exception as error:
            sys.stderr.write(f"orbit logging: retention purge failed: {error}\n")


class LoggingSystem(Service):
    """Centralised logging configuration of the Core (``ILoggingSystem``).

    Registered **first** in the service registry (prompt 01-05 §5.9: the
    LoggingSystem is initialised before every other component, so the
    bootstrap and component logs of 01-02 flow through it). Obtaining a
    logger goes through this component (or through the module helpers
    :func:`orbit.core.logging.context.core_logger` /
    :func:`orbit.core.logging.context.plugin_logger`).
    """

    #: Logger used for the LoggingSystem's own journals (start, purges).
    _LOGGER_NAME = "orbit.core.logging"

    def __init__(
        self,
        paths: OrbitPaths,
        *,
        level: str = DEFAULT_LOG_LEVEL,
        retention_days: int = DEFAULT_LOG_RETENTION_DAYS,
        max_bytes: int = DEFAULT_LOG_MAX_BYTES,
        backup_count: int = DEFAULT_LOG_BACKUP_COUNT,
        console: bool = True,
    ) -> None:
        super().__init__("logging")
        self._level_name = level.lower()
        _coerce_level(self._level_name)
        if retention_days < 1:
            msg = "retention_days must be >= 1"
            raise LoggingSystemError(msg)
        if max_bytes < 1 or backup_count < 0:
            msg = "max_bytes must be >= 1 and backup_count >= 0"
            raise LoggingSystemError(msg)
        self._paths = paths
        self._retention_days = retention_days
        self._max_bytes = max_bytes
        self._backup_count = backup_count
        self._console = console
        self._root_logger = logging.getLogger(context.ORBIT_LOG_ROOT)
        self._logger = logging.getLogger(self._LOGGER_NAME)
        self._handlers: list[logging.Handler] = []
        self._file_handler: _PurgingRotatingFileHandler | None = None

    # --- Paths --------------------------------------------------------------

    @property
    def logs_dir(self) -> Path:
        """Directory holding the log files (``<orbit-home>/logs``)."""
        return self._paths.home / LOGS_DIR_NAME

    @property
    def log_file(self) -> Path:
        """Active log file (``<orbit-home>/logs/orbit.log``)."""
        return self.logs_dir / LOG_FILE_NAME

    # --- Service lifecycle ----------------------------------------------------

    async def start(self) -> None:
        """Install the handlers on the ``orbit`` root logger and purge.

        Idempotent-guarded: starting twice raises (state machine of the
        registry prevents it, but the guard keeps the component standalone).
        """
        if self._handlers:
            msg = "LoggingSystem is already started"
            raise LoggingSystemError(msg)
        try:
            self.logs_dir.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            msg = f"Cannot create the logs directory {self.logs_dir}: {error}"
            raise LoggingSystemError(msg) from error

        file_handler = _PurgingRotatingFileHandler(
            self.log_file,
            max_bytes=self._max_bytes,
            backup_count=self._backup_count,
            purge=self.purge_expired,
        )
        file_handler.setFormatter(StructuredJsonFormatter())
        self._handlers.append(file_handler)
        self._file_handler = file_handler

        if self._console:
            console_handler = logging.StreamHandler(CONSOLE_STREAM)
            console_handler.setFormatter(ConsoleLogFormatter())
            self._handlers.append(console_handler)

        self._root_logger.setLevel(VALID_LOG_LEVELS[self._level_name])
        correlation_filter = context.CorrelationFilter()
        for handler in self._handlers:
            handler.addFilter(correlation_filter)
            self._root_logger.addHandler(handler)
        # Initial retention pass, journaled through the just-installed handlers.
        self.purge_expired()
        self._logger.info(
            "Logging system started (file=%s, level=%s, retention_days=%d, "
            "max_bytes=%d, backup_count=%d)",
            self.log_file,
            self._level_name,
            self._retention_days,
            self._max_bytes,
            self._backup_count,
        )

    async def stop(self) -> None:
        """Remove and close the handlers; safe to call when never started.

        The shutdown itself is journaled **before** the handlers are removed:
        the LoggingSystem stops last (reverse order), so its final line closes
        the file with an explicit end-of-stream marker.
        """
        if self._handlers:
            self._logger.info("Logging system stopped (handlers removed)")
        for handler in self._handlers:
            self._root_logger.removeHandler(handler)
            handler.close()
        self._handlers.clear()
        self._file_handler = None

    # --- Retention ------------------------------------------------------------

    def purge_expired(self) -> int:
        """Delete rotated log files older than ``retention_days`` (journaled).

        The active file is never deleted. Returns the number of removed
        files; a purge that removed anything is journaled (prompt 01-05
        §5.4).
        """
        cutoff = self._now() - self._retention_days * 86_400
        removed = 0
        for candidate in sorted(self.logs_dir.glob(f"{LOG_FILE_NAME}*")):
            if candidate == self.log_file:
                continue
            try:
                if candidate.stat().st_mtime >= cutoff:
                    continue
                candidate.unlink()
                removed += 1
            except OSError:
                continue  # unreadable/undeletable leftover: skipped, not fatal
        if removed:
            self._logger.info(
                "Log retention purge: removed %d expired log file(s) (retention_days=%d)",
                removed,
                self._retention_days,
            )
        return removed

    def _now(self) -> float:
        """Current POSIX time (seam for tests)."""
        return time.time()

    # --- Logger API -----------------------------------------------------------

    def get_logger(self, name: str) -> logging.Logger:
        """Return the logger ``name`` if it belongs to an Orbit namespace.

        Valid names: ``orbit`` (root), ``orbit.core.<component>`` and
        ``orbit.plugins.<plugin_id>`` — the closed namespaces of arch. 03 §6.

        Raises:
            LoggingSystemError: On a name outside these namespaces.
        """
        if name == context.ORBIT_LOG_ROOT:
            return self._root_logger
        if name.startswith(context.CORE_LOGGER_PREFIX) or name.startswith(
            context.PLUGINS_LOGGER_PREFIX
        ):
            return logging.getLogger(name)
        msg = (
            f"Logger name {name!r} is outside the Orbit namespaces "
            f"({context.CORE_LOGGER_PREFIX}*, {context.PLUGINS_LOGGER_PREFIX}*)"
        )
        raise LoggingSystemError(msg)

    def core_logger(self, component: str) -> logging.Logger:
        """Return ``orbit.core.<component>`` (arch. 03 §6)."""
        return context.core_logger(component)

    def plugin_logger(self, plugin_id: str) -> logging.Logger:
        """Return ``orbit.plugins.<plugin_id>`` (arch. 03 §6)."""
        if not _PLUGIN_ID_RE.match(plugin_id):
            msg = f"Invalid plugin id for a logger: {plugin_id!r}"
            raise LoggingSystemError(msg)
        return self.get_logger(context.PLUGINS_LOGGER_PREFIX + plugin_id)

    def set_level(self, target: str, level: str) -> None:
        """Set the level of one component or plugin logger (per-logger levels).

        Args:
            target: Full logger name (``orbit.core.http``,
                ``orbit.plugins.my-plugin``, or ``orbit`` for the global
                level).
            level: One of :data:`VALID_LOG_LEVELS` keys.

        Raises:
            LoggingSystemError: On an unknown logger name or level.
        """
        self.get_logger(target).setLevel(_coerce_level(level))

    # --- SEC-004 ----------------------------------------------------------------

    def register_secret(self, value: str) -> None:
        """Register a secret value to be masked in every record (SEC-004).

        Producers of secrets (keyring material, API keys — later prompts)
        call this once per value; the redaction applies in the formatters,
        as the last line of defense before any write.
        """
        SHARED_REDACTOR.register_secret(value)

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"LoggingSystem(state={self.state.value}, level={self._level_name!r}, "
            f"file={self.log_file})"
        )
