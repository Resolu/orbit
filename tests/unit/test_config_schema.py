"""Unit tests for the versioned configuration schema (prompt 01-04).

Scenarios: defaults mirror arch. 15 §2.1, unknown sections/fields are refused
(CFG-001), out-of-range values are refused, schema version is explicit.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from orbit.core.config.schema import (
    ORBIT_CONFIG_SCHEMA_VERSION,
    EventsConfig,
    LogsConfig,
    OrbitConfig,
    PluginsConfig,
    ServerConfig,
    deep_merge,
    model_defaults,
)


def test_defaults_mirror_architecture_15_2_1() -> None:
    defaults = model_defaults(OrbitConfig)
    assert defaults == {
        "schema_version": 1,
        "server": {"host": "127.0.0.1", "port": 8420},
        "plugins": {
            "auto_activate": True,
            "stop_timeout_seconds": 20.0,
            "overrides": {},
        },
        "events": {"subscriber_buffer": 1000},
        "logs": {"level": "info", "retention_days": 14},
    }


def test_schema_version_is_explicit_and_current() -> None:
    config = OrbitConfig()
    assert config.schema_version == ORBIT_CONFIG_SCHEMA_VERSION == 1


def test_valid_document_parses() -> None:
    config = OrbitConfig.model_validate(
        {
            "schema_version": 1,
            "server": {"host": "0.0.0.0", "port": 9000},
            "plugins": {
                "auto_activate": False,
                "stop_timeout_seconds": 5,
                "overrides": {"github-connector": {"auto_activate": False}},
            },
            "events": {"subscriber_buffer": 128},
            "logs": {"level": "debug", "retention_days": 1},
        }
    )
    assert config.server.port == 9000
    assert config.plugins.auto_activate is False
    assert config.plugins.overrides["github-connector"].auto_activate is False
    assert config.events.subscriber_buffer == 128
    assert config.logs.level == "debug"


@pytest.mark.parametrize(
    ("model", "payload", "fragment"),
    [
        (ServerConfig, {"port": 0}, "port"),
        (ServerConfig, {"port": 70000}, "port"),
        (ServerConfig, {"host": ""}, "host"),
        (PluginsConfig, {"stop_timeout_seconds": 0}, "stop_timeout_seconds"),
        (PluginsConfig, {"stop_timeout_seconds": -1}, "stop_timeout_seconds"),
        (EventsConfig, {"subscriber_buffer": 0}, "subscriber_buffer"),
        (LogsConfig, {"level": "verbose"}, "level"),
        (LogsConfig, {"retention_days": 0}, "retention_days"),
    ],
)
def test_out_of_range_values_are_refused(
    model: type, payload: dict[str, object], fragment: str
) -> None:
    with pytest.raises(ValidationError) as error:
        model.model_validate(payload)  # type: ignore[arg-type]
    assert fragment in str(error.value)


def test_unknown_section_is_refused() -> None:
    with pytest.raises(ValidationError, match="secrets"):
        OrbitConfig.model_validate({"secrets": {"api_key": "x"}})


def test_unknown_field_is_refused() -> None:
    with pytest.raises(ValidationError, match="worker"):
        ServerConfig.model_validate({"workers": 4})


def test_unknown_field_in_plugin_override_reserved_keys_are_typed() -> None:
    # Reserved keys are known and validated; plugin-specific keys stay open
    # and are validated later against the plugin schema (arch. 15 §2.2).
    overrides = PluginsConfig.model_validate(
        {"overrides": {"github-connector": {"auto_activate": False, "poll_interval": 30}}}
    )
    assert overrides.overrides["github-connector"].auto_activate is False
    extra = overrides.overrides["github-connector"].model_dump()
    assert extra["poll_interval"] == 30


def test_schema_version_mismatch_is_a_schema_level_value() -> None:
    # Version checking happens in the manager; the schema itself carries the
    # declared version as a plain integer field.
    config = OrbitConfig.model_validate({"schema_version": 2})
    assert config.schema_version == 2


def test_deep_merge_recurses_into_dicts_and_replaces_other_values() -> None:
    base = {"a": {"b": 1, "c": 2}, "d": [1, 2], "e": "keep"}
    merged = deep_merge(base, {"a": {"b": 10}, "d": [3], "f": "new"})
    assert merged == {"a": {"b": 10, "c": 2}, "d": [3], "e": "keep", "f": "new"}
    # inputs are not mutated
    assert base == {"a": {"b": 1, "c": 2}, "d": [1, 2], "e": "keep"}
