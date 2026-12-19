"""Implementation of the ``ui-lab`` reference plugin (ARCH-002).

The plugin deliberately exercises the whole plugin-UI surface through the
SDK only:

- two registered views of the same plugin: a **declarative** one
  (``orbit.view/2`` published with ``ctx.ui.publish_view``) and a **web** one
  (plugin-owned assets served by the Core and mounted in a sandboxed iframe);
- two view actions registered with ``ctx.ui.register_action``: one mutates the
  plugin state and republishes the view, the other writes the configuration
  through ``ctx.config.save``;
- one subscription to the plugin's own event namespace;
- one API route consumed by the web page through the bridge
  (``api.request``).

It never imports ``orbit.core`` and receives no privilege a third-party
plugin would not have.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Any

from orbit.sdk import ApiRequest, Event, PluginContext, WebView

logger = logging.getLogger("orbit.plugins.ui-lab")

OVERVIEW_VIEW = "overview"
CONSOLE_VIEW = "console"

#: Fixed UUID v4 identifiers of the descriptor actions (the Core memoizes an
#: answer per ``invocation_id``; a fresh id per publication is required).
INCREMENT_INVOCATION = "6f1c2d3e-4a5b-4c6d-8e9f-0a1b2c3d4e5f"
SAVE_CONFIG_INVOCATION = "9a8b7c6d-5e4f-4a3b-9c2d-1e0f3a4b5c6d"


class UiLabPlugin:
    """Reference plugin of the plugin-UI extensibility phase."""

    def __init__(self) -> None:
        self._ctx: PluginContext | None = None
        self._counter = 0
        self._trend: list[int] = [2, 4, 3, 6, 5, 7]
        self._greeting = "Hello from UI Lab!"
        self._max_points = 6
        self._last_event_counter: int | None = None
        self._unsubscribers: list[Callable[[], None]] = []

    # ------------------------------------------------------------ helpers ---

    def _require_ctx(self) -> PluginContext:
        if self._ctx is None:
            msg = "UI Lab is not initialized"
            raise RuntimeError(msg)
        return self._ctx

    def _record(self, value: int) -> None:
        self._counter = value
        self._trend = [*self._trend, value][-self._max_points :]

    # ---------------------------------------------------------- lifecycle ---

    async def on_initialize(self, ctx: PluginContext) -> None:
        """Register views, actions and the API route (no useful work)."""
        self._ctx = ctx
        ctx.ui.register_view(
            id=OVERVIEW_VIEW,
            label=ctx.resources.i18n.t("view.overview.title"),
            icon="activity",
            route="/plugins/ui-lab/overview",
            title=ctx.resources.i18n.t("view.overview.title"),
            description=ctx.resources.i18n.t("view.overview.description"),
        )
        ctx.ui.register_view(
            id=CONSOLE_VIEW,
            label=ctx.resources.i18n.t("view.console.title"),
            icon="terminal",
            route="/plugins/ui-lab/console",
            title=ctx.resources.i18n.t("view.console.title"),
            renderer="web",
            web=WebView(
                entry="index.html",
                assets="ui",
                bridge=(
                    "theme",
                    "navigate",
                    "notify",
                    "dialogs",
                    "events",
                    "actions",
                    "api",
                    "config.read",
                    "config.write",
                ),
                title="UI Lab web console",
            ),
        )
        ctx.ui.register_action("increment", self._handle_increment)
        ctx.ui.register_action("save_config", self._handle_save_config)
        ctx.api.register(
            "GET",
            "/status",
            self._api_status,
            name="lab",
            version="1.0.0",
            summary="Current UI Lab state (counter, greeting, views).",
            response_schema={"type": "object"},
        )

    async def on_start(self, ctx: PluginContext) -> None:
        """Read the configuration, subscribe to our events and publish the view."""
        self._greeting = str(await ctx.config.get_async("greeting", self._greeting))
        self._max_points = int(await ctx.config.get_async("max_points", self._max_points))
        self._trend = self._trend[-self._max_points :]
        self._unsubscribers.append(
            ctx.events.subscribe(f"event.{ctx.plugin_id}.counter.changed", self._on_counter_event)
        )
        self._unsubscribers.append(ctx.config.on_change(self._on_config_change))
        self._publish_overview(ctx)
        ctx.events.publish(
            f"event.{ctx.plugin_id}.started",
            {"counter": self._counter, "views": [OVERVIEW_VIEW, CONSOLE_VIEW]},
        )
        ctx.logger.info(ctx.resources.i18n.t("lifecycle.started"), counter=self._counter)

    async def on_stop(self, ctx: PluginContext) -> None:
        """Withdraw the subscriptions (idempotent, LC-006)."""
        for unsubscribe in self._unsubscribers:
            try:
                unsubscribe()
            except Exception:  # pragma: no cover - defensive, never fatal
                logger.debug("UI Lab unsubscribe failed", exc_info=True)
        self._unsubscribers.clear()
        ctx.logger.info(ctx.resources.i18n.t("lifecycle.stopped"))

    # ------------------------------------------------------------ actions ---

    def _handle_increment(self, args: Mapping[str, Any]) -> dict[str, Any]:
        """Mutate the state, publish the event and republish the view."""
        del args
        ctx = self._require_ctx()
        self._record(self._counter + 1)
        ctx.events.publish(
            f"event.{ctx.plugin_id}.counter.changed",
            {"counter": self._counter, "trend": list(self._trend)},
        )
        self._publish_overview(ctx)
        return {"counter": self._counter, "trend": list(self._trend)}

    async def _handle_save_config(self, args: Mapping[str, Any]) -> dict[str, Any]:
        """Validate and persist the form values through the SDK config write."""
        ctx = self._require_ctx()
        patch: dict[str, Any] = {}
        if "greeting" in args:
            patch["greeting"] = str(args["greeting"])
        if "max_points" in args:
            patch["max_points"] = int(args["max_points"])
        if not patch:
            return {"saved": False, "reason": "empty-patch"}
        result = await ctx.config.save_async(patch, if_revision=ctx.config.revision())
        self._greeting = str(await ctx.config.get_async("greeting", self._greeting))
        self._max_points = int(await ctx.config.get_async("max_points", self._max_points))
        self._publish_overview(ctx)
        return {"saved": True, "revision": result.get("revision")}

    # ------------------------------------------------------------- events ---

    def _on_counter_event(self, event: Event) -> None:
        payload = event.payload if isinstance(event.payload, Mapping) else {}
        counter = payload.get("counter")
        if isinstance(counter, int):
            self._last_event_counter = counter
            logger.info("UI Lab observed its own counter event: %s", counter)

    def _on_config_change(self, change: Any) -> None:
        if change.path == "greeting":
            self._greeting = str(change.new)
        elif change.path == "max_points":
            self._max_points = int(change.new)
            self._trend = self._trend[-self._max_points :]
        ctx = self._ctx
        if ctx is not None:
            self._publish_overview(ctx)

    # ---------------------------------------------------------------- api ---

    def _api_status(self, request: ApiRequest) -> dict[str, Any]:
        del request
        return {
            "plugin_id": "ui-lab",
            "counter": self._counter,
            "greeting": self._greeting,
            "max_points": self._max_points,
            "last_event_counter": self._last_event_counter,
            "views": [OVERVIEW_VIEW, CONSOLE_VIEW],
        }

    # ---------------------------------------------------------- descriptor ---

    def _publish_overview(self, ctx: PluginContext) -> None:
        ctx.ui.publish_view(OVERVIEW_VIEW, self._overview_descriptor())

    def _overview_descriptor(self) -> dict[str, Any]:
        return {
            "format": "orbit.view/2",
            "view_id": "ui-lab.overview",
            "locale": "en",
            "state": {
                "counter": self._counter,
                "trend": list(self._trend),
                "greeting": self._greeting,
                "max_points": self._max_points,
            },
            "root": {
                "id": "overview-panel",
                "type": "Panel",
                "variant": "standard",
                "children": [
                    {
                        "id": "overview-title",
                        "type": "Text",
                        "variant": "title-md",
                        "text": {"key": "view.overview.title"},
                    },
                    {
                        "id": "overview-columns",
                        "type": "Columns",
                        "columns": 2,
                        "children": [
                            {
                                "id": "metric-counter",
                                "type": "Metric Card",
                                "label": {"key": "metric.counter"},
                                "value": {
                                    "kind": "binding",
                                    "binding": {"source": "state", "path": "counter"},
                                },
                                "status": "running",
                                "a11y": {"name_key": "metric.counter.name"},
                            },
                            {
                                "id": "chart-trend",
                                "type": "Chart",
                                "variant": "line",
                                "series": [
                                    {
                                        "label": {"key": "chart.trend"},
                                        "points": {
                                            "source": "state",
                                            "path": "trend",
                                        },
                                    }
                                ],
                                "x_labels": [
                                    {"key": "chart.week-1"},
                                    {"key": "chart.week-2"},
                                    {"key": "chart.week-3"},
                                    {"key": "chart.week-4"},
                                    {"key": "chart.week-5"},
                                    {"key": "chart.week-6"},
                                ],
                                "a11y": {
                                    "name_key": "chart.trend.name",
                                    "table_fallback": True,
                                },
                            },
                        ],
                    },
                    {
                        "id": "sections",
                        "type": "Tabs",
                        "active": "advice",
                        "items": [
                            {
                                "id": "advice",
                                "label": {"key": "tabs.advice"},
                                "children": [
                                    {
                                        "id": "advice-markdown",
                                        "type": "Markdown",
                                        "text": {"key": "markdown.advice"},
                                    }
                                ],
                            },
                            {
                                "id": "settings",
                                "label": {"key": "tabs.settings"},
                                "children": [
                                    {
                                        "id": "config-form",
                                        "type": "Form Layout",
                                        "variant": "one-column",
                                        "editable": True,
                                        "fields": [
                                            {
                                                "key": "greeting",
                                                "label": {"key": "form.greeting"},
                                                "control": "text",
                                                "value": {
                                                    "kind": "binding",
                                                    "binding": {
                                                        "source": "state",
                                                        "path": "greeting",
                                                    },
                                                },
                                                "required": True,
                                                "help": {"key": "form.greeting.help"},
                                            },
                                            {
                                                "key": "max_points",
                                                "label": {"key": "form.max-points"},
                                                "control": "number",
                                                "value": {
                                                    "kind": "binding",
                                                    "binding": {
                                                        "source": "state",
                                                        "path": "max_points",
                                                    },
                                                },
                                            },
                                        ],
                                        "submit": {"action": "save-config"},
                                    }
                                ],
                            },
                        ],
                    },
                    {
                        "id": "increment-button",
                        "type": "Button",
                        "variant": "primary",
                        "label": {"key": "button.increment"},
                        "action": "increment",
                        "a11y": {"name_key": "button.increment.name"},
                    },
                ],
            },
            "actions": {
                "increment": {
                    "kind": "invoke",
                    "invocation_id": INCREMENT_INVOCATION,
                    "handler": "increment",
                    "on": {"success": {"refresh": ["metric-counter", "chart-trend"]}},
                },
                "save-config": {
                    "kind": "invoke",
                    "invocation_id": SAVE_CONFIG_INVOCATION,
                    "handler": "save_config",
                    "on": {"success": {"refresh": ["metric-counter"]}},
                },
            },
            "subscriptions": {
                "counter-changed": {
                    "event": "event.ui-lab.counter.changed",
                    "nodes": ["metric-counter", "chart-trend"],
                }
            },
        }
