"""Unit tests of the health administration endpoints with a wired
HealthMonitor (prompt 10-01 task 8, arch. 16 §7).

The monitor is a typed fake here: the endpoint contract and the projection
are checked; its real behaviour is covered by
``tests/integration/test_health_monitor.py``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.health.model import HealthLimits, HealthStatus, IncidentKind
from orbit.core.health.policy import HealthAction, HealthPolicy
from orbit.core.http.app import create_core_http_app
from orbit.core.plugins.registry.states import PluginState
from orbit.core.version import ORBIT_CORE_VERSION, ORBIT_SDK_VERSION

pytestmark = pytest.mark.unit

_TOKEN = "test-loopback-token"


class FakePluginManager:
    def __init__(self) -> None:
        self.states: dict[str, PluginState] = {}

    def add(self, plugin_id: str, state: PluginState) -> None:
        self.states[plugin_id] = state

    def get_state(self, plugin_id: str) -> PluginState:
        if plugin_id not in self.states:
            raise KeyError(plugin_id)
        return self.states[plugin_id]

    def list_plugins(self) -> list[Any]:
        return [
            SimpleNamespace(
                plugin_id=plugin_id,
                state=state,
                state_changed_at="2026-12-12T09:59:00+00:00",
            )
            for plugin_id, state in sorted(self.states.items())
        ]


class FakeHealthMonitor:
    """Typed stand-in exposing the IHealthMonitor read surface."""

    def __init__(self) -> None:
        self._incident = SimpleNamespace(
            incident_id="inc_1",
            timestamp="2026-12-12T10:00:00+00:00",
            plugin_id="alpha",
            kind=IncidentKind.HANDLER_TIMEOUT,
            severity="failure",
            message="handler timeout",
            details={"timeout": True},
            invocation_id="inv-1",
            action="restart",
            result="restart scheduled in 2.0s",
            consecutive_failures=2,
        )

    def snapshot(self, plugin_id: str) -> Any:
        return SimpleNamespace(
            plugin_id=plugin_id,
            status=HealthStatus.DEGRADED,
            cause="handler timeout",
            consecutive_failures=2,
            restart_attempts=1,
            declared_status=None,
            declared_message=None,
            last_heartbeat=None,
            last_check=None,
        )

    def policy_for(self, plugin_id: str) -> HealthPolicy:
        return HealthPolicy(on_failure=HealthAction.RESTART)

    def policy_is_configured(self, plugin_id: str) -> bool:
        return False

    def history(self, plugin_id: str, *, limit: int = 20) -> list[Any]:
        return [self._incident]

    def list_incidents(
        self,
        *,
        plugin_id: str | None = None,
        severity: str | None = None,
        since: str | None = None,
        limit: int = 200,
    ) -> list[Any]:
        return [self._incident]

    def count_incidents(
        self,
        *,
        plugin_id: str | None = None,
        severity: str | None = None,
        since: str | None = None,
    ) -> int:
        return 1

    def limits(self) -> HealthLimits:
        return HealthLimits()

    def global_summary(self) -> dict[str, Any]:
        return {
            "plugins_tracked": 1,
            "healthy": 0,
            "degraded": 1,
            "failed": 0,
            "incidents_total": 1,
            "limits": HealthLimits(),
        }


class _Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {"http-server": "running"}


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_TOKEN}"}


@pytest.fixture
async def admin() -> CoreAdminApi:
    bus = EventBus()
    await bus.start()
    manager = FakePluginManager()
    manager.add("alpha", PluginState.ACTIVE)
    manager.add("beta", PluginState.INSTALLED)
    api = CoreAdminApi(
        home=Path("/tmp/opencode/health-api"),
        plugin_manager=manager,  # type: ignore[arg-type]
        event_bus=bus,
        plugins_data_dir=Path("/tmp/opencode/health-api/data"),
        started_at=datetime.now(UTC),
        health_monitor=FakeHealthMonitor(),
    )
    api._token_store._token = _TOKEN
    yield api
    await bus.stop()


@pytest.fixture
def app(admin: CoreAdminApi) -> FastAPI:
    application = create_core_http_app(_Snapshot(), admin_api=admin)
    application.state.core_admin_api = admin
    return application


class TestPluginHealthEndpoint:
    async def test_monitor_projection_is_exposed(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/plugins/alpha/health", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "degraded"
        assert body["cause"] == "handler timeout"
        assert body["consecutive_failures"] == 2
        assert body["policy"]["on_failure"] == "restart"
        assert body["policy"]["configured"] is False
        assert body["incidents"][0]["kind"] == "handler_timeout"
        assert body["incidents"][0]["action"] == "restart"
        assert body["limits"]["best_effort"] is True
        assert body["limits"]["mode"] == "in-process"

    async def test_unknown_plugin_is_a_clean_404(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/plugins/ghost/health", headers=_headers())

        assert response.status_code == 404
        error = response.json()["error"]
        assert error["code"] == "NOT_FOUND"
        # API-ERR-002: no stack, no system path leaked.
        assert "Traceback" not in response.text
        assert "/tmp/" not in response.text

    async def test_plugin_without_policy_gets_the_default(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/plugins/beta/health", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        assert body["policy"]["max_consecutive_failures"] == 5
        assert body["policy"]["configured"] is False


class TestMonitoringReadEndpoints:
    """Prompt 10-02: additive cross-plugin reads consumed by the UI."""

    async def test_incidents_are_listed_with_filters(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get(
                "/api/core/health/incidents",
                params={"plugin_id": "alpha", "severity": "failure"},
                headers=_headers(),
            )

        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        assert body["items"][0]["kind"] == "handler_timeout"
        assert body["items"][0]["action"] == "restart"
        assert body["limits"]["mode"] == "in-process"
        # ERR-003: the cause is structured, never a raw stack.
        assert "Traceback" not in response.text

    async def test_plugin_overview_lists_every_plugin(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/health/plugins", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        by_id = {item["plugin_id"]: item for item in body["items"]}
        assert set(by_id) == {"alpha", "beta"}
        assert by_id["alpha"]["status"] == "degraded"
        assert by_id["alpha"]["consecutive_failures"] == 2
        assert by_id["alpha"]["policy"]["on_failure"] == "restart"
        assert by_id["alpha"]["last_transition"] == "2026-12-12T09:59:00+00:00"
        assert by_id["alpha"]["error"] is None
        assert body["limits"]["best_effort"] is True


class TestGlobalHealthEndpoint:
    async def test_health_summary_is_added(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/health", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        assert body["health"]["degraded"] == 1
        assert body["health"]["incidents_total"] == 1
        assert body["health"]["limits"]["subprocess_recommended"] is True

    async def test_health_carries_the_core_and_sdk_versions(self, app: FastAPI) -> None:
        """12-04 §5.1: the Core announces its versions in the discovery API."""
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/health", headers=_headers())

        body = response.json()
        assert body["core_version"] == ORBIT_CORE_VERSION
        assert body["sdk_version"] == ORBIT_SDK_VERSION


class TestVersionEndpoint:
    async def test_version_endpoint_reports_core_sdk_and_api_versions(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/version", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        assert body["core_version"] == ORBIT_CORE_VERSION
        assert body["sdk_version"] == ORBIT_SDK_VERSION
        assert body["api_versions"] == [1]

    async def test_version_endpoint_requires_the_loopback_token(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/version")

        assert response.status_code == 401
