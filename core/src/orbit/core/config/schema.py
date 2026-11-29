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

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from orbit.core.defaults import (
    DEFAULT_EVENTS_SUBSCRIBER_BUFFER,
    DEFAULT_HOST,
    DEFAULT_LOG_RETENTION_DAYS,
    DEFAULT_PLUGINS_AUTO_ACTIVATE,
    DEFAULT_PLUGINS_STOP_TIMEOUT_SECONDS,
    DEFAULT_PORT,
)

#: Current version of the global configuration schema (v1: initial schema).
ORBIT_CONFIG_SCHEMA_VERSION: int = 1

#: Sections of the global configuration (subscription scopes at v1).
CONFIG_SECTIONS: tuple[str, ...] = ("server", "plugins", "events", "logs")

#: Scope value selecting every section in the subscription API.
SCOPE_GLOBAL: str = "global"

LogLevel = Literal["debug", "info", "warning", "error", "critical"]

#: Default log level, typed for pydantic/mypy alignment.
DEFAULT_LOG_LEVEL_TYPED: LogLevel = "info"


class _StrictModel(BaseModel):
    """Base of the configuration models: unknown fields are violations (CFG-001)."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ServerConfig(_StrictModel):
    """``[server]`` section (arch. 15 §2.1): the single Core HTTP server."""

    host: str = Field(default=DEFAULT_HOST, min_length=1)
    port: int = Field(default=DEFAULT_PORT, ge=1, le=65535)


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


class OrbitConfig(_StrictModel):
    """The validated global configuration of Orbit (versioned, DEC-P06)."""

    schema_version: int = ORBIT_CONFIG_SCHEMA_VERSION
    server: ServerConfig = Field(default_factory=ServerConfig)
    plugins: PluginsConfig = Field(default_factory=PluginsConfig)
    events: EventsConfig = Field(default_factory=EventsConfig)
    logs: LogsConfig = Field(default_factory=LogsConfig)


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
