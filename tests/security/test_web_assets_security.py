"""Security tests of the web asset service (prompt 15-03 §8).

Every attempt is a real HTTP request against a real FastAPI application and
the real ``WebSessionRegistry``; each one must fail with the uniform 404
(or the explicit 405/429), and each case has a named test.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.plugins.registry.states import PluginState
from orbit.core.plugins.registry.summary import PluginSummary
from orbit.core.ui.bridge import RegisteredView
from orbit.core.ui.web import WEB_SESSION_TTL_SECONDS
from orbit.core.ui.web_assets import WebSessionRegistry

pytestmark = pytest.mark.security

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
      web:
        entry: index.html
        assets: web
        bridge_version: "1"
"""


class Clock:
    def __init__(self) -> None:
        self.now = 2_000_000.0

    def __call__(self) -> float:
        return self.now


class Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {}


class FakePluginManager:
    def list_plugins(self) -> list[PluginSummary]:
        return [
            PluginSummary(
                plugin_id=PLUGIN_ID,
                name="Web Demo",
                version="1.0.0",
                state=PluginState.ACTIVE,
                cause=None,
                execution_mode="in-process",
                installed_at=None,
                state_changed_at=None,
                folder_path=None,
            )
        ]


class FakeUiBridge:
    def views(self, plugin_id: str | None = None) -> tuple[RegisteredView, ...]:
        return (
            RegisteredView(
                view_id=f"{PLUGIN_ID}.{VIEW_ID}",
                plugin_id=PLUGIN_ID,
                label="Board",
                icon="bot",
                route=f"/plugins/{PLUGIN_ID}/{VIEW_ID}",
                section="default",
                permission=None,
                title=None,
                description=None,
                shortcuts=(),
                ui_version="1.1.0",
                renderer="web",
                web_entry="index.html",
            ),
        )


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
async def stack(tmp_path: Path, clock: Clock) -> Any:
    plugin_dir = tmp_path / "plugins" / PLUGIN_ID
    web = plugin_dir / "web"
    (web / "sub").mkdir(parents=True)
    (plugin_dir / "orbit.plugin.yaml").write_text(MANIFEST, encoding="utf-8")
    (web / "index.html").write_text("<!doctype html><h1>Board</h1>", encoding="utf-8")
    (web / "app.js").write_text("console.log('app');\n", encoding="utf-8")
    (web / "other.html").write_text("<!doctype html><p>not the entry</p>", encoding="utf-8")
    (web / "sub" / "notes.txt").write_text("notes\n", encoding="utf-8")
    (web / "tool.exe").write_text("binary-ish\n", encoding="utf-8")
    (web / "bundle.map").write_text("{}\n", encoding="utf-8")
    (web / "font.woff").write_text("font\n", encoding="utf-8")
    (web / "__orbit__").mkdir()
    (web / "__orbit__" / "evil.js").write_text("evil\n", encoding="utf-8")
    (web / "__orbit__" / "bridge.js").write_text("EVIL-RUNTIME", encoding="utf-8")
    (tmp_path / "orbit.db").write_text("CORE-DATABASE", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("TOP-SECRET", encoding="utf-8")
    os.symlink(tmp_path / "secret.txt", web / "link.txt")
    os.symlink(tmp_path, web / "linkdir")

    bus = EventBus()
    await bus.start()
    admin = CoreAdminApi(
        home=tmp_path,
        plugin_manager=FakePluginManager(),  # type: ignore[arg-type]
        event_bus=bus,
        ui_bridge=FakeUiBridge(),  # type: ignore[arg-type]
        plugins_data_dir=tmp_path / "data" / "plugins",
        started_at=datetime.now(UTC),
    )
    admin._token_store._token = TOKEN
    registry = WebSessionRegistry(
        tmp_path / "plugins",
        view_lookup=lambda _plugin_id: FakeUiBridge().views(),
        plugin_state=lambda _plugin_id: "active",
        permission_check=lambda _capability: True,
        core_origin="http://127.0.0.1:8765",
        clock=clock,
    )
    application = create_core_http_app(Snapshot(), admin_api=admin)
    application.state.web_sessions = registry
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session",
            headers={"Authorization": f"Bearer {TOKEN}"},
        )
        assert response.status_code == 201, response.text
        session = response.json()
        yield client, application, registry, session
    await bus.stop()


def _asset(session: dict[str, Any], path: str, plugin_id: str = PLUGIN_ID) -> str:
    return f"/api/plugins/{plugin_id}/ui/web/{session['ticket']}/{path}"


class TestPathEscapes:
    @pytest.mark.parametrize(
        "path",
        [
            "%2e%2e%2forbit.db",
            "%2e%2e%2f%2e%2e%2fsecret.txt",
            "%252e%252e%252forbit.db",
            "sub/%2e%2e/%2e%2e/orbit.db",
            "%2Fetc%2Fpasswd",
            "..%5C..%5Csecret.txt",
            "a%00b",
            "sub//notes.txt",
            "sub/%2e/notes.txt",
            "CON",
            "sub/notes.txt.",
        ],
        ids=[
            "parent",
            "parent-twice",
            "double-encoding",
            "nested-parent",
            "absolute",
            "backslash",
            "nul",
            "empty-segment",
            "dot-segment",
            "reserved-device",
            "trailing-dot",
        ],
    )
    async def test_traversal_is_refused(self, stack: Any, path: str) -> None:
        client, _app, _registry, session = stack
        response = await client.get(_asset(session, path))
        assert response.status_code == 404
        assert response.text == "Not found."
        assert "TOP-SECRET" not in response.text
        assert "CORE-DATABASE" not in response.text

    async def test_symlinked_file_is_refused(self, stack: Any) -> None:
        client, _app, _registry, session = stack
        assert (await client.get(_asset(session, "link.txt"))).status_code == 404

    async def test_symlinked_directory_is_refused(self, stack: Any) -> None:
        client, _app, _registry, session = stack
        assert (await client.get(_asset(session, "linkdir/secret.txt"))).status_code == 404

    async def test_other_plugin_cannot_use_the_ticket(self, stack: Any) -> None:
        client, _app, _registry, session = stack
        response = await client.get(_asset(session, "index.html", plugin_id="other-plugin"))
        assert response.status_code == 404

    async def test_a_core_file_is_never_served(self, stack: Any) -> None:
        client, _app, _registry, session = stack
        for path in ("%2e%2e%2forbit.db", "orbit.db", "%2e%2e%2forbit.plugin.yaml"):
            response = await client.get(_asset(session, path))
            assert response.status_code == 404
            assert "CORE-DATABASE" not in response.text


class TestTicketAndNamespace:
    async def test_forged_ticket_is_refused(self, stack: Any) -> None:
        client, _app, _registry, session = stack
        forged = ("A" if session["ticket"][0] != "A" else "B") + session["ticket"][1:]
        response = await client.get(_asset({**session, "ticket": forged}, "index.html"))
        assert response.status_code == 404

    async def test_expired_ticket_is_refused(self, stack: Any, clock: Clock) -> None:
        client, _app, _registry, session = stack
        clock.now += WEB_SESSION_TTL_SECONDS + 1
        assert (await client.get(_asset(session, "index.html"))).status_code == 404

    async def test_revoked_ticket_is_refused(self, stack: Any) -> None:
        client, _app, _registry, session = stack
        deleted = await client.delete(
            f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session/{session['session_id']}",
            headers={"Authorization": f"Bearer {TOKEN}"},
        )
        assert deleted.status_code == 204
        assert (await client.get(_asset(session, "index.html"))).status_code == 404

    async def test_the_loopback_token_is_not_a_ticket(self, stack: Any) -> None:
        client, _app, _registry, _session = stack
        response = await client.get(f"/api/plugins/{PLUGIN_ID}/ui/web/{TOKEN}/index.html")
        assert response.status_code == 404

    async def test_reserved_namespace_is_never_the_plugin_one(self, stack: Any) -> None:
        client, _app, _registry, session = stack
        evil = await client.get(_asset(session, "__orbit__/evil.js"))
        bridge = await client.get(_asset(session, "__orbit__/bridge.js"))
        nested = await client.get(_asset(session, "__orbit__/bridge.js/extra"))
        alone = await client.get(_asset(session, "__orbit__"))
        assert evil.status_code == 404
        assert bridge.status_code == 200
        assert "EVIL-RUNTIME" not in bridge.text
        assert nested.status_code == 404
        assert alone.status_code == 404


class TestServingRules:
    async def test_directory_has_no_listing(self, stack: Any) -> None:
        client, _app, _registry, session = stack
        assert (await client.get(_asset(session, "sub"))).status_code == 404
        assert (await client.get(_asset(session, "sub/"))).status_code == 404

    @pytest.mark.parametrize("path", ["tool.exe", "bundle.map", "font.woff"])
    async def test_unknown_mime_is_refused(self, stack: Any, path: str) -> None:
        client, _app, _registry, session = stack
        assert (await client.get(_asset(session, path))).status_code == 404

    async def test_non_entry_html_is_refused(self, stack: Any) -> None:
        client, _app, _registry, session = stack
        assert (await client.get(_asset(session, "other.html"))).status_code == 404
        assert (await client.get(_asset(session, "index.html"))).status_code == 200

    async def test_other_method_is_refused(self, stack: Any) -> None:
        client, _app, _registry, session = stack
        response = await client.post(_asset(session, "index.html"))
        assert response.status_code == 405
        assert response.headers["allow"] == "GET, HEAD"

    async def test_invalid_tickets_are_rate_limited(self, stack: Any) -> None:
        client, _app, _registry, _session = stack
        statuses = [
            (await client.get(f"/api/plugins/{PLUGIN_ID}/ui/web/{'B' * 43}/index.html")).status_code
            for _ in range(31)
        ]
        assert statuses[:30] == [404] * 30
        assert statuses[30] == 429

    async def test_the_ticket_opens_no_administration_route(self, stack: Any) -> None:
        client, _app, _registry, session = stack
        bearer = {"Authorization": f"Bearer {session['ticket']}"}
        assert (await client.get("/api/core/plugins", headers=bearer)).status_code == 401
        assert (
            await client.post(
                f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session", headers=bearer
            )
        ).status_code == 401
        assert (await client.get(f"/api/core/plugins?token={session['ticket']}")).status_code == 401
