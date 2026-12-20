"""Unit tests for the settings-page administration endpoints (prompt 04-11).

Covered contract (ui 14, arch. 15 §2/§5):

- ``GET /api/core/config``: effective configuration, schema defaults,
  restart-required field list, no secret (CFG-003);
- ``PUT /api/core/config``: pydantic validation, atomic TOML write,
  revalidation through the ConfigurationManager, change/restart reporting,
  invalid payload leaves both file and active config untouched;
- ``GET /api/core/system/info``: versions and resolved directories;
- ``POST /api/core/system/restart``: explicit confirmation, callback wired;
- ``POST /api/core/system/check-updates``: honest v1 status.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from orbit.core.api.service import CoreAdminApi
from orbit.core.config.manager import ConfigurationManager
from orbit.core.config.writer import config_to_toml
from orbit.core.errors import ErrorCode
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.paths import OrbitPaths
from orbit.core.plugins.registry.states import PluginState


class _FakeManager:
    def list_plugins(self):
        return [
            type(
                "P",
                (),
                {
                    "plugin_id": "demo-plugin",
                    "name": "Demo Plugin",
                    "version": "1.0.0",
                    "state": PluginState.ACTIVE,
                    "cause": None,
                    "execution_mode": "in-process",
                    "installed_at": None,
                    "state_changed_at": None,
                },
            )()
        ]


def _build(tmp_path: Path, *, restart_callback=None) -> tuple[CoreAdminApi, ConfigurationManager]:
    home = tmp_path / "home"
    plugins_dir = home / "plugins"
    (home / "config").mkdir(parents=True)
    (home / "config" / "orbit.toml").write_text(
        "\n".join(
            [
                "schema_version = 1",
                "[server]",
                'host = "127.0.0.1"',
                "port = 8420",
                "",
                "[logs]",
                'level = "info"',
                "retention_days = 14",
                "",
            ]
        ),
        encoding="utf-8",
    )
    paths = OrbitPaths(home=home, plugins_dir=plugins_dir)
    configuration = ConfigurationManager(paths)
    configuration.load()
    admin = CoreAdminApi(
        home=home,
        plugin_manager=_FakeManager(),
        event_bus=EventBus(),
        plugins_data_dir=home / "data" / "plugins",
        configuration=configuration,
        plugins_dir=plugins_dir,
        restart_callback=restart_callback,
    )
    return admin, configuration


def test_get_configuration_returns_effective_values_and_defaults(tmp_path: Path) -> None:
    admin, _ = _build(tmp_path)

    body = admin.get_configuration()

    assert body.schema_version == 1
    assert body.config["server"]["port"] == 8420
    assert body.config["logs"]["level"] == "info"
    assert body.defaults["server"]["port"] == 8420
    assert body.config_path.endswith("orbit.toml")
    assert "server.port" in body.restart_required_fields
    # CFG-003: no secrets section can ever be surfaced.
    assert "secrets" not in body.config


def test_update_configuration_writes_and_reports_restart(tmp_path: Path) -> None:
    admin, configuration = _build(tmp_path)
    payload = configuration.get_global().model_dump(mode="json")
    payload["server"]["port"] = 9123

    result = admin.update_configuration(payload, request_id="req_test")

    assert result.config["server"]["port"] == 9123
    assert "server.port" in result.changed
    assert result.restart_required is True
    assert result.restart_required_fields == ["server.port"]
    written = configuration.config_path.read_text(encoding="utf-8")
    assert "port = 9123" in written
    assert configuration.get_global().server.port == 9123


def test_update_configuration_hot_change_does_not_require_restart(tmp_path: Path) -> None:
    admin, configuration = _build(tmp_path)
    payload = configuration.get_global().model_dump(mode="json")
    payload["plugins"]["stop_timeout_seconds"] = 12.5

    result = admin.update_configuration(payload)

    assert result.config["plugins"]["stop_timeout_seconds"] == 12.5
    assert result.restart_required is False
    assert result.restart_required_fields == []


def test_update_configuration_invalid_payload_keeps_file_and_state(tmp_path: Path) -> None:
    admin, configuration = _build(tmp_path)
    before = configuration.config_path.read_text(encoding="utf-8")
    payload = configuration.get_global().model_dump(mode="json")
    payload["server"]["port"] = 70000  # out of the 1..65535 range

    with pytest.raises(Exception) as caught:
        admin.update_configuration(payload)

    error = caught.value
    assert getattr(error, "code", None) == ErrorCode.VALIDATION_FAILED
    details = getattr(error, "details", {}) or {}
    assert details["violations"][0]["path"] == "server.port"
    assert configuration.config_path.read_text(encoding="utf-8") == before
    assert configuration.get_global().server.port == 8420


def test_update_configuration_refuses_unknown_secret_section(tmp_path: Path) -> None:
    admin, configuration = _build(tmp_path)
    payload = configuration.get_global().model_dump(mode="json")
    payload["secrets"] = {"token": "must-never-be-stored"}

    with pytest.raises(Exception) as caught:
        admin.update_configuration(payload)

    assert getattr(caught.value, "code", None) == ErrorCode.VALIDATION_FAILED
    assert "must-never-be-stored" not in configuration.config_path.read_text(encoding="utf-8")


def test_system_info_reports_versions_and_directories(tmp_path: Path) -> None:
    admin, configuration = _build(tmp_path)

    info = admin.system_info()

    assert info.core_version == "0.1.0"
    assert info.sdk_version == "1.13.0"
    assert info.python_version
    assert info.platform
    assert info.home == str(tmp_path / "home")
    assert info.plugins_dir == str(tmp_path / "home" / "plugins")
    assert info.config_path == str(configuration.config_path)
    assert info.restart_supported is False


def test_restart_requires_confirmation_and_calls_the_callback(tmp_path: Path) -> None:
    calls: list[str] = []
    admin, _ = _build(tmp_path, restart_callback=lambda: calls.append("restart"))

    with pytest.raises(Exception) as caught:
        admin.request_restart(confirmed=False)
    assert getattr(caught.value, "http_status", None) == 422
    assert calls == []

    accepted = admin.request_restart(confirmed=True)

    assert accepted.accepted is True
    assert accepted.mode == "process-reexec"
    assert calls == ["restart"]


def test_restart_without_callback_is_explicitly_unavailable(tmp_path: Path) -> None:
    admin, _ = _build(tmp_path)

    with pytest.raises(Exception) as caught:
        admin.request_restart(confirmed=True)

    assert getattr(caught.value, "code", None) == ErrorCode.CAPABILITY_UNAVAILABLE


def test_check_updates_is_honest_and_never_simulates_a_check(tmp_path: Path) -> None:
    admin, _ = _build(tmp_path)

    status = admin.check_updates()

    assert status.checked is False
    assert status.current_version == "0.1.0"
    assert status.latest_version is None
    assert status.update_available is False
    assert status.status == "unavailable"


def test_toml_writer_round_trips_through_tomllib(tmp_path: Path) -> None:
    import tomllib

    _, configuration = _build(tmp_path)
    config = configuration.get_global()
    text = config_to_toml(config)
    parsed = tomllib.loads(text)

    assert parsed["schema_version"] == 1
    assert parsed["server"]["port"] == 8420
    assert parsed["logs"]["level"] == "info"
    assert parsed["plugins"]["auto_activate"] is True


# --------------------------------------------------------------- HTTP routes ---
#
# One thin pass over the real router + common error format (arch. 10 §9). The
# behaviour itself is covered above; this guards the wire contract the UI
# consumes (paths, statuses, envelope).


class _Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {}


def _http_app(admin: CoreAdminApi):
    return create_core_http_app(_Snapshot(), admin_api=admin)


def _headers(admin: CoreAdminApi) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin.loopback_token}"}


async def test_http_settings_routes_contract(tmp_path: Path) -> None:
    admin, configuration = _build(tmp_path)
    transport = httpx.ASGITransport(app=_http_app(admin))
    async with httpx.AsyncClient(transport=transport, base_url="http://orbit.test") as client:
        # Unauthenticated: the loopback token is mandatory (API-AUTH-001).
        denied = await client.get("/api/core/config")
        assert denied.status_code == 401
        assert denied.json()["error"]["code"] == "UNAUTHENTICATED"

        snapshot = await client.get("/api/core/config", headers=_headers(admin))
        assert snapshot.status_code == 200
        assert snapshot.json()["config"]["server"]["port"] == 8420

        info = await client.get("/api/core/system/info", headers=_headers(admin))
        assert info.status_code == 200
        assert info.json()["core_version"] == "0.1.0"

        invalid = configuration.get_global().model_dump(mode="json")
        invalid["server"]["port"] = 0
        rejected = await client.put(
            "/api/core/config", headers=_headers(admin), json={"config": invalid}
        )
        assert rejected.status_code == 422
        body = rejected.json()["error"]
        assert body["code"] == "VALIDATION_FAILED"
        assert body["details"]["violations"][0]["path"] == "server.port"

        unconfirmed = await client.post(
            "/api/core/system/restart", headers=_headers(admin), json={"confirmed": False}
        )
        assert unconfirmed.status_code == 422

        unwired = await client.post(
            "/api/core/system/restart", headers=_headers(admin), json={"confirmed": True}
        )
        assert unwired.status_code == 503
        assert unwired.json()["error"]["code"] == "CAPABILITY_UNAVAILABLE"

        updates = await client.post("/api/core/system/check-updates", headers=_headers(admin))
        assert updates.status_code == 200
        assert updates.json()["status"] == "unavailable"


async def test_http_put_config_persists_and_reports_restart(tmp_path: Path) -> None:
    admin, configuration = _build(tmp_path)
    transport = httpx.ASGITransport(app=_http_app(admin))
    payload = configuration.get_global().model_dump(mode="json")
    payload["server"]["port"] = 9123
    async with httpx.AsyncClient(transport=transport, base_url="http://orbit.test") as client:
        saved = await client.put(
            "/api/core/config", headers=_headers(admin), json={"config": payload}
        )
    assert saved.status_code == 200
    result = saved.json()
    assert result["config"]["server"]["port"] == 9123
    assert result["restart_required"] is True
    assert result["restart_required_fields"] == ["server.port"]
    assert "port = 9123" in configuration.config_path.read_text(encoding="utf-8")
