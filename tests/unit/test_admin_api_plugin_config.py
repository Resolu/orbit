"""Administration endpoints of the editable plugin configuration (prompt 15-10).

Contract (15-01 §6.4/§6.5, prompt §5.2): GET returns the masked effective
configuration, its revision, the manifest schema and defaults; PUT validates,
writes atomically and refuses a stale revision (409) or an incompatible
plugin state; every write is audited and no secret ever leaves the Core.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from orbit.core.api.models import PluginConfigUpdateRequest
from orbit.core.api.service import CoreAdminApi
from orbit.core.config.manager import ConfigurationManager
from orbit.core.errors import ErrorCode, NotFoundError, OrbitError
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.paths import OrbitPaths
from orbit.core.plugins.manager.results import PluginConfigDeclaration
from orbit.core.plugins.registry.registry import PluginNotFoundError
from orbit.core.plugins.registry.states import PluginState

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "max_notes": {"type": "integer", "minimum": 1, "maximum": 500},
        "prompt": {"type": "string"},
        "api_key": {"type": "string", "format": "password", "writeOnly": True},
    },
}
DEFAULTS = {"max_notes": 50}


class _FakePluginManager:
    def __init__(self) -> None:
        self.states = {
            "demo": PluginState.ACTIVE,
            "other": PluginState.ACTIVE,
            "gone": PluginState.UNINSTALLED_DATA,
        }

    def config_declaration(self, plugin_id: str) -> PluginConfigDeclaration:
        if plugin_id not in self.states:
            raise PluginNotFoundError(f"Unknown plugin {plugin_id!r}")
        return PluginConfigDeclaration(json_schema=SCHEMA, defaults=DEFAULTS)

    def get_state(self, plugin_id: str) -> PluginState:
        if plugin_id not in self.states:
            raise PluginNotFoundError(f"Unknown plugin {plugin_id!r}")
        return self.states[plugin_id]


class _Audit:
    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []

    def append(self, **kwargs: Any) -> None:
        self.entries.append(kwargs)


def _build(tmp_path: Path) -> tuple[CoreAdminApi, ConfigurationManager, _Audit]:
    home = tmp_path / "home"
    (home / "config").mkdir(parents=True)
    paths = OrbitPaths(home=home, plugins_dir=home / "plugins")
    configuration = ConfigurationManager(paths)
    configuration.load()
    audit = _Audit()
    configuration.set_audit_log(audit)
    admin = CoreAdminApi(
        home=home,
        plugin_manager=_FakePluginManager(),  # type: ignore[arg-type]
        event_bus=EventBus(),
        plugins_data_dir=home / "data" / "plugins",
        configuration=configuration,
        plugins_dir=home / "plugins",
    )
    return admin, configuration, audit


def test_get_masks_secrets_and_reports_the_revision(tmp_path: Path) -> None:
    admin, configuration, _ = _build(tmp_path)
    path = configuration.plugin_config_path("demo")
    path.parent.mkdir(parents=True)
    path.write_text('max_notes = 12\napi_key = "top-secret"\n')

    snapshot = admin.get_plugin_config("demo")

    assert snapshot.config["max_notes"] == 12
    assert snapshot.config["api_key"] == "***"
    assert "top-secret" not in snapshot.model_dump_json()
    assert len(snapshot.revision) == 64
    assert snapshot.schema_ is not None and snapshot.defaults == DEFAULTS
    assert snapshot.source.endswith("config.toml")


def test_get_with_keys_projects_paths(tmp_path: Path) -> None:
    admin, configuration, _ = _build(tmp_path)
    path = configuration.plugin_config_path("demo")
    path.parent.mkdir(parents=True)
    path.write_text('max_notes = 12\nprompt = "x"\n')

    snapshot = admin.get_plugin_config("demo", keys=["max_notes"])

    assert snapshot.config == {"max_notes": 12}


def test_unknown_plugin_is_404(tmp_path: Path) -> None:
    admin, _, _ = _build(tmp_path)
    with pytest.raises(NotFoundError):
        admin.get_plugin_config("ghost")


def test_update_writes_and_returns_masked(tmp_path: Path) -> None:
    admin, configuration, audit = _build(tmp_path)
    revision = admin.get_plugin_config("demo").revision

    result = admin.update_plugin_config(
        "demo",
        PluginConfigUpdateRequest(
            patch={"max_notes": 99, "api_key": "s3cr3t"}, if_revision=revision
        ),
        request_id="req_1",
    )

    assert result.saved is True
    assert result.config["max_notes"] == 99
    assert result.config["api_key"] == "***"
    assert "s3cr3t" not in result.model_dump_json()
    written = configuration.plugin_config_path("demo").read_text()
    assert "max_notes = 99" in written and "s3cr3t" in written
    assert audit.entries[-1]["result"] == "committed"
    assert audit.entries[-1]["details"]["keys"] == ["api_key", "max_notes"]


def test_update_invalid_patch_is_422_and_writes_nothing(tmp_path: Path) -> None:
    admin, configuration, _ = _build(tmp_path)
    revision = admin.get_plugin_config("demo").revision
    with pytest.raises(OrbitError) as error:
        admin.update_plugin_config(
            "demo",
            PluginConfigUpdateRequest(patch={"unknown": 1}, if_revision=revision),
        )
    assert error.value.code is ErrorCode.VALIDATION_FAILED
    assert not configuration.plugin_config_path("demo").exists()


def test_update_stale_revision_is_a_conflict(tmp_path: Path) -> None:
    admin, _, _ = _build(tmp_path)
    with pytest.raises(OrbitError) as error:
        admin.update_plugin_config(
            "demo",
            PluginConfigUpdateRequest(patch={"max_notes": 10}, if_revision="0" * 64),
        )
    assert error.value.code is ErrorCode.VALIDATION_FAILED
    assert error.value.details["reason"] == "conflict"


def test_update_incompatible_state_is_refused(tmp_path: Path) -> None:
    admin, _, _ = _build(tmp_path)
    with pytest.raises(OrbitError) as error:
        admin.update_plugin_config(
            "gone",
            PluginConfigUpdateRequest(patch={"max_notes": 10}, if_revision="0" * 64),
        )
    assert error.value.code is ErrorCode.VALIDATION_FAILED
    assert error.value.details["state"] == "uninstalled_data"


class _Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {}


async def test_http_plugin_config_routes(tmp_path: Path) -> None:
    admin, _, _ = _build(tmp_path)
    app = create_core_http_app(_Snapshot(), admin_api=admin)
    transport = httpx.ASGITransport(app=app)
    headers = {"Authorization": f"Bearer {admin.loopback_token}"}
    async with httpx.AsyncClient(transport=transport, base_url="http://orbit.test") as client:
        denied = await client.get("/api/core/plugins/demo/config")
        assert denied.status_code == 401

        snapshot = await client.get("/api/core/plugins/demo/config", headers=headers)
        assert snapshot.status_code == 200
        assert snapshot.json()["schema"]["type"] == "object"
        revision = snapshot.json()["revision"]

        saved = await client.put(
            "/api/core/plugins/demo/config",
            headers=headers,
            json={"patch": {"max_notes": 7}, "if_revision": revision},
        )
        assert saved.status_code == 200
        assert saved.json()["config"]["max_notes"] == 7

        conflict = await client.put(
            "/api/core/plugins/demo/config",
            headers=headers,
            json={"patch": {"max_notes": 8}, "if_revision": revision},
        )
        assert conflict.status_code == 409
        assert conflict.json()["error"]["details"]["reason"] == "conflict"

        invalid = await client.put(
            "/api/core/plugins/demo/config",
            headers=headers,
            json={"patch": {"unknown": 1}, "if_revision": saved.json()["revision"]},
        )
        assert invalid.status_code == 422

        missing = await client.get("/api/core/plugins/ghost/config", headers=headers)
        assert missing.status_code == 404
