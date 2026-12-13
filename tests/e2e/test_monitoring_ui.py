"""E2E monitoring UI (prompt 10-02) — real Core + Vite + Chromium.

A small ``unstable-demo`` plugin is installed beside ``hello-world``: its
``health_check()`` raises while a flag file exists. The Core runs with a fast
health policy so the real HealthMonitor (10-01) produces incidents within
seconds:

- real-time incident: while `/monitoring` is open, the flag appears → the
  new incident row arrives through the WebSocket, the metric cards update and
  the side panel turns ``failed`` without a global reload;
- auto-disable: after two consecutive failures the plugin is ``Disabled``;
  the incident is rendered ``Auto-disabled`` with « Re-activate » and
  « Adjust health policy » (CUI-1102);
- recovery: the flag is removed, « Re-activate » is confirmed through the
  dialog (CUI-1102/CONFIRM-001) and the plugin becomes active again while the
  incident history is preserved (MON-003 reversibility);
- states and cross links: six cards, « — » + explicit tooltip for the
  non-measurable metrics (MON-005), plugin link to the plugin page (CUI-106).
"""

from __future__ import annotations

import textwrap
import time
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e

MANIFEST = """\
apiVersion: 1
id: unstable-demo
name: Unstable Demo
version: 0.1.0
description: Fails its health check while a flag file exists (monitoring E2E).
orbit:
  min: "0.1.0"
sdk:
  min: "1.0.0"
entry:
  module: plugin
  factory: create_plugin
"""

PLUGIN = """\
from __future__ import annotations

from pathlib import Path

from orbit.sdk import PluginContext

FLAG = Path(__file__).resolve().parent / "unstable.flag"


class UnstableDemoPlugin:
    async def on_initialize(self, ctx: PluginContext) -> None:
        return None

    async def on_start(self, ctx: PluginContext) -> None:
        return None

    async def on_stop(self, ctx: PluginContext) -> None:
        return None

    def health_check(self):
        if FLAG.exists():
            raise RuntimeError("simulated health failure for the monitoring E2E")
        return {"status": "healthy", "message": "ok"}


def create_plugin():
    return UnstableDemoPlugin()
"""

#: Fast but real policy: a failure every 0.5 s, auto-disable after two.
HEALTH_CONFIG = """\
[health]
scheduler_interval_seconds = 0.2
[health.defaults]
check_interval = 0.5
heartbeat_interval = 3600
on_degraded = "alert"
on_failure = "alert"
[health.overrides.unstable-demo]
max_consecutive_failures = 2
"""


def _write_unstable_plugin(plugins_dir: Path) -> Path:
    plugin_dir = plugins_dir / "unstable-demo"
    plugin_dir.mkdir(parents=True, exist_ok=True)
    (plugin_dir / "orbit.plugin.yaml").write_text(MANIFEST, encoding="utf-8")
    (plugin_dir / "plugin.py").write_text(textwrap.dedent(PLUGIN), encoding="utf-8")
    return plugin_dir


@pytest.fixture(scope="module")
def monitoring_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    home, plugins_dir = make_slice_home(tmp_path_factory.mktemp("monitoring-e2e"))
    _write_unstable_plugin(plugins_dir)
    env = SliceEnvironment(home, plugins_dir)
    env.core.start(config_extra=HEALTH_CONFIG)
    env.core.wait_plugin_state("hello-world", ("active",), timeout=60.0)
    env.core.wait_plugin_state("unstable-demo", ("active",), timeout=60.0)
    env.vite.start()
    yield env, plugins_dir / "unstable-demo"
    env.down()


@pytest.fixture()
def page(monitoring_env: Any) -> Any:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


def _incidents(env: SliceEnvironment) -> list[dict[str, Any]]:
    with env.core.client() as client:
        response = client.get("/api/core/health/incidents", params={"limit": 200})
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


def _wait_incidents(env: SliceEnvironment, minimum: int, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if len(_incidents(env)) >= minimum:
            return
        time.sleep(0.2)
    raise AssertionError(f"never reached {minimum} incidents")


def _open_page(page: Any, env: SliceEnvironment) -> None:
    page.goto(f"{env.vite.url}/monitoring")
    page.wait_for_selector('[data-page="monitoring"]', timeout=30000)
    page.wait_for_selector('[data-plugin-id="unstable-demo"]', timeout=30000)


def test_real_time_incident_auto_disable_and_reactivation(monitoring_env: Any, page: Any) -> None:
    env, plugin_dir = monitoring_env
    flag = plugin_dir / "unstable.flag"
    _open_page(page, env)
    before = len(_incidents(env))

    # The plugin starts failing while the page is open: the incident arrives
    # through the WebSocket (no manual reload).
    flag.write_text("fail", encoding="utf-8")
    playwright_expect(page.locator("[data-incident-id]").first).to_be_visible(timeout=30000)
    _wait_incidents(env, before + 1)

    # Metric cards reflect the incident, the side panel turns failed, and the
    # automatic disable is visible on the plugin state.
    playwright_expect(page.locator('[data-metric="incidents24h"]')).not_to_contain_text("0")
    playwright_expect(page.locator('[data-plugin-id="unstable-demo"]')).to_have_attribute(
        "data-health-status", "failed", timeout=30000
    )
    env.core.wait_plugin_state("unstable-demo", ("disabled",), timeout=30.0)
    playwright_expect(page.locator('[data-plugin-id="unstable-demo"]')).to_have_attribute(
        "data-warning", "false", timeout=30000
    )

    # CUI-1102: the auto-disabled incident exposes both recovery actions.
    first = page.locator("[data-incident-id]").first
    first.locator("button[aria-expanded]").click()
    detail = page.locator("[data-incident-detail]")
    playwright_expect(detail).to_be_visible(timeout=15000)
    playwright_expect(detail).to_contain_text("Auto-disabled")
    playwright_expect(detail.get_by_role("button", name="Re-activate")).to_be_visible()
    playwright_expect(detail.get_by_role("button", name="Adjust health policy")).to_be_visible()

    # MON-003: the disable is reversible. The flag is removed first so the
    # reactivated plugin can stay healthy.
    flag.unlink()
    history_before = len(_incidents(env))
    detail.get_by_role("button", name="Re-activate").click()
    dialog = page.locator(".ds-dialog")
    playwright_expect(dialog).to_be_visible(timeout=10000)
    dialog.get_by_role("button", name="Re-activate").click()
    env.core.wait_plugin_state("unstable-demo", ("active",), timeout=30.0)
    playwright_expect(page.locator('[data-plugin-id="unstable-demo"]')).to_have_attribute(
        "data-health-status", "healthy", timeout=30000
    )

    # The incident history is kept (never rewritten by the recovery).
    assert len(_incidents(env)) >= history_before


def test_metric_cards_states_and_cross_links(monitoring_env: Any, page: Any) -> None:
    env, _ = monitoring_env
    _open_page(page, env)

    cards = page.locator("[data-metric]")
    playwright_expect(cards).to_have_count(6)

    # MON-005/METRIC-004: not measurable → « — » + explicit tooltip, never 0.
    for metric in ("latencyP95", "mcpErrors"):
        card = page.locator(f'[data-metric="{metric}"]')
        playwright_expect(card).to_have_attribute("data-missing", "true")
        playwright_expect(card).to_contain_text("Not measurable in in-process mode")

    # CUI-106: the source link opens the plugin detail; Monitoring is reachable
    # from the header indicator.
    page.locator("[data-incident-id] button", has_text="unstable-demo").first.click()
    page.wait_for_url("**/plugins/unstable-demo", timeout=20000)
    page.locator("header [data-health-state]").click()
    page.wait_for_url("**/monitoring", timeout=20000)
    page.wait_for_selector('[data-page="monitoring"]', timeout=30000)
