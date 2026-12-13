"""Default constants of the Orbit Core (single source of truth).

These values are the **schema defaults** consumed by
:mod:`orbit.core.config.schema` (prompt 01-04, DEC-P06): the effective values
come from ``<orbit-home>/config/orbit.toml``, merged over these defaults
(defaults < file < overrides). Since prompt 01-04 the bootstrap no longer
reads them directly for the server bind address or the shutdown timeout.

The values mirror architecture 15 §2.1 (loopback host, port 8420, event
subscriber buffer 1000, log level ``info``, 14-day retention) and
architecture 06 §4 for the plugin lifecycle stop timeout (20 s, used by the
LifecycleManager in prompt 02-04). ``DEFAULT_HTTP_START_TIMEOUT_SECONDS`` is
a bootstrap-internal robustness timeout, not a user-facing setting.
"""

from __future__ import annotations

# --- HTTP server (arch. 15 §2.1) -------------------------------------------

#: Default bind address of the single Core HTTP server (loopback).
DEFAULT_HOST: str = "127.0.0.1"

#: Default port of the single Core HTTP server.
DEFAULT_PORT: int = 8420

#: Timeout for the HTTP server to accept connections at startup (bootstrap
#: internal; not part of the user-facing configuration schema at v1).
DEFAULT_HTTP_START_TIMEOUT_SECONDS: float = 10.0

# --- Plugins (arch. 15 §2.1 and arch. 06 §4) --------------------------------

#: Plugins auto-activate by default.
DEFAULT_PLUGINS_AUTO_ACTIVATE: bool = True

#: Default stop timeout (seconds) for plugin lifecycle transitions and for
#: the graceful shutdown of Core components (arch. 06 §4, used by 02-04).
DEFAULT_PLUGINS_STOP_TIMEOUT_SECONDS: float = 20.0

# --- Events (arch. 15 §2.1) --------------------------------------------------

#: Default per-subscriber buffer size (arch. 15 §2.1, ``[events]``).
DEFAULT_EVENTS_SUBSCRIBER_BUFFER: int = 1000

# --- Logs (arch. 15 §2.1) ----------------------------------------------------

#: Default log level.
DEFAULT_LOG_LEVEL: str = "info"

#: Default log retention (days).
DEFAULT_LOG_RETENTION_DAYS: int = 14

#: Default rotation threshold of the active log file (bytes). Size-based
#: rotation choice documented in prompt 01-05 §5.4 (deterministic disk bounds).
DEFAULT_LOG_MAX_BYTES: int = 10 * 1024 * 1024

#: Default number of rotated log files kept alongside the active one.
DEFAULT_LOG_BACKUP_COUNT: int = 5

# --- Notifications (prompt 09-01, ui 13 §6/§7, CUI-1307/1315) ----------------

#: Retention of informative notifications (CUI-1315 proposed default).
#: Human decisions are never purged by this retention (kept until an
#: explicit purge, prompt 09-02).
DEFAULT_NOTIFICATION_RETENTION_DAYS: int = 30

#: Aggregation window of the anti-spam grouping (CUI-1307).
DEFAULT_AGGREGATION_WINDOW_SECONDS: float = 60.0

#: Per-source emission quota per aggregation window (stability mechanism:
#: the excess is grouped, never silently dropped).
DEFAULT_SOURCE_QUOTA_PER_WINDOW: int = 60

#: Sweep interval of the action-request expiration (prompt 09-02, CUI-1312).
#: A short poll keeps the expiry exact after a restart (persisted
#: ``expires_at`` values are re-evaluated at startup) without a per-request
#: timer; the UI countdown itself is a rendering concern (09-03).
DEFAULT_ACTION_REQUEST_EXPIRATION_INTERVAL_SECONDS: float = 1.0

# --- Health monitoring (prompt 10-01, arch. 16 §3) ---------------------------

#: Reference ``HealthPolicy`` values of arch. 16 §3.
DEFAULT_HEALTH_HEARTBEAT_INTERVAL_SECONDS: float = 10.0
DEFAULT_HEALTH_CHECK_INTERVAL_SECONDS: float = 30.0
DEFAULT_HEALTH_MISS_TOLERANCE: int = 3
DEFAULT_HEALTH_RESTART_BACKOFF_SECONDS: float = 2.0
DEFAULT_HEALTH_RESTART_BACKOFF_MAX_SECONDS: float = 60.0
DEFAULT_HEALTH_MAX_CONSECUTIVE_FAILURES: int = 5
#: Bound of the persistent incident history (arch. 16 §8: bounded size).
DEFAULT_HEALTH_HISTORY_LIMIT: int = 1000
#: Wall-clock bound of one ``health_check()`` probe (MON-006).
DEFAULT_HEALTH_CHECK_TIMEOUT_SECONDS: float = 5.0
#: Asyncio loop-lag threshold above which a lag incident is raised (16 §2).
DEFAULT_HEALTH_LOOP_LAG_THRESHOLD_SECONDS: float = 1.0
#: Period of the HealthMonitor scheduler tick.
DEFAULT_HEALTH_SCHEDULER_INTERVAL_SECONDS: float = 0.5

__all__ = [
    "DEFAULT_ACTION_REQUEST_EXPIRATION_INTERVAL_SECONDS",
    "DEFAULT_AGGREGATION_WINDOW_SECONDS",
    "DEFAULT_EVENTS_SUBSCRIBER_BUFFER",
    "DEFAULT_HEALTH_CHECK_INTERVAL_SECONDS",
    "DEFAULT_HEALTH_CHECK_TIMEOUT_SECONDS",
    "DEFAULT_HEALTH_HEARTBEAT_INTERVAL_SECONDS",
    "DEFAULT_HEALTH_HISTORY_LIMIT",
    "DEFAULT_HEALTH_LOOP_LAG_THRESHOLD_SECONDS",
    "DEFAULT_HEALTH_MAX_CONSECUTIVE_FAILURES",
    "DEFAULT_HEALTH_MISS_TOLERANCE",
    "DEFAULT_HEALTH_RESTART_BACKOFF_MAX_SECONDS",
    "DEFAULT_HEALTH_RESTART_BACKOFF_SECONDS",
    "DEFAULT_HEALTH_SCHEDULER_INTERVAL_SECONDS",
    "DEFAULT_HOST",
    "DEFAULT_HTTP_START_TIMEOUT_SECONDS",
    "DEFAULT_LOG_BACKUP_COUNT",
    "DEFAULT_LOG_LEVEL",
    "DEFAULT_LOG_MAX_BYTES",
    "DEFAULT_LOG_RETENTION_DAYS",
    "DEFAULT_NOTIFICATION_RETENTION_DAYS",
    "DEFAULT_PLUGINS_AUTO_ACTIVATE",
    "DEFAULT_PLUGINS_STOP_TIMEOUT_SECONDS",
    "DEFAULT_PORT",
    "DEFAULT_SOURCE_QUOTA_PER_WINDOW",
]
