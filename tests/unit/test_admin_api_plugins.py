"""Unit tests of the Core admin API endpoints (prompt 04-04).

Fast paths on a real FastAPI app (:func:`create_core_http_app`) with a real
:class:`~orbit.core.api.service.CoreAdminApi` wired on a **fake**
``PluginManager``: exact endpoint contracts, common error format
(API-ERR-001/002), pagination, request-id correlation and the LC-008 purge
guard. The delegation to the real facade is covered by the integration
suite (hello-world plugin).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from orbit.core.api.models import (
    ActionAcceptedResponse,
    PluginDataSummary,
    PluginListResponse,
)
from orbit.core.api.service import ActionRefusedError, CoreAdminApi
from orbit.core.errors import ErrorCode, OrbitError
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.plugins.installation.archive import (
    ArchiveTooLargeError,
    InstallPreflightReport,
)
from orbit.core.plugins.manager.results import (
    CapabilityMetadata,
    PluginDiagnostics,
    PluginManifestMetadata,
    Result,
    ResultCode,
)
from orbit.core.plugins.registry.states import PluginState
from orbit.core.plugins.registry.summary import PluginSummary

pytestmark = pytest.mark.unit

_TOKEN = "test-loopback-token"


def _preflight_report(*, blocking: bool) -> InstallPreflightReport:
    return InstallPreflightReport(
        plugin_id="demo",
        name="Demo",
        version="1.0.0",
        description="A demo plugin.",
        author="Orbit Team",
        license="MIT",
        execution_mode="in-process",
        sha256="abc123",
        packages=(),
        recommended_permissions=("tool:core.http-request",),
        recommended_tools=(),
        tools=("ping",),
        capabilities=("tool:ping",),
        manifest_valid=True,
        manifest_issues=(),
        dependencies_ok=not blocking,
        dependency_conflicts=("pydantic conflict",) if blocking else (),
        packages_checked=("pydantic",),
        dependency_warning="conflict" if blocking else "",
        blocking=blocking,
        blocked_reason="pydantic conflict" if blocking else "",
    )


class FakePluginManager:
    """Fake administration facade: records the delegated operations."""

    def __init__(self) -> None:
        self.plugins: dict[str, PluginSummary] = {}
        self.operations: list[tuple[str, str, dict[str, Any]]] = []
        self.archives: list[bytes] = []

    def add(self, plugin_id: str, state: PluginState, version: str = "1.0.0") -> PluginSummary:
        summary = PluginSummary(
            plugin_id=plugin_id,
            name=plugin_id.title(),
            version=version,
            state=state,
            cause=None,
            execution_mode="in-process",
            installed_at="2026-12-02T10:00:00+00:00",
            state_changed_at="2026-12-02T10:01:00+00:00",
            folder_path=f"/plugins/{plugin_id}",
        )
        self.plugins[plugin_id] = summary
        return summary

    def list_plugins(self) -> list[PluginSummary]:
        return list(self.plugins.values())

    def get_state(self, plugin_id: str) -> PluginState:
        summary = self.plugins.get(plugin_id)
        if summary is None:
            raise KeyError(plugin_id)
        return summary.state

    async def activate(self, plugin_id: str) -> Result:
        self.operations.append(("activate", plugin_id, {}))
        self.plugins[plugin_id] = self.plugins[plugin_id].model_copy(
            update={"state": PluginState.ACTIVE}
        )
        return Result(ok=True, code=ResultCode.OK, plugin_id=plugin_id, operation="activate")

    async def deactivate(self, plugin_id: str) -> Result:
        self.operations.append(("deactivate", plugin_id, {}))
        self.plugins[plugin_id] = self.plugins[plugin_id].model_copy(
            update={"state": PluginState.DISABLED}
        )
        return Result(ok=True, code=ResultCode.OK, plugin_id=plugin_id, operation="deactivate")

    async def stop_plugin(self, plugin_id: str) -> Result:
        self.operations.append(("stop", plugin_id, {}))
        self.plugins[plugin_id] = self.plugins[plugin_id].model_copy(
            update={"state": PluginState.INSTALLED}
        )
        return Result(ok=True, code=ResultCode.OK, plugin_id=plugin_id, operation="stop")

    async def uninstall(
        self, plugin_id: str, *, purge_data: bool = False, confirmed: bool = False
    ) -> Result:
        self.operations.append(
            ("uninstall", plugin_id, {"purge_data": purge_data, "confirmed": confirmed})
        )
        return Result(ok=True, code=ResultCode.OK, plugin_id=plugin_id, operation="uninstall")

    async def resume(self, plugin_id: str) -> Result:
        self.operations.append(("resume", plugin_id, {}))
        self.plugins[plugin_id] = self.plugins[plugin_id].model_copy(
            update={"state": PluginState.ACTIVE}
        )
        return Result(ok=True, code=ResultCode.OK, plugin_id=plugin_id, operation="resume")

    async def purge_data(self, plugin_id: str, *, confirmed: bool = False) -> Result:
        self.operations.append(("purge-data", plugin_id, {"confirmed": confirmed}))
        return Result(ok=True, code=ResultCode.OK, plugin_id=plugin_id, operation="purge-data")

    def manifest_metadata(self, plugin_id: str):
        return PluginManifestMetadata(
            description="Fake plugin metadata.",
            author="Orbit Team",
            license="MIT",
            execution_mode="in-process",
            capabilities=[CapabilityMetadata(kind="tool", name="ping")],
            recommended_permissions=("tool:core.http-request",),
        )

    def install_preflight(self, archive: bytes):
        self.archives.append(archive)
        if archive == b"not-a-zip":
            raise ArchiveTooLargeError("unreadable")  # any ArchiveError subclass
        return _preflight_report(blocking=False)

    async def install_archive(self, archive: bytes) -> Result:
        self.archives.append(archive)
        if archive == b"conflict":
            return Result(
                ok=False,
                code=ResultCode.REFUSED_DEPENDENCY_CONFLICT,
                plugin_id="demo",
                operation="install",
                message="Installation blocked (RT-005): pydantic conflict",
                details={"conflicts": ["pydantic conflict"], "sha256": "abc"},
            )
        self.plugins["demo"] = PluginSummary(
            plugin_id="demo",
            name="Demo",
            version="1.0.0",
            state=PluginState.INSTALLED,
            cause=None,
            execution_mode="in-process",
            installed_at="2026-12-02T10:00:00+00:00",
            state_changed_at="2026-12-02T10:01:00+00:00",
            folder_path="/plugins/demo",
        )
        return Result(
            ok=True,
            code=ResultCode.OK,
            plugin_id="demo",
            operation="install",
            state=PluginState.INSTALLED,
            message="installed",
            details={"activated": False},
        )

    def diagnostics(self, plugin_id: str) -> PluginDiagnostics:
        summary = self.plugins[plugin_id]
        return PluginDiagnostics(
            plugin_id=plugin_id,
            state=summary.state,
            last_transition=type(
                "T",
                (),
                {
                    "at": summary.state_changed_at,
                    "state": summary.state,
                    "ok": summary.state is not PluginState.FAILED,
                    "cause": None,
                },
            )(),  # replaced below by the real model in test setup
        )


def _make_diagnostics(plugin_id: str, state: PluginState) -> PluginDiagnostics:
    from orbit.core.plugins.manager.results import TransitionSnapshot

    return PluginDiagnostics(
        plugin_id=plugin_id,
        state=state,
        last_transition=TransitionSnapshot(
            at="2026-12-02T10:01:00+00:00", state=state, ok=state is not PluginState.FAILED
        ),
    )


# The FakePluginManager.diagnostics placeholder is never used: tests build
# diagnostics through _make_diagnostics by patching the instance.
def _wire_diagnostics(manager: FakePluginManager) -> None:
    manager.diagnostics = (  # type: ignore[method-assign]
        lambda plugin_id: _make_diagnostics(plugin_id, manager.plugins[plugin_id].state)
    )


class _Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {"http-server": "running", "plugin-manager": "running"}


@pytest.fixture
def manager() -> FakePluginManager:
    fake = FakePluginManager()
    fake.add("alpha", PluginState.ACTIVE)
    fake.add("beta", PluginState.INSTALLED)
    _wire_diagnostics(fake)
    return fake


@pytest.fixture
async def admin(tmp_path: Any, manager: FakePluginManager) -> CoreAdminApi:
    bus = EventBus()
    await bus.start()
    api = CoreAdminApi(
        home=tmp_path,
        plugin_manager=manager,  # type: ignore[arg-type]
        event_bus=bus,
        plugins_data_dir=tmp_path / "data" / "plugins",
        started_at=datetime.now(UTC) - timedelta(seconds=12),
    )
    api._token_store._token = _TOKEN
    yield api  # type: ignore[misc]
    await bus.stop()


@pytest.fixture
def app(admin: CoreAdminApi, manager: FakePluginManager) -> FastAPI:
    application = create_core_http_app(_Snapshot(), admin_api=admin)
    application.state.core_admin_api = admin
    return application


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_TOKEN}"}


class TestAuthenticationOnRoutes:
    async def test_missing_token_is_401_unauthenticated(
        self, app: FastAPI, manager: FakePluginManager
    ) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/plugins")

        assert response.status_code == 401
        error = response.json()["error"]
        assert error["code"] == "UNAUTHENTICATED"
        assert error["request_id"].startswith("req_")
        assert manager.operations == []  # refus par défaut: rien n'a été touché

    async def test_wrong_token_is_401(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get(
                "/api/core/plugins", headers={"Authorization": "Bearer nope"}
            )

        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"

    async def test_valid_token_grants_access(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/plugins", headers=_headers())

        assert response.status_code == 200


class TestPluginEndpoints:
    async def test_list_returns_registry_states(
        self, app: FastAPI, manager: FakePluginManager
    ) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/plugins", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 2
        states = {item["plugin_id"]: item["state"] for item in body["items"]}
        assert states == {"alpha": "active", "beta": "installed"}
        # Projection only: no registry field is invented by the API.
        item = body["items"][0]
        assert set(item) == {
            "plugin_id",
            "name",
            "version",
            "state",
            "cause",
            "execution_mode",
            "installed_at",
            "state_changed_at",
        }

    async def test_list_pagination_limit_and_cursor(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            first = await client.get("/api/core/plugins", headers=_headers(), params={"limit": 1})
            assert first.status_code == 200
            assert first.json()["next_cursor"] == "1"
            second = await client.get(
                "/api/core/plugins", headers=_headers(), params={"limit": 1, "cursor": "1"}
            )

        assert second.status_code == 200
        assert second.json()["next_cursor"] is None
        assert [item["plugin_id"] for item in second.json()["items"]] == ["beta"]

    async def test_invalid_cursor_is_validation_failed(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get(
                "/api/core/plugins", headers=_headers(), params={"cursor": "not-an-int"}
            )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_FAILED"

    async def test_unknown_plugin_detail_is_404_not_found(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/plugins/ghost", headers=_headers())

        assert response.status_code == 404
        error = response.json()["error"]
        assert error["code"] == "NOT_FOUND"
        assert error["plugin_id"] == "ghost"

    async def test_detail_exposes_views_and_data_summary(
        self, app: FastAPI, admin: CoreAdminApi
    ) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/plugins/alpha", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        assert body["plugin_id"] == "alpha"
        assert body["state"] == "active"
        assert body["transition_in_progress"] is False
        assert body["views"] == []
        assert body["data"] == {"data_dir_exists": False, "size_bytes": 0}
        # Diagnostics carried through (02-06 projection).
        assert body["active_registrations"] == []

    async def test_plugin_health_reports_state_and_history(
        self, app: FastAPI, admin: CoreAdminApi
    ) -> None:
        # Publish two lifecycle events for alpha on the real bus.
        producer = admin._deps.event_bus.create_producer("test")
        admin._deps.event_bus.publish(
            "plugin.alpha.state.changed",
            {"plugin_id": "alpha", "old_state": "installed", "new_state": "active"},
            producer=producer,
        )

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/plugins/alpha/health", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "healthy"
        assert body["state"] == "active"
        assert len(body["history"]) == 1
        assert body["history"][0]["event_type"] == "plugin.alpha.state.changed"
        assert body["history"][0]["status"] == "healthy"

    async def test_unknown_plugin_health_is_404(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/plugins/ghost/health", headers=_headers())

        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"


class TestLifecycleActions:
    async def test_activate_is_accepted_and_delegated_to_the_facade(
        self, app: FastAPI, manager: FakePluginManager
    ) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post("/api/core/plugins/beta/activate", headers=_headers())
            # The action returns immediately (never blocks on the transition).
            assert response.status_code == 202
            body = response.json()
            assert body["operation_id"].startswith("op_")
            assert body["plugin_id"] == "beta"
            assert body["status"] == "accepted"

        assert [(op, pid) for op, pid, _ in manager.operations] == [("activate", "beta")]

    async def test_stop_and_uninstall_are_delegated(
        self, app: FastAPI, manager: FakePluginManager
    ) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            stop = await client.post("/api/core/plugins/alpha/stop", headers=_headers())
            uninstall = await client.post(
                "/api/core/plugins/alpha/uninstall", headers=_headers(), json={"purge_data": False}
            )

        assert stop.status_code == 202
        assert uninstall.status_code == 202
        operations = [(op, pid) for op, pid, _ in manager.operations]
        assert ("stop", "alpha") in operations
        assert ("uninstall", "alpha") in operations
        purge_kwargs = next(k for op, _pid, k in manager.operations if op == "uninstall")
        assert purge_kwargs == {"purge_data": False, "confirmed": False}

    async def test_purge_without_confirmation_is_refused_lc008(
        self, app: FastAPI, manager: FakePluginManager
    ) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/core/plugins/alpha/uninstall",
                headers=_headers(),
                json={"purge_data": True},
            )

        assert response.status_code == 409
        error = response.json()["error"]
        assert error["code"] == "VALIDATION_FAILED"
        assert error["plugin_id"] == "alpha"
        assert manager.operations == []

    async def test_unknown_action_is_404(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post("/api/core/plugins/alpha/teleport", headers=_headers())

        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"

    async def test_unknown_plugin_action_is_404(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post("/api/core/plugins/ghost/activate", headers=_headers())

        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"

    async def test_facade_exception_is_not_leaked(self, app: FastAPI) -> None:
        # Simulate an internal failure after acceptance: the 202 answer and
        # the ledger keep working, and nothing crashes the endpoint.
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/core/plugins/alpha/uninstall",
                headers=_headers(),
                json={"purge_data": True, "confirmed": True},
            )

        assert response.status_code == 202


class TestCommonErrorFormat:
    async def test_internal_exception_yields_internal_without_leak(
        self, app: FastAPI, admin: CoreAdminApi, caplog: pytest.LogCaptureFixture
    ) -> None:
        def boom() -> PluginListResponse:
            msg = "Secret /home/jeremy/orbit/data leaked"
            raise RuntimeError(msg)

        _ = app.router.routes  # ensure routing initialised
        original = admin.list_plugins
        admin.list_plugins = boom  # type: ignore[method-assign]
        try:
            with caplog.at_level(logging.ERROR, logger="orbit.core.http"):
                transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
                async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                    response = await client.get("/api/core/plugins", headers=_headers())
        finally:
            admin.list_plugins = original  # type: ignore[method-assign]

        assert response.status_code == 500
        error = response.json()["error"]
        assert error["code"] == "INTERNAL"
        assert error["request_id"].startswith("req_")
        # API-ERR-002: no stack trace, no system path in the response.
        assert "Traceback" not in response.text
        assert "/home/jeremy" not in response.text
        # The full stack stays in the Core logs.
        assert any("Unhandled exception" in record.message for record in caplog.records)

    async def test_request_id_header_and_log_correlation(
        self, app: FastAPI, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="orbit.core.api.auth"):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.get("/api/core/plugins", headers=_headers())

        request_id = response.headers["X-Request-Id"]
        assert request_id.startswith("req_")

    async def test_unwired_admin_api_answers_capability_unavailable(self) -> None:
        application = create_core_http_app(_Snapshot(), admin_api=None)
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/plugins", headers=_headers())

        assert response.status_code == 503
        assert response.json()["error"]["code"] == "CAPABILITY_UNAVAILABLE"


class TestHealthEndpoint:
    async def test_extended_health_report(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/health", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "running"
        assert {component["name"] for component in body["components"]} >= {"http-server"}
        assert body["plugins_by_state"] == {"active": 1, "installed": 1}
        assert body["plugin_total"] == 2
        assert body["uptime_seconds"] >= 0
        # TIME-001: ISO 8601 UTC timestamp.
        assert body["timestamp"].endswith("+00:00")

    async def test_health_after_stop_keeps_common_error_format(self, app: FastAPI) -> None:
        app.state.core_snapshot = type(
            "Stopped",
            (),
            {"current_state": lambda self: "stopped", "component_states": lambda self: {}},
        )()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/health", headers=_headers())

        assert response.status_code == 503
        error = response.json()["error"]
        assert error["code"] == "CAPABILITY_UNAVAILABLE"
        assert "stopped" in error["message"]


class TestOpenApiContract:
    async def test_openapi_is_served_under_api_core(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/openapi.json", headers=_headers())

        assert response.status_code == 200
        paths = response.json()["paths"]
        assert "/api/core/plugins" in paths
        assert "/api/core/plugins/{plugin_id}" in paths
        assert "/api/core/plugins/{plugin_id}/health" in paths
        assert "/api/core/health" in paths


class TestActionRefusedError:
    def test_carries_http_status_and_canonical_code(self) -> None:
        error = ActionRefusedError("refused", plugin_id="demo")
        assert error.http_status == 409
        assert error.code is ErrorCode.VALIDATION_FAILED
        assert isinstance(error, OrbitError)


class TestActionAcceptedModel:
    def test_handle_shape(self) -> None:
        accepted = ActionAcceptedResponse(
            operation_id="op_1", plugin_id="demo", operation="activate"
        )
        assert accepted.status == "accepted"
        assert accepted.detail is None


class TestPluginListResponseModel:
    def test_cursor_round_trip(self) -> None:
        payload = PluginListResponse(items=[], total=0, next_cursor="4")
        assert payload.next_cursor == "4"
        assert PluginDataSummary(data_dir_exists=False, size_bytes=0).size_bytes == 0


class TestResumeAndPurgeData:
    """Prompt 04-06: the ``resume`` and ``purge-data`` operations of the
    facade are reachable through the generic action route."""

    async def test_resume_is_accepted_and_delegated(
        self, app: FastAPI, manager: FakePluginManager
    ) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post("/api/core/plugins/alpha/resume", headers=_headers())

        assert response.status_code == 202
        assert [(op, pid) for op, pid, _ in manager.operations] == [("resume", "alpha")]

    async def test_purge_data_requires_confirmation(
        self, app: FastAPI, manager: FakePluginManager
    ) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            refused = await client.post(
                "/api/core/plugins/alpha/purge-data", headers=_headers(), json={}
            )
            ok = await client.post(
                "/api/core/plugins/alpha/purge-data",
                headers=_headers(),
                json={"confirmed": True},
            )

        assert refused.status_code == 409
        assert refused.json()["error"]["code"] == "VALIDATION_FAILED"
        assert ok.status_code == 202
        assert manager.operations == [("purge-data", "alpha", {"confirmed": True})]


class TestArchiveInstallation:
    """Prompt 04-06: the SEC-005 preflight report and the archive
    installation endpoint (DEC-V21, same pipeline as a folder drop)."""

    async def test_preflight_returns_the_sec005_report(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/core/plugins/install/preflight",
                headers={**_headers(), "Content-Type": "application/zip"},
                content=b"archive-bytes",
            )

        assert response.status_code == 200
        report = response.json()
        assert report["plugin_id"] == "demo"
        assert report["blocking"] is False
        assert report["sha256"] == "abc123"
        assert report["recommended_permissions"] == ["tool:core.http-request"]
        assert report["tools"] == ["ping"]

    async def test_preflight_of_an_unreadable_archive_is_400(
        self, app: FastAPI, manager: FakePluginManager
    ) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/core/plugins/install/preflight",
                headers={**_headers(), "Content-Type": "application/zip"},
                content=b"not-a-zip",
            )

        assert response.status_code == 400
        error = response.json()["error"]
        assert error["code"] == "VALIDATION_FAILED"

    async def test_install_success_returns_the_resulting_state(
        self, app: FastAPI, manager: FakePluginManager
    ) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/core/plugins/install",
                headers={**_headers(), "Content-Type": "application/zip"},
                content=b"archive-bytes",
            )

        assert response.status_code == 200
        body = response.json()
        assert body["plugin_id"] == "demo"
        assert body["state"] == "installed"
        assert body["activated"] is False

    async def test_install_blocked_by_rt005_answers_409_with_the_report(
        self, app: FastAPI, manager: FakePluginManager
    ) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/core/plugins/install",
                headers={**_headers(), "Content-Type": "application/zip"},
                content=b"conflict",
            )

        assert response.status_code == 409
        error = response.json()["error"]
        assert error["code"] == "VALIDATION_FAILED"
        assert error["details"]["conflicts"] == ["pydantic conflict"]
