"""UiBridge and SDK handling of web views (prompt 15-02, WEB-003/006).

The manifest is the authority: registration must match its ``renderer`` and
``entry``, the navigation payload carries only ``renderer``/``web_entry``
(never a ticket, a token, an asset body or the bridge capability list), and a
declarative view keeps its previous payload. The SDK revalidates the same
closed sets before forwarding.
"""

from __future__ import annotations

from typing import Any

import pytest
import pytest_asyncio

from orbit.core.events.bus import EventBus
from orbit.core.manifest.model import PluginManifest
from orbit.core.sdkhost.providers import SdkUiProvider
from orbit.core.ui.bridge import UiBridge
from orbit.sdk import PluginContext
from orbit.sdk._host import SdkProviders
from orbit.sdk.errors import UiRegistrationError, ValidationFailed
from orbit.sdk.ui import NavigationView, WebView

pytestmark = pytest.mark.unit


def _manifest(
    plugin_id: str = "demo-plugin",
    *,
    renderer: str = "declarative",
    entry: str | None = None,
) -> PluginManifest:
    navigation: dict[str, Any] = {
        "id": "main",
        "label": "Main",
        "icon": "bot",
        "route": f"/plugins/{plugin_id}/main",
    }
    if renderer != "declarative":
        navigation["renderer"] = renderer
    if entry is not None:
        navigation["web"] = {"entry": entry}
    return PluginManifest.from_dict(
        {
            "apiVersion": 1,
            "id": plugin_id,
            "name": "Demo",
            "version": "0.1.0",
            "description": "Demo plugin.",
            "orbit": {"min": "0.1.0"},
            "sdk": {"min": "1.0.0"},
            "entry": {"module": "plugin", "factory": "create_plugin"},
            "ui": {"version": "1.1.0", "navigation": [navigation]},
        }
    )


def _view_kwargs(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "id": "main",
        "label": "Main",
        "icon": "bot",
        "route": "/plugins/demo-plugin/main",
    }
    values.update(overrides)
    return values


@pytest_asyncio.fixture
async def bridge_and_bus() -> tuple[UiBridge, EventBus]:
    bus = EventBus()
    await bus.start()
    bridge = UiBridge(bus)
    yield bridge, bus
    await bus.stop()


def _context(bridge: UiBridge, manifest: PluginManifest) -> PluginContext:
    bridge.prepare_plugin(manifest.id, manifest)
    return PluginContext(
        plugin_id=manifest.id,
        plugin_version="0.1.0",
        instance_id="instance-1",
        providers=SdkProviders(ui=SdkUiProvider(bridge)),
    )


async def test_web_view_registration_matches_the_manifest(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, bus = bridge_and_bus
    context = _context(bridge, _manifest(renderer="web", entry="index.html"))

    view_id = context.ui.register_view(
        **_view_kwargs(renderer="web", web=WebView(entry="index.html", bridge=("notify",)))
    )

    assert view_id == "demo-plugin.main"
    registered = bridge.views("demo-plugin")[0]
    assert registered.renderer == "web"
    assert registered.web_entry == "index.html"
    payload = bus.recent_events()[0].data
    assert payload["renderer"] == "web"
    assert payload["web_entry"] == "index.html"
    # Metadata only: no ticket, token, asset content or bridge capability list.
    for forbidden in ("ticket", "token", "assets", "bridge", "content"):
        assert forbidden not in payload


async def test_declarative_payload_is_unchanged(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, bus = bridge_and_bus
    context = _context(bridge, _manifest())

    context.ui.register_view(**_view_kwargs())

    registered = bridge.views("demo-plugin")[0]
    assert registered.renderer == "declarative"
    assert registered.web_entry is None
    payload = bus.recent_events()[0].data
    assert payload["renderer"] == "declarative"
    assert payload["web_entry"] is None
    assert payload["operation"] == "added"
    assert payload["route"] == "/plugins/demo-plugin/main"


async def test_renderer_mismatch_is_refused(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, _bus = bridge_and_bus
    context = _context(bridge, _manifest())
    with pytest.raises(UiRegistrationError, match="MANIFEST-001/WEB-003"):
        context.ui.register_view(**_view_kwargs(renderer="web", web=WebView(entry="index.html")))


async def test_entry_mismatch_is_refused(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, _bus = bridge_and_bus
    context = _context(bridge, _manifest(renderer="web", entry="index.html"))
    with pytest.raises(UiRegistrationError, match="MANIFEST-001/WEB-003"):
        context.ui.register_view(**_view_kwargs(renderer="web", web=WebView(entry="other.html")))


@pytest.mark.parametrize(
    ("kwargs", "cause"),
    [
        ({"entry": "index.html", "bridge": ("root",)}, "Unknown bridge capability"),
        ({"entry": "index.html", "bridge": ("notify", "notify")}, "Duplicate"),
        ({"entry": "index.html", "bridge": ("config.write",)}, "config.read"),
        ({"entry": "index.html", "bridge_version": "2"}, "bridge_version"),
        ({"entry": "index.html", "assets": "../x"}, "web.assets"),
        ({"entry": "app.js"}, "web.entry"),
    ],
)
def test_sdk_revalidates_the_web_declaration(kwargs: dict[str, Any], cause: str) -> None:
    with pytest.raises(ValueError, match=cause):
        WebView(**kwargs)


async def test_sdk_rejects_an_inconsistent_navigation_view(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, _bus = bridge_and_bus
    context = _context(bridge, _manifest(renderer="web", entry="index.html"))

    # renderer web without web declaration
    with pytest.raises(ValidationFailed, match="WEB-005"):
        context.ui.register_view(**_view_kwargs(renderer="web"))

    # declarative renderer with a web declaration
    with pytest.raises(ValidationFailed, match="WEB-005"):
        context.ui.register_view(**_view_kwargs(web=WebView(entry="index.html")))


def test_navigation_view_defaults_to_declarative() -> None:
    view = NavigationView(id="main", label="Main", icon="bot", route="/plugins/demo/main")
    assert view.renderer == "declarative"
    assert view.web is None
