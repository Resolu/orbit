"""HTTP contract of the web-session routes and the asset service (prompt 15-03).

A real FastAPI application (:func:`create_core_http_app`), a real
``CoreAdminApi`` loopback guard and the real ``WebSessionRegistry``: the
ticket route is exercised without any administration authentication, and the
session routes with it (15-01 §5.4/§5.12).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.plugins.registry.states import PluginState
from orbit.core.plugins.registry.summary import PluginSummary
from orbit.core.ui.bridge import RegisteredView
from orbit.core.ui.descriptors import ViewDescriptorRegistry
from orbit.core.ui.view_actions import ViewActionDispatcher, ViewActionRegistry
from orbit.core.ui.web_assets import WebSessionRegistry

pytestmark = pytest.mark.unit

TOKEN = "test-loopback-token"
PLUGIN_ID = "web-demo"
VIEW_ID = "board"

MANIFEST = f"""\
apiVersion: 1
id: {PLUGIN_ID}
name: Web Demo
version: 1.0.0
description: Web view test plugin.
orbit:
  min: "0.1.0"
sdk:
  min: "1.0.0"
entry:
  module: plugin
  factory: create_plugin
ui:
  version: "1.1.0"
  navigation:
    - id: board
      label: Board
      icon: bot
      route: /plugins/{PLUGIN_ID}/board
      renderer: web
      permission: plugin:web-demo:report
      web:
        entry: index.html
        assets: web
        bridge_version: "1"
        bridge: [theme, notify, navigate]
"""

ASSETS = {
    "index.html": "<!doctype html><html><head>"
    '<script src="./__orbit__/bridge.js"></script></head>'
    '<body><h1>Board</h1><script src="./app.js"></script></body></html>',
    "app.js": "console.log('board');\n",
    "styles.css": "body { color: var(--orbit-color-text-primary); }\n",
    "data.json": '{"ok": true}\n',
    "secret.txt": "TOP-SECRET-OUTSIDE\n",
}


class Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {}


class FakePluginManager:
    def __init__(self, summaries: list[PluginSummary]) -> None:
        self._summaries = summaries

    def list_plugins(self) -> list[PluginSummary]:
        return list(self._summaries)


class FakeUiBridge:
    def __init__(self, views: tuple[RegisteredView, ...]) -> None:
        self._views = views

    def views(self, plugin_id: str | None = None) -> tuple[RegisteredView, ...]:
        if plugin_id is None:
            return self._views
        return tuple(view for view in self._views if view.plugin_id == plugin_id)


def _summary(plugin_id: str, state: PluginState) -> PluginSummary:
    return PluginSummary(
        plugin_id=plugin_id,
        name=plugin_id.title(),
        version="1.0.0",
        state=state,
        cause=None,
        execution_mode="in-process",
        installed_at="2026-12-18T10:00:00+00:00",
        state_changed_at="2026-12-18T10:01:00+00:00",
        folder_path=f"/plugins/{plugin_id}",
    )


def _view(
    *,
    renderer: str = "web",
    permission: str | None = "plugin:web-demo:report",
    web_entry: str | None = "index.html",
) -> RegisteredView:
    return RegisteredView(
        view_id=f"{PLUGIN_ID}.{VIEW_ID}",
        plugin_id=PLUGIN_ID,
        label="Board",
        icon="bot",
        route=f"/plugins/{PLUGIN_ID}/{VIEW_ID}",
        section="default",
        permission=permission,
        title=None,
        description=None,
        shortcuts=(),
        ui_version="1.1.0",
        renderer=renderer,
        web_entry=web_entry,
    )


def _write_plugin(tmp_path: Path) -> Path:
    plugin_dir = tmp_path / "plugins" / PLUGIN_ID
    (plugin_dir / "web").mkdir(parents=True)
    (plugin_dir / "orbit.plugin.yaml").write_text(MANIFEST, encoding="utf-8")
    for name, body in ASSETS.items():
        (plugin_dir / "web" / name).write_text(body, encoding="utf-8")
    return tmp_path / "plugins"


@pytest.fixture
async def admin(tmp_path: Path) -> CoreAdminApi:
    bus = EventBus()
    await bus.start()
    api = CoreAdminApi(
        home=tmp_path,
        plugin_manager=FakePluginManager([_summary(PLUGIN_ID, PluginState.ACTIVE)]),  # type: ignore[arg-type]
        event_bus=bus,
        ui_bridge=FakeUiBridge((_view(),)),  # type: ignore[arg-type]
        plugins_data_dir=tmp_path / "data" / "plugins",
        started_at=datetime.now(UTC),
    )
    api._token_store._token = TOKEN
    yield api  # type: ignore[misc]
    await bus.stop()


def _registry(
    tmp_path: Path,
    *,
    state: str | None = "active",
    renderer: str = "web",
    permission_allowed: bool = True,
    web_entry: str | None = "index.html",
) -> WebSessionRegistry:
    plugins_dir = _write_plugin(tmp_path)
    view = _view(renderer=renderer, web_entry=web_entry)
    return WebSessionRegistry(
        plugins_dir,
        view_lookup=lambda _plugin_id: (view,),
        plugin_state=lambda _plugin_id: state,
        permission_check=lambda _capability: permission_allowed,
        core_origin="http://127.0.0.1:8765",
    )


def _app(admin: CoreAdminApi, registry: WebSessionRegistry) -> FastAPI:
    application = create_core_http_app(Snapshot(), admin_api=admin)
    application.state.web_sessions = registry
    return application


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


INVOKE_DESCRIPTOR: dict[str, Any] = {
    "format": "orbit.view/1",
    "view_id": f"{PLUGIN_ID}.{VIEW_ID}",
    "revision": 1,
    "locale": "en",
    "state": {},
    "root": {
        "id": "board-panel",
        "type": "Panel",
        "variant": "standard",
        "children": [
            {
                "id": "run-button",
                "type": "Button",
                "variant": "primary",
                "label": {"key": "view.board.run"},
                "action": "run",
                "a11y": {"name_key": "view.board.run"},
            }
        ],
    },
    "actions": {
        "run": {
            "kind": "invoke",
            "invocation_id": "9c3f1b2a-4d6e-4a2f-9b41-8f0c2f1e7a55",
            "handler": "run",
        }
    },
}


class _Decision:
    def __init__(self, allowed: bool) -> None:
        self.allowed = allowed


class _PermissionManager:
    def __init__(self, allowed: bool = True) -> None:
        self.allowed = allowed
        self.calls: list[tuple[str, str]] = []

    def evaluate(self, consumer: str, capability: str) -> _Decision:
        self.calls.append((consumer, capability))
        return _Decision(self.allowed)


class _Audit:
    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []

    def append(self, **kwargs: Any) -> None:
        self.entries.append(kwargs)


class _InvokeStack:
    def __init__(
        self,
        app: FastAPI,
        *,
        actions: ViewActionRegistry,
        permissions: _PermissionManager,
        audit: _Audit,
    ) -> None:
        self.app = app
        self.actions = actions
        self.permissions = permissions
        self.audit = audit


async def _invoke_stack(
    admin: CoreAdminApi,
    *,
    handler: Any = None,
    permission_allowed: bool = True,
    wired: bool = True,
) -> _InvokeStack:
    bus = EventBus()
    await bus.start()
    bridge = FakeUiBridge((_view(renderer="declarative", web_entry=None),))
    descriptors = ViewDescriptorRegistry(bus, ui_bridge=bridge)  # type: ignore[arg-type]
    await descriptors.start()
    descriptors.publish(PLUGIN_ID, dict(INVOKE_DESCRIPTOR))
    actions = ViewActionRegistry(bus, ui_bridge=bridge)
    await actions.start()
    actions.register(
        PLUGIN_ID,
        "run",
        handler if handler is not None else (lambda args: {"seen": args}),
    )
    permissions = _PermissionManager(permission_allowed)
    audit = _Audit()
    application = create_core_http_app(Snapshot(), admin_api=admin)
    application.state.view_descriptor_registry = descriptors
    application.state.view_action_registry = actions
    if wired:
        application.state.view_action_dispatcher = ViewActionDispatcher(
            registry=actions,
            descriptors=descriptors,
            ui_bridge=bridge,
            permission_manager=permissions,
            audit_log=audit,
            timeout=1.0,
        )
    # Keep the bus alive with the app for the duration of the test.
    application.state._test_bus = bus
    return _InvokeStack(application, actions=actions, permissions=permissions, audit=audit)


async def _post_invoke(
    client: httpx.AsyncClient,
    *,
    action: str = "run",
    invocation_id: str = "9c3f1b2a-4d6e-4a2f-9b41-8f0c2f1e7a55",
    args: dict[str, Any] | None = None,
) -> httpx.Response:
    return await client.post(
        f"/api/plugins/{PLUGIN_ID}/ui/invoke",
        headers={**_headers(), "Content-Type": "application/json"},
        json={
            "view_id": f"{PLUGIN_ID}.{VIEW_ID}",
            "action": action,
            "invocation_id": invocation_id,
            "args": args or {},
        },
    )


class TestInvokeRoute:
    async def test_valid_action_runs_the_handler_and_returns_the_payload(
        self, admin: CoreAdminApi
    ) -> None:
        stack = await _invoke_stack(admin, handler=lambda args: {"echo": args.get("value")})
        try:
            async with _client(stack.app) as client:
                response = await _post_invoke(client, args={"value": 3})
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["status"] == "completed"
            assert body["payload"] == {"echo": 3}
            assert stack.audit.entries[0]["result"] == "completed"
        finally:
            await stack.app.state._test_bus.stop()

    async def test_unknown_action_and_invalid_uuid_are_typed(self, admin: CoreAdminApi) -> None:
        stack = await _invoke_stack(admin)
        try:
            async with _client(stack.app) as client:
                unknown = await _post_invoke(client, action="missing")
                invalid = await _post_invoke(client, invocation_id="not-a-uuid")
            assert unknown.status_code == 404
            assert unknown.json()["error"]["code"] == "NOT_FOUND"
            assert invalid.status_code == 422
            assert invalid.json()["error"]["code"] == "VALIDATION_FAILED"
        finally:
            await stack.app.state._test_bus.stop()

    async def test_permission_denied_is_403_and_audited(self, admin: CoreAdminApi) -> None:
        stack = await _invoke_stack(admin, permission_allowed=False)
        try:
            async with _client(stack.app) as client:
                response = await _post_invoke(client)
            assert response.status_code == 403
            assert response.json()["error"]["code"] == "PERMISSION_DENIED"
            assert stack.permissions.calls == [("user", "plugin:web-demo:report")]
            assert stack.audit.entries[0]["result"] == "denied"
        finally:
            await stack.app.state._test_bus.stop()

    async def test_plugin_exception_is_masked_with_request_id(self, admin: CoreAdminApi) -> None:
        def boom(args: dict[str, Any]) -> str:
            raise RuntimeError("secret /tmp/plugin.py")

        stack = await _invoke_stack(admin, handler=boom)
        try:
            async with _client(stack.app) as client:
                response = await _post_invoke(client)
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["status"] == "failed"
            assert body["error"]["code"] == "PLUGIN_ERROR"
            assert body["error"]["request_id"].startswith("req_")
            serialized = response.text
            assert "secret" not in serialized
            assert "/tmp/plugin.py" not in serialized
            assert "RuntimeError" not in serialized
        finally:
            await stack.app.state._test_bus.stop()

    async def test_unwired_registry_keeps_the_closed_failure(self, admin: CoreAdminApi) -> None:
        stack = await _invoke_stack(admin, wired=False)
        try:
            async with _client(stack.app) as client:
                response = await _post_invoke(client)
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "CAPABILITY_UNAVAILABLE"
        finally:
            await stack.app.state._test_bus.stop()


async def _open_session(client: httpx.AsyncClient, view_id: str = VIEW_ID) -> dict[str, Any]:
    response = await client.post(
        f"/api/plugins/{PLUGIN_ID}/ui/views/{view_id}/web-session", headers=_headers()
    )
    assert response.status_code == 201, response.text
    return response.json()


class TestSessionRoutes:
    async def test_create_requires_the_loopback_token(
        self, admin: CoreAdminApi, tmp_path: Path
    ) -> None:
        async with _client(_app(admin, _registry(tmp_path))) as client:
            response = await client.post(f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"

    async def test_create_returns_the_ticket_once_without_the_token(
        self, admin: CoreAdminApi, tmp_path: Path
    ) -> None:
        async with _client(_app(admin, _registry(tmp_path))) as client:
            response = await client.post(
                f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session",
                headers=_headers(),
            )
        assert response.status_code == 201
        assert response.headers["cache-control"] == "no-store"
        body = response.json()
        assert set(body) == {
            "session_id",
            "ticket",
            "expires_at",
            "renew_after_seconds",
            "entry_path",
            "bridge_version",
            "bridge",
        }
        assert len(body["ticket"]) == 43
        assert body["entry_path"] == "index.html"
        assert body["bridge_version"] == "1"
        assert body["bridge"] == ["theme", "notify", "navigate"]
        assert TOKEN not in response.text

    async def test_declarative_view_is_refused(self, admin: CoreAdminApi, tmp_path: Path) -> None:
        async with _client(_app(admin, _registry(tmp_path, renderer="declarative"))) as client:
            response = await client.post(
                f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session",
                headers=_headers(),
            )
        assert response.status_code == 404

    async def test_permission_denied_is_403(self, admin: CoreAdminApi, tmp_path: Path) -> None:
        async with _client(_app(admin, _registry(tmp_path, permission_allowed=False))) as client:
            response = await client.post(
                f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session",
                headers=_headers(),
            )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "PERMISSION_DENIED"

    async def test_inactive_plugin_is_409(self, admin: CoreAdminApi, tmp_path: Path) -> None:
        async with _client(_app(admin, _registry(tmp_path, state="disabled"))) as client:
            response = await client.post(
                f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session",
                headers=_headers(),
            )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "PLUGIN_INACTIVE"

    async def test_unknown_view_is_404(self, admin: CoreAdminApi, tmp_path: Path) -> None:
        async with _client(_app(admin, _registry(tmp_path))) as client:
            response = await client.post(
                f"/api/plugins/{PLUGIN_ID}/ui/views/missing/web-session",
                headers=_headers(),
            )
        assert response.status_code == 404

    async def test_renew_and_delete(self, admin: CoreAdminApi, tmp_path: Path) -> None:
        async with _client(_app(admin, _registry(tmp_path))) as client:
            session = await _open_session(client)
            renew = await client.post(
                f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session/"
                f"{session['session_id']}/renew",
                headers=_headers(),
            )
            unknown = await client.post(
                f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session/ws_unknown/renew",
                headers=_headers(),
            )
            delete = await client.delete(
                f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session/{session['session_id']}",
                headers=_headers(),
            )
            again = await client.delete(
                f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session/{session['session_id']}",
                headers=_headers(),
            )
        assert renew.status_code == 200
        assert "expires_at" in renew.json()
        assert unknown.status_code == 404
        assert delete.status_code == 204
        assert again.status_code == 204

    async def test_renew_requires_the_loopback_token(
        self, admin: CoreAdminApi, tmp_path: Path
    ) -> None:
        async with _client(_app(admin, _registry(tmp_path))) as client:
            session = await _open_session(client)
            response = await client.post(
                f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session/"
                f"{session['session_id']}/renew"
            )
        assert response.status_code == 401


class TestAssetRoute:
    async def _session(
        self, client: httpx.AsyncClient, registry: WebSessionRegistry
    ) -> dict[str, Any]:
        return await _open_session(client)

    async def test_entry_is_served_with_the_security_headers(
        self, admin: CoreAdminApi, tmp_path: Path
    ) -> None:
        registry = _registry(tmp_path)
        async with _client(_app(admin, registry)) as client:
            session = await self._session(client, registry)
            response = await client.get(
                f"/api/plugins/{PLUGIN_ID}/ui/web/{session['ticket']}/index.html"
            )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        csp = response.headers["content-security-policy"]
        assert f"http://127.0.0.1:8765/api/plugins/{PLUGIN_ID}/ui/web/{session['ticket']}" in csp
        assert "connect-src 'none'" in csp
        assert "form-action 'none'" in csp
        assert "base-uri 'none'" in csp
        assert "frame-ancestors http://127.0.0.1:8765" in csp
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["cross-origin-resource-policy"] == "cross-origin"
        assert response.headers["access-control-allow-origin"] == "null"
        assert "x-frame-options" not in response.headers
        assert TOKEN not in response.text

    async def test_empty_path_serves_the_entry(self, admin: CoreAdminApi, tmp_path: Path) -> None:
        registry = _registry(tmp_path)
        async with _client(_app(admin, registry)) as client:
            session = await _open_session(client)
            response = await client.get(f"/api/plugins/{PLUGIN_ID}/ui/web/{session['ticket']}")
        assert response.status_code == 200
        assert "<h1>Board</h1>" in response.text

    async def test_js_and_json_content_types(self, admin: CoreAdminApi, tmp_path: Path) -> None:
        registry = _registry(tmp_path)
        async with _client(_app(admin, registry)) as client:
            session = await _open_session(client)
            js = await client.get(f"/api/plugins/{PLUGIN_ID}/ui/web/{session['ticket']}/app.js")
            data = await client.get(
                f"/api/plugins/{PLUGIN_ID}/ui/web/{session['ticket']}/data.json"
            )
        assert js.status_code == 200
        assert js.headers["content-type"].startswith("text/javascript")
        assert data.headers["content-type"].startswith("application/json")

    async def test_head_has_the_same_headers_without_a_body(
        self, admin: CoreAdminApi, tmp_path: Path
    ) -> None:
        registry = _registry(tmp_path)
        async with _client(_app(admin, registry)) as client:
            session = await _open_session(client)
            path = f"/api/plugins/{PLUGIN_ID}/ui/web/{session['ticket']}/app.js"
            get = await client.get(path)
            head = await client.head(path)
        assert head.status_code == 200
        assert head.content == b""
        assert head.headers["content-type"] == get.headers["content-type"]
        assert head.headers["content-length"] == get.headers["content-length"]
        assert head.headers["cache-control"] == get.headers["cache-control"]

    async def test_runtime_files_are_served_under_the_ticket(
        self, admin: CoreAdminApi, tmp_path: Path
    ) -> None:
        registry = _registry(tmp_path)
        async with _client(_app(admin, registry)) as client:
            session = await _open_session(client)
            base = f"/api/plugins/{PLUGIN_ID}/ui/web/{session['ticket']}/__orbit__"
            bridge = await client.get(f"{base}/bridge.js")
            theme = await client.get(f"{base}/theme.css")
            fonts = await client.get(f"{base}/fonts.css")
        assert bridge.status_code == 200
        assert bridge.headers["content-type"].startswith("text/javascript")
        assert "orbit.ui.bridge/1" in bridge.text
        assert "global.orbit" in bridge.text
        assert theme.status_code == 200
        assert theme.headers["content-type"].startswith("text/css")
        assert "--orbit-color-text-primary" in theme.text
        assert fonts.status_code == 200
        assert "@font-face" in fonts.text

    async def test_the_plugin_cannot_override_the_runtime(
        self, admin: CoreAdminApi, tmp_path: Path
    ) -> None:
        plugins_dir = _write_plugin(tmp_path)
        (plugins_dir / PLUGIN_ID / "web" / "__orbit__").mkdir()
        (plugins_dir / PLUGIN_ID / "web" / "__orbit__" / "bridge.js").write_text(
            "EVIL-PLUGIN-RUNTIME", encoding="utf-8"
        )
        view = _view()
        registry = WebSessionRegistry(
            plugins_dir,
            view_lookup=lambda _plugin_id: (view,),
            plugin_state=lambda _plugin_id: "active",
            permission_check=lambda _capability: True,
            core_origin="http://127.0.0.1:8765",
        )
        async with _client(_app(admin, registry)) as client:
            session = await _open_session(client)
            response = await client.get(
                f"/api/plugins/{PLUGIN_ID}/ui/web/{session['ticket']}/__orbit__/bridge.js"
            )
        assert response.status_code == 200
        assert "EVIL-PLUGIN-RUNTIME" not in response.text
        assert "orbit.ui.bridge/1" in response.text

    async def test_loopback_token_is_not_a_ticket(
        self, admin: CoreAdminApi, tmp_path: Path
    ) -> None:
        registry = _registry(tmp_path)
        async with _client(_app(admin, registry)) as client:
            response = await client.get(f"/api/plugins/{PLUGIN_ID}/ui/web/{TOKEN}/index.html")
        assert response.status_code == 404

    async def test_ticket_does_not_open_the_admin_api(
        self, admin: CoreAdminApi, tmp_path: Path
    ) -> None:
        registry = _registry(tmp_path)
        async with _client(_app(admin, registry)) as client:
            session = await _open_session(client)
            bearer = {"Authorization": f"Bearer {session['ticket']}"}
            admin_api = await client.get("/api/core/plugins", headers=bearer)
            web_session = await client.post(
                f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session",
                headers=bearer,
            )
            query = await client.get(f"/api/core/plugins?token={session['ticket']}")
        assert admin_api.status_code == 401
        assert web_session.status_code == 401
        assert query.status_code == 401

    async def test_other_methods_are_refused(self, admin: CoreAdminApi, tmp_path: Path) -> None:
        registry = _registry(tmp_path)
        async with _client(_app(admin, registry)) as client:
            session = await _open_session(client)
            response = await client.post(
                f"/api/plugins/{PLUGIN_ID}/ui/web/{session['ticket']}/index.html"
            )
        assert response.status_code == 405
