"""Unit coverage of ``orbit.view/2`` (prompt 15-08): embedded schema,
multi-format registry, semantic checks of the new nodes and anti-DoS bounds.

The same registry serves ``orbit.view/1`` unchanged: every v1 descriptor of
the existing suite stays valid (see ``test_view_descriptors.py``).
"""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio

from orbit.core.events.bus import EventBus
from orbit.core.ui.descriptors import (
    MAX_VIEW_DEPTH,
    MAX_VIEW_NODES,
    SUPPORTED_VIEW_FORMATS,
    ViewDescriptorError,
    ViewDescriptorRegistry,
)

pytestmark = pytest.mark.unit

_INVOCATION = "9c3f1b2a-4d6e-4a2f-9b41-8f0c2f1e7a55"


def _literal(value: Any) -> dict[str, Any]:
    return {"kind": "literal", "value": value}


def _binding(path: str) -> dict[str, Any]:
    return {"kind": "binding", "binding": {"source": "state", "path": path}}


def _v2_descriptor() -> dict[str, Any]:
    """One descriptor exercising every v2 node type in a real tree."""
    return {
        "format": "orbit.view/2",
        "view_id": "hello-world.main",
        "revision": 1,
        "locale": "en",
        "state": {"trend": [1, 2, 3], "status": "partial"},
        "root": {
            "id": "root-panel",
            "type": "Panel",
            "variant": "standard",
            "children": [
                {
                    "id": "layout",
                    "type": "Columns",
                    "columns": 2,
                    "children": [
                        {
                            "id": "sleep-chart",
                            "type": "Chart",
                            "variant": "line",
                            "series": [
                                {
                                    "label": {"key": "chart.sleep"},
                                    "unit": "h",
                                    "points": [_literal(7.2), _binding("trend")],
                                    "state": "partial",
                                }
                            ],
                            "x_labels": [{"key": "chart.mon"}, {"key": "chart.tue"}],
                            "threshold": 8,
                            "a11y": {
                                "name_key": "chart.sleep.name",
                                "table_fallback": True,
                            },
                        },
                        {
                            "id": "hrv-metric",
                            "type": "Metric Card",
                            "label": {"key": "metric.hrv"},
                            "value": _binding("trend[0]"),
                            "unit": "ms",
                            "delta": {"value": _literal(2), "direction": "up"},
                            "sparkline": [_literal(1), _literal(2)],
                            "status": "partial",
                            "a11y": {"name_key": "metric.hrv.name"},
                        },
                    ],
                },
                {
                    "id": "sections",
                    "type": "Tabs",
                    "active": "history",
                    "items": [
                        {
                            "id": "history",
                            "label": {"key": "tabs.history"},
                            "children": [
                                {
                                    "id": "advice",
                                    "type": "Markdown",
                                    "text": {"key": "markdown.advice"},
                                }
                            ],
                        },
                        {
                            "id": "config",
                            "label": {"key": "tabs.config"},
                            "children": [
                                {
                                    "id": "settings-form",
                                    "type": "Form Layout",
                                    "variant": "one-column",
                                    "editable": True,
                                    "fields": [
                                        {
                                            "key": "prompt",
                                            "label": {"key": "form.prompt"},
                                            "control": "textarea",
                                            "value": _binding("trend"),
                                            "required": True,
                                            "rows": 4,
                                            "help": {"key": "form.prompt.help"},
                                        },
                                        {
                                            "key": "model",
                                            "label": {"key": "form.model"},
                                            "control": "select",
                                            "value": _literal("m1"),
                                            "options": [
                                                {
                                                    "value": "m1",
                                                    "label": {"key": "model.m1"},
                                                }
                                            ],
                                        },
                                        {
                                            "key": "enabled",
                                            "label": {"key": "form.enabled"},
                                            "control": "toggle",
                                            "value": _literal(True),
                                        },
                                        {
                                            "key": "effort",
                                            "label": {"key": "form.effort"},
                                            "control": "number",
                                            "value": _literal(3),
                                        },
                                    ],
                                    "submit": {
                                        "action": "save-config",
                                        "confirm": {
                                            "title_key": "confirm.title",
                                            "message_key": "confirm.message",
                                            "confirm_key": "confirm.ok",
                                        },
                                    },
                                }
                            ],
                        },
                    ],
                },
            ],
        },
        "actions": {
            "save-config": {
                "kind": "invoke",
                "invocation_id": _INVOCATION,
                "handler": "save_config",
                "on": {"success": {"refresh": ["advice"]}},
            }
        },
        "subscriptions": {
            "chart-updated": {"event": "core.chart.updated", "nodes": ["sleep-chart"]}
        },
    }


def _v1_descriptor() -> dict[str, Any]:
    return {
        "format": "orbit.view/1",
        "view_id": "hello-world.main",
        "revision": 1,
        "locale": "en",
        "state": {},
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
                }
            ],
        },
    }


class _FakeBridge:
    def __init__(self, view_ids: set[str]) -> None:
        self._views = {
            view_id: SimpleNamespace(view_id=view_id, renderer="declarative")
            for view_id in view_ids
        }

    def views(self, plugin_id: str | None = None) -> tuple[Any, ...]:
        _ = plugin_id
        return tuple(self._views.values())


@pytest_asyncio.fixture
async def registry() -> ViewDescriptorRegistry:
    bus = EventBus()
    await bus.start()
    instance = ViewDescriptorRegistry(bus, ui_bridge=_FakeBridge({"hello-world.main"}))
    await instance.start()
    try:
        yield instance
    finally:
        await instance.stop()
        await bus.stop()


def _publish(registry: ViewDescriptorRegistry, descriptor: dict[str, Any]) -> Any:
    return registry.publish("hello-world", descriptor)


class TestSchema:
    def test_supported_formats_are_v1_and_v2(self) -> None:
        assert frozenset({"orbit.view/1", "orbit.view/2"}) == SUPPORTED_VIEW_FORMATS

    async def test_v2_descriptor_with_every_new_node_is_valid(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        stored = _publish(registry, _v2_descriptor())
        assert stored["format"] == "orbit.view/2"

    async def test_v1_descriptor_remains_valid(self, registry: ViewDescriptorRegistry) -> None:
        stored = _publish(registry, _v1_descriptor())
        assert stored["format"] == "orbit.view/1"

    async def test_unknown_format_lists_supported_formats(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        descriptor = _v2_descriptor()
        descriptor["format"] = "orbit.view/99"
        with pytest.raises(ViewDescriptorError) as caught:
            _publish(registry, descriptor)
        message = str(caught.value)
        assert "orbit.view/1" in message
        assert "orbit.view/2" in message

    async def test_unknown_chart_field_is_rejected(self, registry: ViewDescriptorRegistry) -> None:
        descriptor = _v2_descriptor()
        chart = descriptor["root"]["children"][0]["children"][0]
        chart["axis"] = {"computed": True}
        with pytest.raises(ViewDescriptorError, match="not a valid"):
            _publish(registry, descriptor)

    async def test_unknown_chart_variant_is_rejected(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        descriptor = _v2_descriptor()
        descriptor["root"]["children"][0]["children"][0]["variant"] = "pie"
        with pytest.raises(ViewDescriptorError, match="not a valid"):
            _publish(registry, descriptor)

    async def test_chart_series_over_200_points_is_rejected(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        descriptor = _v2_descriptor()
        series = descriptor["root"]["children"][0]["children"][0]["series"][0]
        series["points"] = [_literal(index) for index in range(201)]
        with pytest.raises(ViewDescriptorError, match="not a valid"):
            _publish(registry, descriptor)

    async def test_chart_requires_a11y(self, registry: ViewDescriptorRegistry) -> None:
        descriptor = _v2_descriptor()
        del descriptor["root"]["children"][0]["children"][0]["a11y"]
        with pytest.raises(ViewDescriptorError, match="not a valid"):
            _publish(registry, descriptor)

    async def test_chart_table_fallback_is_mandatory(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        descriptor = _v2_descriptor()
        descriptor["root"]["children"][0]["children"][0]["a11y"]["table_fallback"] = False
        with pytest.raises(ViewDescriptorError, match="not a valid"):
            _publish(registry, descriptor)

    async def test_markdown_accepts_no_raw_html_string(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        descriptor = _v2_descriptor()
        markdown = descriptor["root"]["children"][1]["items"][0]["children"][0]
        markdown["text"] = "<b>raw html</b>"
        with pytest.raises(ViewDescriptorError, match="not a valid"):
            _publish(registry, descriptor)

    async def test_select_requires_options(self, registry: ViewDescriptorRegistry) -> None:
        descriptor = _v2_descriptor()
        field = descriptor["root"]["children"][1]["items"][1]["children"][0]["fields"][1]
        del field["options"]
        with pytest.raises(ViewDescriptorError, match="not a valid"):
            _publish(registry, descriptor)

    async def test_editable_form_requires_submit(self, registry: ViewDescriptorRegistry) -> None:
        descriptor = _v2_descriptor()
        form = descriptor["root"]["children"][1]["items"][1]["children"][0]
        del form["submit"]
        with pytest.raises(ViewDescriptorError, match="not a valid"):
            _publish(registry, descriptor)

    async def test_editable_form_requires_field_keys(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        descriptor = _v2_descriptor()
        form = descriptor["root"]["children"][1]["items"][1]["children"][0]
        del form["fields"][0]["key"]
        with pytest.raises(ViewDescriptorError, match="not a valid"):
            _publish(registry, descriptor)


class TestSemantics:
    async def test_form_submit_action_must_exist(self, registry: ViewDescriptorRegistry) -> None:
        descriptor = _v2_descriptor()
        descriptor["root"]["children"][1]["items"][1]["children"][0]["submit"]["action"] = (
            "missing-action"
        )
        with pytest.raises(ViewDescriptorError, match="unknown action"):
            _publish(registry, descriptor)

    async def test_duplicated_node_ids_are_rejected(self, registry: ViewDescriptorRegistry) -> None:
        descriptor = _v2_descriptor()
        descriptor["root"]["children"][1]["id"] = "layout"
        with pytest.raises(ViewDescriptorError, match="unique"):
            _publish(registry, descriptor)

    async def test_duplicated_tab_ids_are_rejected(self, registry: ViewDescriptorRegistry) -> None:
        descriptor = _v2_descriptor()
        descriptor["root"]["children"][1]["items"][1]["id"] = "history"
        with pytest.raises(ViewDescriptorError, match="tab ids"):
            _publish(registry, descriptor)

    async def test_active_tab_must_exist(self, registry: ViewDescriptorRegistry) -> None:
        descriptor = _v2_descriptor()
        descriptor["root"]["children"][1]["active"] = "ghost"
        with pytest.raises(ViewDescriptorError, match="unknown tab"):
            _publish(registry, descriptor)

    async def test_duplicated_form_field_keys_are_rejected(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        descriptor = _v2_descriptor()
        form = descriptor["root"]["children"][1]["items"][1]["children"][0]
        form["fields"][1]["key"] = "prompt"
        with pytest.raises(ViewDescriptorError, match="field keys"):
            _publish(registry, descriptor)

    async def test_columns_need_at_least_one_child_per_column(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        descriptor = _v2_descriptor()
        descriptor["root"]["children"][0]["columns"] = 3
        with pytest.raises(ViewDescriptorError, match="columns"):
            _publish(registry, descriptor)

    async def test_refresh_target_inside_a_tab_resolves(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        # The valid descriptor refreshes "advice", a node nested in a tab.
        _publish(registry, _v2_descriptor())

    async def test_refresh_target_unknown_is_rejected(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        descriptor = _v2_descriptor()
        descriptor["actions"]["save-config"]["on"]["success"]["refresh"] = ["ghost"]
        with pytest.raises(ViewDescriptorError, match="unknown node"):
            _publish(registry, descriptor)

    async def test_subscription_to_a_control_node_resolves(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        _publish(registry, _v2_descriptor())

    async def test_subscription_target_unknown_is_rejected(
        self, registry: ViewDescriptorRegistry
    ) -> None:
        descriptor = _v2_descriptor()
        descriptor["subscriptions"]["chart-updated"]["nodes"] = ["ghost"]
        with pytest.raises(ViewDescriptorError, match="unknown node"):
            _publish(registry, descriptor)


class TestAntiDos:
    async def test_depth_over_12_is_rejected(self, registry: ViewDescriptorRegistry) -> None:
        descriptor = _v2_descriptor()
        node: dict[str, Any] = {
            "id": f"leaf-{MAX_VIEW_DEPTH}",
            "type": "Text",
            "variant": "body-md",
            "text": {"key": "view.leaf"},
        }
        for depth in range(MAX_VIEW_DEPTH, 0, -1):
            node = {
                "id": f"panel-{depth}",
                "type": "Panel",
                "variant": "standard",
                "children": [node],
            }
        descriptor["root"] = node
        with pytest.raises(ViewDescriptorError, match="depth"):
            _publish(registry, descriptor)

    async def test_node_count_over_500_is_rejected(self, registry: ViewDescriptorRegistry) -> None:
        descriptor = _v2_descriptor()
        leaf = {
            "id": "leaf",
            "type": "Text",
            "variant": "body-md",
            "text": {"key": "view.leaf"},
        }
        groups = []
        for group_index in range(32):
            children = []
            for child_index in range(16):
                child = copy.deepcopy(leaf)
                child["id"] = f"leaf-{group_index}-{child_index}"
                children.append(child)
            groups.append(
                {
                    "id": f"group-{group_index}",
                    "type": "Panel",
                    "variant": "standard",
                    "children": children,
                }
            )
        descriptor["root"] = {
            "id": "root-panel",
            "type": "Panel",
            "variant": "standard",
            "children": groups,
        }
        assert 1 + len(groups) + sum(len(g["children"]) for g in groups) > MAX_VIEW_NODES
        with pytest.raises(ViewDescriptorError, match="node"):
            _publish(registry, descriptor)


class TestRegistry:
    async def test_v2_published_from_plugin(self, registry: ViewDescriptorRegistry) -> None:
        descriptor = _v2_descriptor()
        descriptor.pop("revision")
        descriptor.pop("view_id")
        first = registry.publish_from_plugin("hello-world", "main", descriptor)
        second = registry.publish_from_plugin("hello-world", "main", descriptor)
        assert first == {"view_id": "hello-world.main", "revision": 1}
        assert second == {"view_id": "hello-world.main", "revision": 2}

    async def test_v2_get_is_idempotent(self, registry: ViewDescriptorRegistry) -> None:
        _publish(registry, _v2_descriptor())
        first = registry.get("hello-world", "hello-world.main")
        for _ in range(3):
            assert registry.get("hello-world", "hello-world.main") == first
        assert first["revision"] == 1

    async def test_v2_revision_conflict(self, registry: ViewDescriptorRegistry) -> None:
        _publish(registry, _v2_descriptor())
        with pytest.raises(ViewDescriptorError) as caught:
            _publish(registry, _v2_descriptor())
        assert caught.value.http_status == 409


def test_v2_schema_id_is_versioned() -> None:
    from importlib import resources

    resource = resources.files("orbit.core.ui").joinpath("schemas/orbit.view-2.json")
    with resource.open("r", encoding="utf-8") as stream:
        schema = json.load(stream)
    assert schema["$id"] == "https://orbit.dev/schemas/orbit.view/2.json"
    assert schema["properties"]["format"] == {"const": "orbit.view/2"}
