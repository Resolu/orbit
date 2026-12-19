"""Unit tests for the ConfigurationManager (prompt 01-04).

Scenarios (prompt §8): loading/validation (CFG-001), merge layers
(defaults < file < overrides, including per-plugin overrides), subscription
API, per-plugin configuration mechanism, and failure cases.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict

from orbit.core.config.errors import (
    ConfigurationConflictError,
    ConfigurationNotLoadedError,
    ConfigurationReadError,
    ConfigurationValidationError,
)
from orbit.core.config.manager import ConfigurationManager
from orbit.core.config.schema import OrbitConfig
from orbit.core.paths import OrbitPaths

VALID_TOML = """
[server]
port = 9000
"""


@pytest.fixture
def paths(tmp_path: Path) -> OrbitPaths:
    return OrbitPaths(home=tmp_path / "orbit-home", plugins_dir=tmp_path / "orbit-home" / "plugins")


def write_config(paths: OrbitPaths, content: str) -> Path:
    config_dir = paths.home / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / "orbit.toml"
    path.write_text(content, encoding="utf-8")
    return path


# ------------------------------------------------------- validation CFG-001 ---


def test_absent_file_starts_with_defaults(paths: OrbitPaths) -> None:
    manager = ConfigurationManager(paths)
    config = manager.load()
    assert config == OrbitConfig()
    assert config.server.port == 8420
    assert manager.get_global() is config


def test_valid_file_values_are_read(paths: OrbitPaths) -> None:
    write_config(paths, VALID_TOML)
    manager = ConfigurationManager(paths)
    config = manager.load()
    assert config.server.port == 9000
    assert config.server.host == "127.0.0.1"  # defaults for absent fields


def test_broken_toml_syntax_blocks_startup_with_violation(paths: OrbitPaths) -> None:
    write_config(paths, "[server]\nport = = 9000\n")
    manager = ConfigurationManager(paths)
    with pytest.raises(ConfigurationValidationError) as error:
        manager.load()
    assert any("toml-syntax" in v.rule for v in error.value.violations)
    assert "CFG-001" in str(error.value)


def test_unknown_field_blocks_startup(paths: OrbitPaths) -> None:
    write_config(paths, "[server]\nworkers = 4\n")
    manager = ConfigurationManager(paths)
    with pytest.raises(ConfigurationValidationError) as error:
        manager.load()
    violation = error.value.violations[0]
    assert violation.path == "server.workers"
    assert "extra_forbidden" in violation.rule


def test_unknown_section_blocks_startup(paths: OrbitPaths) -> None:
    write_config(paths, "[secrets]\napi_key = 'x'\n")
    manager = ConfigurationManager(paths)
    with pytest.raises(ConfigurationValidationError, match="secrets"):
        manager.load()


def test_out_of_range_value_blocks_startup(paths: OrbitPaths) -> None:
    write_config(paths, "[server]\nport = 99999\n")
    manager = ConfigurationManager(paths)
    with pytest.raises(ConfigurationValidationError) as error:
        manager.load()
    violation = error.value.violations[0]
    assert violation.path == "server.port"
    assert repr(99999) in violation.value


def test_unsupported_schema_version_blocks_startup(paths: OrbitPaths) -> None:
    write_config(paths, "schema_version = 99\n")
    manager = ConfigurationManager(paths)
    with pytest.raises(ConfigurationValidationError, match="schema version"):
        manager.load()


def test_unreadable_file_is_an_explicit_error(
    paths: OrbitPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_config(paths, VALID_TOML)
    original_open = Path.open

    def refusing_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self == path:
            msg = "permission denied by test"
            raise PermissionError(msg)
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", refusing_open)
    manager = ConfigurationManager(paths)
    with pytest.raises(ConfigurationReadError, match="Cannot read"):
        manager.load()


def test_config_before_load_raises(paths: OrbitPaths) -> None:
    manager = ConfigurationManager(paths)
    with pytest.raises(ConfigurationNotLoadedError):
        _ = manager.config
    with pytest.raises(ConfigurationNotLoadedError):
        manager.subscribe("global", lambda _config: None)


# ------------------------------------------------------------------- fusion ---


def test_merge_defaults_file_overrides(paths: OrbitPaths) -> None:
    write_config(paths, VALID_TOML)
    manager = ConfigurationManager(paths, overrides={"server": {"host": "0.0.0.0"}})
    config = manager.load()
    # file beats defaults
    assert config.server.port == 9000
    # overrides beat file
    assert config.server.host == "0.0.0.0"


def test_invalid_override_blocks_startup(paths: OrbitPaths) -> None:
    write_config(paths, VALID_TOML)
    manager = ConfigurationManager(paths, overrides={"server": {"port": 0}})
    with pytest.raises(ConfigurationValidationError) as error:
        manager.load()
    assert error.value.violations[0].path == "server.port"


def test_plugin_override_section_is_parsed(paths: OrbitPaths) -> None:
    write_config(
        paths,
        """
[plugins.overrides.github-connector]
auto_activate = false
""",
    )
    manager = ConfigurationManager(paths)
    config = manager.load()
    assert config.plugins.overrides["github-connector"].auto_activate is False


# -------------------------------------------------------------- souscription ---


def test_subscribe_unknown_scope_is_refused(paths: OrbitPaths) -> None:
    write_config(paths, VALID_TOML)
    manager = ConfigurationManager(paths)
    manager.load()
    with pytest.raises(ValueError, match="scope"):
        manager.subscribe("nope", lambda _config: None)


def test_subscribe_global_and_section_callbacks(
    paths: OrbitPaths,
) -> None:
    write_config(paths, VALID_TOML)
    manager = ConfigurationManager(paths)
    manager.load()
    global_seen: list[OrbitConfig] = []
    server_seen: list[OrbitConfig] = []
    logs_seen: list[OrbitConfig] = []
    manager.subscribe("global", global_seen.append)
    manager.subscribe("server", server_seen.append)
    manager.subscribe("logs", logs_seen.append)

    write_config(paths, "[server]\nport = 9001\n")
    manager.reload()  # unit-level: watcher tested separately

    assert len(global_seen) == 1
    assert len(server_seen) == 1
    assert server_seen[0].server.port == 9001
    # untouched section: its subscribers are not called
    assert logs_seen == []


def test_unsubscribe_is_effective_and_idempotent(paths: OrbitPaths) -> None:
    write_config(paths, VALID_TOML)
    manager = ConfigurationManager(paths)
    manager.load()
    seen: list[OrbitConfig] = []
    unsubscribe = manager.subscribe("global", seen.append)

    unsubscribe()
    unsubscribe()  # idempotent

    write_config(paths, "[server]\nport = 9002\n")
    manager.reload()
    assert seen == []


def test_failing_callback_is_isolated(paths: OrbitPaths) -> None:
    write_config(paths, VALID_TOML)
    manager = ConfigurationManager(paths)
    manager.load()
    seen: list[OrbitConfig] = []

    def failing(_config: OrbitConfig) -> None:
        msg = "boom"
        raise RuntimeError(msg)

    manager.subscribe("global", failing)
    manager.subscribe("global", seen.append)

    write_config(paths, "[server]\nport = 9003\n")
    manager.reload()

    assert seen and seen[-1].server.port == 9003


# ------------------------------------------------------ config par plugin ---


class DemoPluginConfig(BaseModel):
    """Plugin-supplied schema (phase 03 will wire this through the manifest)."""

    model_config = ConfigDict(extra="forbid")

    poll_interval_seconds: int = 60
    repositories: list[str] = []


def test_plugin_config_absent_file_uses_defaults(paths: OrbitPaths) -> None:
    manager = ConfigurationManager(paths)
    manager.load()
    config = manager.get_plugin_config("github-connector", DemoPluginConfig)
    assert config.poll_interval_seconds == 60
    assert config.repositories == []


def test_plugin_config_merge_defaults_file_global_overrides(paths: OrbitPaths) -> None:
    write_config(
        paths,
        """
[plugins.overrides.github-connector]
auto_activate = false
poll_interval_seconds = 5
""",
    )
    plugin_dir = paths.home / "data" / "plugins" / "github-connector"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "config.toml").write_text(
        'repositories = ["org/repo-a"]\npoll_interval_seconds = 30\n', encoding="utf-8"
    )
    manager = ConfigurationManager(paths)
    manager.load()
    config = manager.get_plugin_config(
        "github-connector",
        DemoPluginConfig,
        defaults={"poll_interval_seconds": 99},
    )
    # defaults < plugin file < global override (reserved keys excluded)
    assert config.poll_interval_seconds == 5
    assert config.repositories == ["org/repo-a"]


def test_plugin_config_without_override_keeps_file_values(paths: OrbitPaths) -> None:
    plugin_dir = paths.home / "data" / "plugins" / "github-connector"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "config.toml").write_text("poll_interval_seconds = 30\n", encoding="utf-8")
    manager = ConfigurationManager(paths)
    manager.load()
    config = manager.get_plugin_config("github-connector", DemoPluginConfig)
    assert config.poll_interval_seconds == 30


def test_plugin_config_unknown_field_is_a_violation(paths: OrbitPaths) -> None:
    plugin_dir = paths.home / "data" / "plugins" / "github-connector"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "config.toml").write_text("not_in_schema = 1\n", encoding="utf-8")
    manager = ConfigurationManager(paths)
    manager.load()
    with pytest.raises(ConfigurationValidationError) as error:
        manager.get_plugin_config("github-connector", DemoPluginConfig)
    violation = error.value.violations[0]
    assert "not_in_schema" in violation.path
    assert "github-connector" in error.value.source


def test_plugin_config_broken_toml_is_a_violation(paths: OrbitPaths) -> None:
    plugin_dir = paths.home / "data" / "plugins" / "github-connector"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "config.toml").write_text("poll_interval = = 5\n", encoding="utf-8")
    manager = ConfigurationManager(paths)
    manager.load()
    with pytest.raises(ConfigurationValidationError, match="TOML"):
        manager.get_plugin_config("github-connector", DemoPluginConfig)


def test_plugin_config_invalid_plugin_id_is_refused(paths: OrbitPaths) -> None:
    manager = ConfigurationManager(paths)
    manager.load()
    with pytest.raises(ValueError, match="Invalid plugin id"):
        manager.get_plugin_config("Bad_ID", DemoPluginConfig)


def test_plugin_override_stop_timeout_is_reserved_and_not_passed_through(
    paths: OrbitPaths,
) -> None:
    write_config(
        paths,
        """
[plugins]
stop_timeout_seconds = 7

[plugins.overrides.github-connector]
stop_timeout_seconds = 3
""",
    )
    manager = ConfigurationManager(paths)
    manager.load()
    assert manager.get_global().plugins.stop_timeout_seconds == 7.0
    assert manager.get_global().plugins.overrides["github-connector"].stop_timeout_seconds == 3.0
    # the reserved key never reaches the plugin's own configuration
    config = manager.get_plugin_config("github-connector", DemoPluginConfig)
    assert config.model_dump() == {"poll_interval_seconds": 60, "repositories": []}


# ------------------------------------- 15-10: validated atomic writes ---

PLUGIN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "max_notes": {"type": "integer", "minimum": 1, "maximum": 500},
        "prompt": {"type": "string"},
        "api_key": {"type": "string", "format": "password", "writeOnly": True},
    },
}
PLUGIN_DEFAULTS: dict[str, Any] = {"max_notes": 50}


class _RecordingBus:
    def __init__(self) -> None:
        self.published: list[tuple[str, dict[str, Any]]] = []

    def create_producer(self, name: str) -> str:
        return name

    def publish(self, event_type: str, data: dict[str, Any], *, producer: str) -> None:
        self.published.append((event_type, dict(data)))


def _loaded_manager(paths: OrbitPaths, bus: _RecordingBus | None = None) -> ConfigurationManager:
    manager = ConfigurationManager(paths, event_bus=bus)  # type: ignore[arg-type]
    manager.load()
    return manager


def _plugin_file(paths: OrbitPaths) -> Path:
    return paths.home / "data" / "plugins" / "demo" / "config.toml"


def test_save_plugin_config_writes_and_notifies_hot_reload(paths: OrbitPaths) -> None:
    bus = _RecordingBus()
    manager = _loaded_manager(paths, bus)
    received: list[dict[str, Any]] = []
    manager.subscribe_plugin_config("demo", received.append)
    revision = manager.plugin_config_revision(
        "demo", schema=PLUGIN_SCHEMA, defaults=PLUGIN_DEFAULTS
    )

    result = manager.save_plugin_config(
        "demo",
        {"max_notes": 120, "prompt": "hello"},
        principal="user",
        schema=PLUGIN_SCHEMA,
        defaults=PLUGIN_DEFAULTS,
        if_revision=revision,
    )

    assert result["config"]["max_notes"] == 120
    assert result["revision"] != revision
    assert len(received) == 1 and received[0]["max_notes"] == 120
    assert bus.published[0][0] == "plugin.demo.config.changed"
    assert bus.published[0][1]["changed_keys"] == ["max_notes", "prompt"]
    assert tomllib.loads(_plugin_file(paths).read_text())["max_notes"] == 120


def test_save_plugin_config_refuses_unknown_key_and_keeps_the_file(paths: OrbitPaths) -> None:
    manager = _loaded_manager(paths)
    _plugin_file(paths).parent.mkdir(parents=True, exist_ok=True)
    _plugin_file(paths).write_text("max_notes = 10\n")
    with pytest.raises(ConfigurationValidationError) as error:
        manager.save_plugin_config(
            "demo",
            {"unknown": 1},
            principal="user",
            schema=PLUGIN_SCHEMA,
            defaults=PLUGIN_DEFAULTS,
        )
    assert any(v.rule == "additionalProperties" for v in error.value.violations)
    assert _plugin_file(paths).read_text() == "max_notes = 10\n"


def test_save_plugin_config_refuses_invalid_type(paths: OrbitPaths) -> None:
    manager = _loaded_manager(paths)
    with pytest.raises(ConfigurationValidationError):
        manager.save_plugin_config(
            "demo", {"max_notes": "many"}, principal="user", schema=PLUGIN_SCHEMA
        )
    assert not _plugin_file(paths).exists()


def test_save_plugin_config_refuses_reserved_keys(paths: OrbitPaths) -> None:
    manager = _loaded_manager(paths)
    with pytest.raises(ConfigurationValidationError) as error:
        manager.save_plugin_config("demo", {"auto_activate": True}, principal="user")
    assert error.value.violations[0].rule == "core-reserved-key"


def test_save_plugin_config_creates_an_absent_file(paths: OrbitPaths) -> None:
    manager = _loaded_manager(paths)
    assert not _plugin_file(paths).exists()
    manager.save_plugin_config("demo", {"max_notes": 5}, principal="user", schema=PLUGIN_SCHEMA)
    assert _plugin_file(paths).is_file()
    assert tomllib.loads(_plugin_file(paths).read_text()) == {"max_notes": 5}


def test_save_plugin_config_stale_revision_is_a_conflict(paths: OrbitPaths) -> None:
    manager = _loaded_manager(paths)
    stale = "0" * 64
    with pytest.raises(ConfigurationConflictError):
        manager.save_plugin_config(
            "demo",
            {"max_notes": 5},
            principal="user",
            schema=PLUGIN_SCHEMA,
            if_revision=stale,
        )
    assert not _plugin_file(paths).exists()


def test_two_concurrent_saves_with_the_same_revision_one_wins(paths: OrbitPaths) -> None:
    import threading

    manager = _loaded_manager(paths)
    revision = manager.plugin_config_revision("demo", schema=PLUGIN_SCHEMA)
    outcomes: list[str] = []

    def attempt(value: int) -> None:
        try:
            manager.save_plugin_config(
                "demo",
                {"max_notes": value},
                principal="user",
                schema=PLUGIN_SCHEMA,
                if_revision=revision,
            )
            outcomes.append("ok")
        except ConfigurationConflictError:
            outcomes.append("conflict")

    threads = [threading.Thread(target=attempt, args=(value,)) for value in (10, 20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(outcomes) == ["conflict", "ok"]
    # The surviving file is valid and reflects exactly the winner.
    assert tomllib.loads(_plugin_file(paths).read_text())["max_notes"] in (10, 20)


def test_save_plugin_config_write_failure_keeps_the_original(
    paths: OrbitPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    from orbit.core.config import manager as manager_module
    from orbit.core.config.errors import ConfigurationWriteError

    manager = _loaded_manager(paths)
    _plugin_file(paths).parent.mkdir(parents=True, exist_ok=True)
    _plugin_file(paths).write_text("max_notes = 7\n")

    def fail(*args: Any, **kwargs: Any) -> None:
        raise ConfigurationWriteError("disk full")

    monkeypatch.setattr(manager_module, "_write_atomic", fail)
    with pytest.raises(ConfigurationWriteError):
        manager.save_plugin_config("demo", {"max_notes": 9}, principal="user", schema=PLUGIN_SCHEMA)
    assert _plugin_file(paths).read_text() == "max_notes = 7\n"


def test_save_plugin_config_masks_secrets_and_restricts_permissions(paths: OrbitPaths) -> None:
    manager = _loaded_manager(paths)
    result = manager.save_plugin_config(
        "demo",
        {"api_key": "s3cr3t-value"},
        principal="user",
        schema=PLUGIN_SCHEMA,
    )
    assert result["config"]["api_key"] == "***"
    assert "s3cr3t-value" not in str(result)
    mode = _plugin_file(paths).stat().st_mode & 0o777
    assert mode == 0o600
    assert "s3cr3t-value" in _plugin_file(paths).read_text()


def test_save_plugin_config_refuses_another_plugin_principal(paths: OrbitPaths) -> None:
    manager = _loaded_manager(paths)
    with pytest.raises(PermissionError):
        manager.save_plugin_config("demo", {"max_notes": 1}, principal="plugin:other")
