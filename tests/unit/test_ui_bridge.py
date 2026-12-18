"""Unit coverage for prompt 03-02's Core UiBridge and SDK proxy."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest
import pytest_asyncio

from orbit.core.events.bus import EventBus
from orbit.core.manifest.model import PluginManifest
from orbit.core.sdkhost.providers import SdkUiProvider
from orbit.core.ui.bridge import UiBridge, UiBridgeError
from orbit.sdk import PluginContext
from orbit.sdk._host import SdkProviders
from orbit.sdk.errors import PluginUnloadedError, UiRegistrationError

pytestmark = pytest.mark.unit


def _manifest(
    plugin_id: str = "demo-plugin",
    *,
    navigation: list[dict[str, Any]] | None = None,
    ui_version: str | None = "1.0.0",
) -> PluginManifest:
    ui: dict[str, Any] = {"navigation": navigation or []}
    if ui_version is not None:
        ui["version"] = ui_version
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
            "ui": ui,
        }
    )


def _view_kwargs(
    view_id: str = "main",
    *,
    route: str = "/plugins/demo-plugin/main",
    icon: str | None = "bot",
    shortcuts: tuple[str, ...] = (),
) -> dict[str, Any]:
    return {
        "id": view_id,
        "label": "Main",
        "icon": icon,
        "route": route,
        "shortcuts": shortcuts,
    }


@pytest_asyncio.fixture
async def bridge_and_bus() -> tuple[UiBridge, EventBus]:
    bus = EventBus()
    await bus.start()
    bridge = UiBridge(bus)
    yield bridge, bus
    await bus.stop()


def _context(bridge: UiBridge, plugin_id: str = "demo-plugin") -> PluginContext:
    route = f"/plugins/{plugin_id}/main"
    manifest = _manifest(plugin_id, navigation=[_view_kwargs(route=route)])
    bridge.prepare_plugin(plugin_id, manifest)
    undos: list[Any] = []

    def record(_key: str, undo: Any) -> None:
        undos.append(undo)

    return PluginContext(
        plugin_id=plugin_id,
        plugin_version="0.1.0",
        instance_id="instance-1",
        providers=SdkProviders(ui=SdkUiProvider(bridge)),
        registration_recorder=record,
    )


async def test_valid_registration_returns_prefixed_id_and_publishes_payload(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, bus = bridge_and_bus
    context = _context(bridge)

    assert context.ui.register_view(**_view_kwargs()) == "demo-plugin.main"
    registered = bridge.views("demo-plugin")
    assert len(registered) == 1
    assert registered[0].section == "default"
    assert registered[0].permission is None

    events = bus.recent_events()
    assert len(events) == 1
    assert events[0].type == "ui.navigation.changed"
    assert events[0].data["operation"] == "added"
    assert events[0].data["view_id"] == "demo-plugin.main"
    assert events[0].data["route"] == "/plugins/demo-plugin/main"


async def test_registration_from_sync_hook_worker_publishes_on_host_loop(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, bus = bridge_and_bus
    context = _context(bridge)

    view_id = await asyncio.to_thread(context.ui.register_view, **_view_kwargs())

    assert view_id == "demo-plugin.main"
    assert [event.data["operation"] for event in bus.recent_events()] == ["added"]


async def test_native_route_is_rejected_with_sdk_error(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, _bus = bridge_and_bus
    context = _context(bridge)
    with pytest.raises(UiRegistrationError, match="CUI-313"):
        context.ui.register_view(**_view_kwargs(route="/dashboard"))


async def test_undeclared_view_is_rejected(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, _bus = bridge_and_bus
    context = _context(bridge)
    with pytest.raises(UiRegistrationError, match="MANIFEST-001"):
        context.ui.register_view(**_view_kwargs(view_id="settings"))


async def test_late_registration_and_destroy_are_explicitly_rejected(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, _bus = bridge_and_bus
    context = _context(bridge)
    context._end_initialize()
    with pytest.raises(UiRegistrationError, match="Initialize"):
        context.ui.register_view(**_view_kwargs())

    context._invalidate()
    with pytest.raises(PluginUnloadedError):
        context.ui.register_view(**_view_kwargs())


async def test_missing_manifest_view_fails_reconciliation(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, _bus = bridge_and_bus
    bridge.prepare_plugin("demo-plugin", _manifest(navigation=[_view_kwargs()]))
    with pytest.raises(UiBridgeError, match="not registered"):
        bridge.reconcile("demo-plugin")


async def test_undeclared_icon_falls_back_to_puzzle_and_warns(
    bridge_and_bus: tuple[UiBridge, EventBus], caplog: pytest.LogCaptureFixture
) -> None:
    bridge, _bus = bridge_and_bus
    context = _context(bridge)
    bridge.prepare_plugin("demo-plugin", _manifest(navigation=[_view_kwargs(icon=None)]))
    with caplog.at_level(logging.WARNING, logger="orbit.core.ui"):
        context.ui.register_view(**_view_kwargs(icon=None))
    assert bridge.views("demo-plugin")[0].icon == "puzzle"
    assert "V-37" in caplog.text


async def test_reserved_shortcut_is_rejected(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, _bus = bridge_and_bus
    context = _context(bridge)
    with pytest.raises(UiRegistrationError, match="KEYB-001"):
        context.ui.register_view(**_view_kwargs(shortcuts=("Cmd/Ctrl+K",)))


async def test_two_plugins_have_independent_prefixed_routes(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, _bus = bridge_and_bus
    for plugin_id in ("alpha", "beta"):
        route = f"/plugins/{plugin_id}/main"
        manifest = _manifest(plugin_id, navigation=[_view_kwargs(route=route)])
        bridge.prepare_plugin(plugin_id, manifest)
        view = _context(bridge, plugin_id)
        assert view.ui.register_view(**_view_kwargs(route=route)) == f"{plugin_id}.main"
    assert {view.route for view in bridge.views()} == {
        "/plugins/alpha/main",
        "/plugins/beta/main",
    }


async def test_cross_plugin_identity_is_rejected(
    bridge_and_bus: tuple[UiBridge, EventBus],
) -> None:
    bridge, _bus = bridge_and_bus
    alpha_ctx = _context(bridge, "alpha")
    beta_ctx = _context(bridge, "beta")
    alpha_ctx.ui.register_view(**_view_kwargs(route="/plugins/alpha/main"))

    with pytest.raises(UiRegistrationError, match="CUI-313"):
        beta_ctx.ui.register_view(**_view_kwargs(route="/plugins/alpha/main"))
    with pytest.raises(UiBridgeError, match="owned by 'alpha'"):
        bridge.unregister_view("beta", "alpha.main")
