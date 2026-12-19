"""Versioned pydantic schema of the global Orbit configuration
(prompt 01-04, arch. 15 §2, DEC-P06).

Source of truth: the example ``orbit.toml`` of architecture 15 §2.1. Every
field has a default (the configuration file is optional, CFG-001) and the
schema is versioned: :data:`ORBIT_CONFIG_SCHEMA_VERSION` is the current
version; a file declaring another ``schema_version`` is rejected (breaking
changes require a new version, additive changes stay retrocompatible).

Constraints (CFG-001): unknown sections/fields are refused (``extra="forbid"``)
and values out of range are refused. The only deliberate exception is
:class:`PluginOverrides`: its plugin-specific keys cannot be known by the
global schema and are validated later, against the plugin's own schema, when
the plugin configuration is resolved (arch. 15 §2.2, phase 02/03 integration).

Secrets must never appear in configuration files (CFG-003, OQ-07/DEC-V25):
no ``secrets`` section exists here on purpose.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

from orbit.core.defaults import (
    DEFAULT_AGGREGATION_WINDOW_SECONDS,
    DEFAULT_EVENTS_SUBSCRIBER_BUFFER,
    DEFAULT_HEALTH_CHECK_INTERVAL_SECONDS,
    DEFAULT_HEALTH_CHECK_TIMEOUT_SECONDS,
    DEFAULT_HEALTH_HEARTBEAT_INTERVAL_SECONDS,
    DEFAULT_HEALTH_HISTORY_LIMIT,
    DEFAULT_HEALTH_LOOP_LAG_THRESHOLD_SECONDS,
    DEFAULT_HEALTH_MAX_CONSECUTIVE_FAILURES,
    DEFAULT_HEALTH_MISS_TOLERANCE,
    DEFAULT_HEALTH_RESTART_BACKOFF_MAX_SECONDS,
    DEFAULT_HEALTH_RESTART_BACKOFF_SECONDS,
    DEFAULT_HEALTH_SCHEDULER_INTERVAL_SECONDS,
    DEFAULT_HOST,
    DEFAULT_LOG_RETENTION_DAYS,
    DEFAULT_NOTIFICATION_RETENTION_DAYS,
    DEFAULT_PLUGINS_AUTO_ACTIVATE,
    DEFAULT_PLUGINS_STOP_TIMEOUT_SECONDS,
    DEFAULT_PORT,
    DEFAULT_SOURCE_QUOTA_PER_WINDOW,
)

#: Current version of the global configuration schema (v1: initial schema).
ORBIT_CONFIG_SCHEMA_VERSION: int = 1

#: Sections of the global configuration (subscription scopes at v1).
CONFIG_SECTIONS: tuple[str, ...] = (
    "server",
    "plugins",
    "events",
    "logs",
    "tools",
    "notifications",
    "health",
)

#: Scope value selecting every section in the subscription API.
SCOPE_GLOBAL: str = "global"

#: Grammar of a native tool name (``tool:core:<name>@<major>``, arch. 11
#: §2 name segment) — validates the ``[tools] safe_native_tools`` entries.
_TOOL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")

LogLevel = Literal["debug", "info", "warning", "error", "critical"]

#: Default log level, typed for pydantic/mypy alignment.
DEFAULT_LOG_LEVEL_TYPED: LogLevel = "info"


class _StrictModel(BaseModel):
    """Base of the configuration models: unknown fields are violations (CFG-001)."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ServerConfig(_StrictModel):
    """``[server]`` section (arch. 15 §2.1): the single Core HTTP server.

    ``allowed_frame_ancestors`` lists extra Host origins allowed to frame a
    plugin web view (15-01 §4.5) besides the Core origin and the desktop
    origins. It exists for development (the UI Host served by Vite on another
    origin) and for deployments behind a configured public origin; ``*`` is
    never accepted.
    """

    host: str = Field(default=DEFAULT_HOST, min_length=1)
    port: int = Field(default=DEFAULT_PORT, ge=1, le=65535)
    allowed_frame_ancestors: tuple[str, ...] = ()

    @field_validator("allowed_frame_ancestors")
    @classmethod
    def _validate_frame_ancestors(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        normalized: list[str] = []
        for origin in value:
            candidate = origin.strip().rstrip("/")
            parsed = urlparse(candidate)
            if (
                candidate == "*"
                or parsed.scheme not in ("http", "https")
                or not parsed.netloc
                or parsed.path not in ("", "/")
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
            ):
                raise ValueError(
                    f"allowed_frame_ancestors entry {origin!r} is not an absolute "
                    "http(s) origin (no path, query, credentials or wildcard)"
                )
            if candidate not in normalized:
                normalized.append(candidate)
        return tuple(normalized)


class PluginOverrides(_StrictModel):
    """One entry of ``[plugins.overrides.<id>]`` (arch. 15 §2.1).

    ``auto_activate`` and the ``*_timeout_seconds`` keys are Core-reserved
    keys (auto-activation and the lifecycle timeouts of prompt 02-04, arch.
    06 §4); any other key targets the plugin's own configuration and is
    validated against the plugin schema when it is resolved (see
    :meth:`orbit.core.config.manager.ConfigurationManager.get_plugin_config`).
    """

    model_config = ConfigDict(extra="allow", frozen=True)

    auto_activate: bool | None = None
    initialize_timeout_seconds: float | None = Field(default=None, gt=0.0, le=3600.0)
    start_timeout_seconds: float | None = Field(default=None, gt=0.0, le=3600.0)
    pause_timeout_seconds: float | None = Field(default=None, gt=0.0, le=3600.0)
    resume_timeout_seconds: float | None = Field(default=None, gt=0.0, le=3600.0)
    stop_timeout_seconds: float | None = Field(default=None, gt=0.0, le=3600.0)


class PluginsConfig(_StrictModel):
    """``[plugins]`` section (arch. 15 §2.1)."""

    auto_activate: bool = DEFAULT_PLUGINS_AUTO_ACTIVATE
    stop_timeout_seconds: float = Field(
        default=DEFAULT_PLUGINS_STOP_TIMEOUT_SECONDS, gt=0.0, le=3600.0
    )
    overrides: dict[str, PluginOverrides] = Field(default_factory=dict)


class EventsConfig(_StrictModel):
    """``[events]`` section (arch. 15 §2.1)."""

    subscriber_buffer: int = Field(default=DEFAULT_EVENTS_SUBSCRIBER_BUFFER, ge=1, le=1_000_000)


class LogsConfig(_StrictModel):
    """``[logs]`` section (arch. 15 §2.1)."""

    level: LogLevel = DEFAULT_LOG_LEVEL_TYPED
    retention_days: int = Field(default=DEFAULT_LOG_RETENTION_DAYS, ge=1, le=3650)


#: Proposed initial safe list of the native tools (prompt 06-02, arch. 12
#: §3 "liste d'outils « sûrs »... ex. horloge, JSON"): the trivial clock and
#: JSON transforms are auto-accepted for every consumer; everything else
#: (CSV/XML included, deliberately) requires a per-consumer activation. The
#: list is **configuration** — emptying it restores the pure default-deny.
DEFAULT_SAFE_NATIVE_TOOLS: tuple[str, ...] = (
    "time.now",
    "time.convert",
    "json.parse",
    "json.serialize",
    "json.query",
)


class ToolsConfig(_StrictModel):
    """``[tools]`` section (prompt 06-02, arch. 14 §6, arch. 12 §3).

    Native-tools policy of the virtual provider ``core``:

    - ``safe_native_tools`` — the names of the ``tool:core:<name>@1``
        tools every consumer may invoke without a grant (arch. 12 §3
        default policy). The shipped default follows the documented
        orientation of the decisions journal (clock/JSON = trivial); the
        final calibration belongs to the command authority;
    - ``allowed_extra_dirs`` — absolute directories the sandboxed
        ``file.*``/``archive.*`` tools may address **in addition** to the
        Orbit ``data/`` root (DEC-V17). Empty by default: only ``data/``
        is addressable.
    """

    safe_native_tools: list[str] = Field(default_factory=lambda: list(DEFAULT_SAFE_NATIVE_TOOLS))
    allowed_extra_dirs: list[str] = Field(default_factory=list)

    @field_validator("safe_native_tools")
    @classmethod
    def _validate_tool_names(cls, value: list[str]) -> list[str]:
        for name in value:
            if not _TOOL_NAME_RE.fullmatch(name):
                msg = (
                    f"tools.safe_native_tools entries must be native tool names "
                    f"(lowercase, dots/dashes), got {name!r}"
                )
                raise ValueError(msg)
        return value

    @field_validator("allowed_extra_dirs")
    @classmethod
    def _validate_absolute_dirs(cls, value: list[str]) -> list[str]:
        for directory in value:
            if not Path(directory).is_absolute():
                msg = f"tools.allowed_extra_dirs entries must be absolute paths, got {directory!r}"
                raise ValueError(msg)
        return value


class NotificationsConfig(_StrictModel):
    """``[notifications]`` section (prompt 09-01, ui 13 §6/§7, CUI-1307/1315).

    Additive, retrocompatible extension: a file without it gets the documented
    defaults. ``retention_days`` bounds the informative notifications only
    (human decisions are conserved until an explicit purge, CUI-1315);
    ``aggregation_window_seconds`` and ``source_quota_per_window`` parameterise
    the anti-spam grouping (CUI-1307).
    """

    retention_days: int = Field(default=DEFAULT_NOTIFICATION_RETENTION_DAYS, ge=1, le=3650)
    aggregation_window_seconds: float = Field(
        default=DEFAULT_AGGREGATION_WINDOW_SECONDS, gt=0.0, le=3600.0
    )
    source_quota_per_window: int = Field(default=DEFAULT_SOURCE_QUOTA_PER_WINDOW, ge=1, le=100_000)


#: The three policy outcomes of arch. 16 §4 (``alert`` | ``restart`` | ``disable``).
HealthActionName = Literal["alert", "restart", "disable"]


class HealthPolicyConfig(_StrictModel):
    """Default ``HealthPolicy`` values (prompt 10-01, arch. 16 §3).

    Reference values of arch. 16 §3; every field is configurable (CFG-001).
    ``restart_backoff`` is the base of the exponential backoff, capped by
    ``restart_backoff_max`` (MON-004): once the cap is reached a restart is
    replaced by an alert, never an endless restart loop.
    """

    heartbeat_interval: float = Field(
        default=DEFAULT_HEALTH_HEARTBEAT_INTERVAL_SECONDS, gt=0.0, le=86_400.0
    )
    check_interval: float = Field(
        default=DEFAULT_HEALTH_CHECK_INTERVAL_SECONDS, gt=0.0, le=86_400.0
    )
    miss_tolerance: int = Field(default=DEFAULT_HEALTH_MISS_TOLERANCE, ge=1, le=100)
    on_degraded: HealthActionName = "alert"
    on_failure: HealthActionName = "restart"
    restart_backoff: float = Field(
        default=DEFAULT_HEALTH_RESTART_BACKOFF_SECONDS, gt=0.0, le=3_600.0
    )
    restart_backoff_max: float = Field(
        default=DEFAULT_HEALTH_RESTART_BACKOFF_MAX_SECONDS, gt=0.0, le=86_400.0
    )
    max_consecutive_failures: int = Field(
        default=DEFAULT_HEALTH_MAX_CONSECUTIVE_FAILURES, ge=1, le=100
    )


class HealthPolicyOverride(_StrictModel):
    """One ``[health.overrides.<id>]`` entry: only the declared keys replace
    the global defaults (a partial override is valid)."""

    heartbeat_interval: float | None = Field(default=None, gt=0.0, le=86_400.0)
    check_interval: float | None = Field(default=None, gt=0.0, le=86_400.0)
    miss_tolerance: int | None = Field(default=None, ge=1, le=100)
    on_degraded: HealthActionName | None = None
    on_failure: HealthActionName | None = None
    restart_backoff: float | None = Field(default=None, gt=0.0, le=3_600.0)
    restart_backoff_max: float | None = Field(default=None, gt=0.0, le=86_400.0)
    max_consecutive_failures: int | None = Field(default=None, ge=1, le=100)


class HealthConfig(_StrictModel):
    """``[health]`` section (prompt 10-01, arch. 16 §3/§8).

    Additive, retrocompatible extension: a file without it gets the
    documented defaults. ``defaults`` is the global policy, ``overrides``
    refines it per plugin (the effective policies stay consultable through
    the administration API, prompt 10-02).
    """

    history_limit: int = Field(default=DEFAULT_HEALTH_HISTORY_LIMIT, ge=1, le=1_000_000)
    check_timeout_seconds: float = Field(
        default=DEFAULT_HEALTH_CHECK_TIMEOUT_SECONDS, gt=0.0, le=3_600.0
    )
    loop_lag_threshold_seconds: float = Field(
        default=DEFAULT_HEALTH_LOOP_LAG_THRESHOLD_SECONDS, gt=0.0, le=3_600.0
    )
    scheduler_interval_seconds: float = Field(
        default=DEFAULT_HEALTH_SCHEDULER_INTERVAL_SECONDS, gt=0.0, le=3_600.0
    )
    defaults: HealthPolicyConfig = Field(default_factory=HealthPolicyConfig)
    overrides: dict[str, HealthPolicyOverride] = Field(default_factory=dict)


class OrbitConfig(_StrictModel):
    """The validated global configuration of Orbit (versioned, DEC-P06).

    The ``tools`` section was added by prompt 06-02 as a **retrocompatible
    additive extension**: files that do not declare it get the schema
    defaults (arch. 15 §2.1 shows the v1 example without it — the example
    stays valid).
    """

    schema_version: int = ORBIT_CONFIG_SCHEMA_VERSION
    server: ServerConfig = Field(default_factory=ServerConfig)
    plugins: PluginsConfig = Field(default_factory=PluginsConfig)
    events: EventsConfig = Field(default_factory=EventsConfig)
    logs: LogsConfig = Field(default_factory=LogsConfig)
    tools: ToolsConfig = Field(default_factory=ToolsConfig)
    notifications: NotificationsConfig = Field(default_factory=NotificationsConfig)
    health: HealthConfig = Field(default_factory=HealthConfig)


def model_defaults(model: type[BaseModel]) -> dict[str, Any]:
    """Return the schema defaults of ``model`` as a JSON-ready dict.

    Used as the bottom merge layer (defaults < file < overrides) and for
    diffing configurations.
    """
    return model.model_construct().model_dump(mode="json", exclude_defaults=False)


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge ``override`` into ``base`` and return a new dict.

    Plain dicts are merged key by key; every other value (including lists and
    scalars) replaces the base value wholesale. Neither input is mutated.
    """
    merged: dict[str, Any] = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(dict(merged[key]), value)
        else:
            merged[key] = value
    return merged
