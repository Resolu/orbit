"""Unit coverage of the ``orbit.view/1`` descriptor registry (prompts
03-06 §5.2 and 04-07): schema validation, semantic reference checks,
revision monotonicity, lifecycle invalidation and the i18n loader."""

from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio

from orbit.core.errors import NotFoundError
from orbit.core.events.bus import EventBus
from orbit.core.ui.descriptors import ViewDescriptorError, ViewDescriptorRegistry

pytestmark = pytest.mark.unit

#: Minimal valid descriptor used as the base of every test document.
BASE_DESCRIPTOR: dict[str, Any] = {
    "format": "orbit.view/1",
    "view_id": "hello-world.main",
    "revision": 1,
    "locale": "en",
    "state": {"greeting": "Hello from Orbit!", "ready": True},
    "root": {
        "id": "main-panel",
        "type": "Panel",
        "variant": "standard",
        "children": [
            {
                "id": "title",
                "type": "Text",
                "variant": "title-md",
                "text": {"key": "view.main.title"},
            },
            {
                "id": "refresh-button",
                "type": "Button",
                "variant": "secondary",
                "label": {"key": "view.main.refresh"},
                "action": "refresh",
                "a11y": {"name_key": "view.main.refresh"},
            },
        ],
    },
    "actions": {
        "refresh": {
            "kind": "ui_service",
            "invocation_id": "9c3f1b2a-4d6e-4a2f-9b41-8f0c2f1e7a55",
            "service": "notify.toast",
            "args": {},
        }
    },
}


class _FakeBridge:
    """Minimal stand-in exposing ``views`` like :class:`UiBridge`."""

    def __init__(self, view_ids: set[str] | dict[str, str]) -> None:
        if isinstance(view_ids, dict):
            self._views = dict(view_ids)
        else:
            self._views = {view_id: "declarative" for view_id in view_ids}

    def views(self, plugin_id: str | None = None) -> tuple[Any, ...]:
        _ = plugin_id
        return tuple(
            SimpleNamespace(view_id=view_id, renderer=renderer)
            for view_id, renderer in self._views.items()
        )


@pytest_asyncio.fixture
async def registry_and_bus() -> tuple[ViewDescriptorRegistry, EventBus]:
    bus = EventBus()
    await bus.start()
    registry = ViewDescriptorRegistry(bus, ui_bridge=_FakeBridge({"hello-world.main"}))
    await registry.start()
    yield registry, bus
    await registry.stop()
    await bus.stop()


class TestPublish:
    async def test_publish_and_get_round_trip(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        stored = registry.publish("hello-world", dict(BASE_DESCRIPTOR))
        assert stored["revision"] == 1
        served = registry.get("hello-world", "hello-world.main")
        assert served["state"]["greeting"] == "Hello from Orbit!"

    async def test_get_unknown_view_raises_not_found(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        with pytest.raises(NotFoundError):
            registry.get("hello-world", "hello-world.main")

    async def test_wrong_format_is_rejected(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        descriptor = dict(BASE_DESCRIPTOR)
        descriptor["format"] = "orbit.view/99"
        with pytest.raises(ViewDescriptorError):
            registry.publish("hello-world", descriptor)

    async def test_view_id_outside_namespace_is_rejected(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        descriptor = dict(BASE_DESCRIPTOR)
        descriptor["view_id"] = "other-plugin.main"
        with pytest.raises(ViewDescriptorError):
            registry.publish("hello-world", descriptor)

    async def test_unregistered_view_is_rejected(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        descriptor = dict(BASE_DESCRIPTOR)
        descriptor["view_id"] = "hello-world.side"
        with pytest.raises(ViewDescriptorError, match="UiBridge"):
            registry.publish("hello-world", descriptor)

    async def test_unknown_node_type_is_rejected(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        descriptor = json.loads(json.dumps(BASE_DESCRIPTOR))
        descriptor["root"]["children"].append(
            {"id": "evil", "type": "Html", "variant": "raw", "html": "<script>"}
        )
        with pytest.raises(ViewDescriptorError, match="not a valid"):
            registry.publish("hello-world", descriptor)

    async def test_unknown_action_reference_is_rejected(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        descriptor = json.loads(json.dumps(BASE_DESCRIPTOR))
        descriptor["root"]["children"][1]["action"] = "missing-action"
        with pytest.raises(ViewDescriptorError, match="unknown action"):
            registry.publish("hello-world", descriptor)

    async def test_unknown_refresh_target_is_rejected(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        descriptor = json.loads(json.dumps(BASE_DESCRIPTOR))
        descriptor["actions"]["refresh"]["on"] = {"success": {"refresh": ["ghost-node"]}}
        with pytest.raises(ViewDescriptorError, match="unknown node"):
            registry.publish("hello-world", descriptor)

    async def test_non_increasing_revision_conflicts(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        registry.publish("hello-world", dict(BASE_DESCRIPTOR))
        conflict = dict(BASE_DESCRIPTOR)
        conflict["revision"] = 1
        with pytest.raises(ViewDescriptorError) as excinfo:
            registry.publish("hello-world", conflict)
        assert getattr(excinfo.value, "http_status", None) == 409

    async def test_increasing_revision_replaces(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        registry.publish("hello-world", dict(BASE_DESCRIPTOR))
        updated = dict(BASE_DESCRIPTOR)
        updated["revision"] = 2
        updated["state"] = {"greeting": "Updated"}
        registry.publish("hello-world", updated)
        assert registry.get("hello-world", "hello-world.main")["state"]["greeting"] == "Updated"


def _plugin_descriptor() -> dict[str, Any]:
    """Descriptor as a plugin sends it: no ``revision``, no ``view_id``."""
    descriptor = json.loads(json.dumps(BASE_DESCRIPTOR))
    descriptor.pop("revision", None)
    descriptor.pop("view_id", None)
    return descriptor


class TestPluginPublication:
    """15-07: ``publish_from_plugin`` allocates the revision Core-side."""

    async def test_revision_is_allocated_by_the_core(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        first = registry.publish_from_plugin("hello-world", "main", _plugin_descriptor())
        second = registry.publish_from_plugin("hello-world", "main", _plugin_descriptor())
        assert first == {"view_id": "hello-world.main", "revision": 1}
        assert second == {"view_id": "hello-world.main", "revision": 2}
        served = registry.get("hello-world", "hello-world.main")
        assert served["view_id"] == "hello-world.main"
        assert served["revision"] == 2

    async def test_plugin_provided_revision_is_refused(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        descriptor = _plugin_descriptor()
        descriptor["revision"] = 7
        with pytest.raises(ViewDescriptorError, match="revision"):
            registry.publish_from_plugin("hello-world", "main", descriptor)

    async def test_oversized_descriptor_is_refused(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        from orbit.sdk.ui import VIEW_DESCRIPTOR_MAX_BYTES

        registry, _ = registry_and_bus
        descriptor = _plugin_descriptor()
        descriptor["state"] = {"huge": "x" * (VIEW_DESCRIPTOR_MAX_BYTES + 1)}
        with pytest.raises(ViewDescriptorError, match="bound"):
            registry.publish_from_plugin("hello-world", "main", descriptor)
        with pytest.raises(NotFoundError):
            registry.get("hello-world", "hello-world.main")

    async def test_foreign_plugin_view_is_refused(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        with pytest.raises(ViewDescriptorError, match="UiBridge"):
            registry.publish_from_plugin("other-plugin", "main", _plugin_descriptor())

    async def test_unregistered_view_is_refused(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        with pytest.raises(ViewDescriptorError, match="UiBridge"):
            registry.publish_from_plugin("hello-world", "missing", _plugin_descriptor())

    async def test_web_view_publishes_no_descriptor(self) -> None:
        bus = EventBus()
        await bus.start()
        registry = ViewDescriptorRegistry(bus, ui_bridge=_FakeBridge({"hello-world.main": "web"}))
        await registry.start()
        try:
            with pytest.raises(ViewDescriptorError) as caught:
                registry.publish_from_plugin("hello-world", "main", _plugin_descriptor())
            assert caught.value.details == {"reason": "view-is-web"}
            with pytest.raises(ViewDescriptorError) as read:
                registry.get("hello-world", "hello-world.main")
            assert read.value.details == {"reason": "view-is-web"}
        finally:
            await registry.stop()
            await bus.stop()

    async def test_get_never_mutates_revision_or_content(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        registry.publish_from_plugin("hello-world", "main", _plugin_descriptor())
        first = registry.get("hello-world", "hello-world.main")
        for _ in range(3):
            again = registry.get("hello-world", "hello-world.main")
            assert again == first
            assert again["revision"] == 1

    async def test_concurrent_publications_get_distinct_revisions(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, _ = registry_and_bus
        loop = asyncio.get_running_loop()

        def _publish(_index: int) -> int:
            return int(
                registry.publish_from_plugin("hello-world", "main", _plugin_descriptor())[
                    "revision"
                ]
            )

        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [loop.run_in_executor(pool, _publish, index) for index in range(8)]
            revisions = await asyncio.gather(*futures)
        assert sorted(revisions) == list(range(1, 9))
        assert registry.get("hello-world", "hello-world.main")["revision"] == 8


class TestLifecycleInvalidation:
    async def test_disable_invalidates_descriptors(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, bus = registry_and_bus
        registry.publish("hello-world", dict(BASE_DESCRIPTOR))
        bus.publish(
            "plugin.hello-world.state.changed",
            {"plugin_id": "hello-world", "old_state": "active", "new_state": "disabled"},
            producer=bus.create_producer("test"),
        )
        await asyncio.sleep(0.05)
        with pytest.raises(NotFoundError):
            registry.get("hello-world", "hello-world.main")

    async def test_pause_keeps_descriptors(
        self, registry_and_bus: tuple[ViewDescriptorRegistry, EventBus]
    ) -> None:
        registry, bus = registry_and_bus
        registry.publish("hello-world", dict(BASE_DESCRIPTOR))
        bus.publish(
            "plugin.hello-world.state.changed",
            {"plugin_id": "hello-world", "old_state": "active", "new_state": "paused"},
            producer=bus.create_producer("test"),
        )
        await asyncio.sleep(0.05)
        assert registry.get("hello-world", "hello-world.main")["revision"] == 1


class TestI18nLoader:
    def test_catalog_loader_reads_plugin_assets(self, tmp_path: Path) -> None:
        from orbit.core.app import _plugin_i18n_catalog_loader

        plugin_dir = tmp_path / "hello-world" / "assets" / "i18n"
        plugin_dir.mkdir(parents=True)
        (plugin_dir / "en.json").write_text(
            json.dumps({"view.main.title": "Hello World"}), encoding="utf-8"
        )
        loader = _plugin_i18n_catalog_loader(tmp_path)
        assert loader("hello-world", "en") == {"view.main.title": "Hello World"}
        assert loader("hello-world", "fr") is None
        assert loader("../escape", "en") is None
