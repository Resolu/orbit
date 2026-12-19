"""Real hot reload of an edited plugin configuration (prompt 15-10, CFG-002).

Uses the real ConfigurationManager, SdkConfigProvider and SDK PluginConfig:
a validated save is observed through ``ctx.config.on_change``; an invalid save
writes nothing and delivers nothing; a stopped context refuses writes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from orbit.core.config.manager import ConfigurationManager
from orbit.core.paths import OrbitPaths
from orbit.core.sdkhost.providers import SdkConfigProvider
from orbit.sdk._state import ContextState, Identity
from orbit.sdk.config import PluginConfig
from orbit.sdk.errors import CapabilityUnavailable, ValidationFailed

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "max_notes": {"type": "integer", "minimum": 1, "maximum": 500},
        "prompt": {"type": "string"},
    },
}


@pytest.fixture
def setup(tmp_path: Path) -> tuple[ConfigurationManager, SdkConfigProvider, PluginConfig]:
    home = tmp_path / "home"
    (home / "config").mkdir(parents=True)
    schema_path = tmp_path / "config.schema.json"
    schema_path.write_text(json.dumps(SCHEMA), encoding="utf-8")
    manager = ConfigurationManager(OrbitPaths(home=home, plugins_dir=home / "plugins"))
    manager.load()
    provider = SdkConfigProvider(
        manager,
        defaults={"max_notes": 50},
        schema_path=schema_path,
        plugin_id="demo",
    )
    state = ContextState(
        Identity(
            plugin_id="demo",
            plugin_version="1.0.0",
            instance_id="instance-1",
            sdk_version="1.13.0",
        )
    )
    state.end_initialize()
    config = PluginConfig(state, provider, timeout=5)
    return manager, provider, config


async def test_valid_save_is_observed_by_on_change(
    setup: tuple[ConfigurationManager, SdkConfigProvider, PluginConfig],
) -> None:
    manager, _, config = setup
    received = []
    config.on_change(received.append)

    result = await config.save_async({"max_notes": 42}, if_revision=config.revision())

    assert result["config"]["max_notes"] == 42
    assert [(change.path, change.new) for change in received] == [("max_notes", 42)]
    file = manager.plugin_config_path("demo")
    assert "max_notes = 42" in file.read_text()


async def test_invalid_save_keeps_the_file_and_does_not_notify(
    setup: tuple[ConfigurationManager, SdkConfigProvider, PluginConfig],
) -> None:
    manager, _, config = setup
    revision = config.revision()
    received = []
    config.on_change(received.append)

    with pytest.raises(ValidationFailed):
        await config.save_async({"max_notes": 9999}, if_revision=revision)

    assert received == []
    assert not manager.plugin_config_path("demo").exists()


async def test_stale_revision_is_a_conflict(
    setup: tuple[ConfigurationManager, SdkConfigProvider, PluginConfig],
) -> None:
    _, _, config = setup
    with pytest.raises(ValidationFailed, match="conflict"):
        await config.save_async({"max_notes": 10}, if_revision="0" * 64)


async def test_a_stopped_context_refuses_writes(
    setup: tuple[ConfigurationManager, SdkConfigProvider, PluginConfig],
) -> None:
    _, _, config = setup
    state = config._state
    state.stopped = True
    with pytest.raises(CapabilityUnavailable):
        config.save({"max_notes": 10}, if_revision=config.revision())


def test_provider_refuses_another_plugin(
    setup: tuple[ConfigurationManager, SdkConfigProvider, PluginConfig],
) -> None:
    from orbit.sdk.errors import PermissionDenied

    _, provider, _ = setup
    with pytest.raises(PermissionDenied):
        provider.save("other", {"max_notes": 1}, None)


def test_provider_refuses_without_the_config_write_grant(
    tmp_path: Path,
) -> None:
    from types import SimpleNamespace

    from orbit.sdk.errors import PermissionDenied

    home = tmp_path / "home"
    (home / "config").mkdir(parents=True)
    manager = ConfigurationManager(OrbitPaths(home=home, plugins_dir=home / "plugins"))
    manager.load()

    class _Deny:
        def check(self, consumer: str, capability: str) -> SimpleNamespace:
            assert consumer == "plugin:demo"
            assert capability == "config:write:demo"
            return SimpleNamespace(allowed=False)

    provider = SdkConfigProvider(
        manager,
        defaults={},
        schema_path=None,
        plugin_id="demo",
        permission_manager=_Deny(),  # type: ignore[arg-type]
    )
    with pytest.raises(PermissionDenied):
        provider.save("demo", {"k": 1}, None)
