"""Real-browser E2E of the declarative `orbit.view/2` rendering (15-11).

Same real chain as the web-view E2E: Core subprocess, Vite dev server of the
UI Host, Playwright Chromium. The `ui-lab` plugin publishes its v2 descriptor
itself at Start (`ctx.ui.publish_view`); no operator PUT is involved.

Covered: Metric Card, Chart, Tabs, editable Form Layout and safe Markdown;
a form submission that writes the configuration and visibly refreshes the
view; a Button action that updates the state; and the v1 non-regression
(hello-world still rendered by the descriptor pipeline, never in an iframe).
"""

from __future__ import annotations

from typing import Any

import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import UI_LAB_PLUGIN, SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def v2_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    home, plugins_dir = make_slice_home(
        tmp_path_factory.mktemp("plugin-view-v2-e2e"), extra_plugins=(UI_LAB_PLUGIN,)
    )
    env = SliceEnvironment(home, plugins_dir)
    env.up(with_descriptor=True, wait_plugins=("ui-lab",))
    env.core.create_config_write_grant("ui-lab")
    yield env
    env.down()


@pytest.fixture(scope="module")
def v2_page(v2_env: SliceEnvironment) -> Any:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


def open_overview(page: Any, env: SliceEnvironment) -> None:
    page.goto(f"{env.vite.url}/plugins/ui-lab/overview")
    page.wait_for_selector('[data-page="plugin-view"]', timeout=30000)


class TestDeclarativeV2:
    def test_every_v2_node_is_rendered(self, v2_env: SliceEnvironment, v2_page: Any) -> None:
        open_overview(v2_page, v2_env)
        main = v2_page.locator("main")
        playwright_expect(main).to_contain_text("UI Lab overview", timeout=20000)
        # Metric Card and Chart (with its textual alternative).
        playwright_expect(main).to_contain_text("Actions run")
        playwright_expect(v2_page.locator(".ds-metric__value").first).to_have_text("0")
        playwright_expect(main).to_contain_text("Counter trend")
        assert v2_page.locator(".ds-chart").count() == 1
        # Tabs and safe Markdown (the hostile tag stays inert text).
        playwright_expect(v2_page.get_by_role("tab", name="Advice")).to_be_visible()
        playwright_expect(v2_page.get_by_role("tab", name="Settings")).to_be_visible()
        playwright_expect(main).to_contain_text("Safe Markdown")
        playwright_expect(main).to_contain_text("<script>alert(1)</script>")
        assert v2_page.locator("main script").count() == 0
        # Editable Form Layout in the second tab.
        v2_page.get_by_role("tab", name="Settings").click()
        playwright_expect(v2_page.get_by_label("Greeting")).to_have_value("Hello from UI Lab!")

    def test_the_button_action_updates_the_metric(
        self, v2_env: SliceEnvironment, v2_page: Any
    ) -> None:
        open_overview(v2_page, v2_env)
        metric = v2_page.locator(".ds-metric__value").first
        playwright_expect(metric).to_have_text("0", timeout=20000)
        v2_page.get_by_role("button", name="Run one action").click()
        # The action mutates the state and republishes; the Host reconciles by GET.
        playwright_expect(metric).to_have_text("1", timeout=20000)
        with v2_env.core.client() as client:
            descriptor = client.get("/api/plugins/ui-lab/ui/views/overview/descriptor").json()
        assert descriptor["state"]["counter"] == 1
        assert descriptor["revision"] >= 2

    def test_the_form_action_writes_the_configuration(
        self, v2_env: SliceEnvironment, v2_page: Any
    ) -> None:
        open_overview(v2_page, v2_env)
        v2_page.get_by_role("tab", name="Settings").click()
        greeting = v2_page.get_by_label("Greeting")
        greeting.fill("Edited from the declarative form")
        v2_page.get_by_role("button", name="Submit").click()
        # The handler called ctx.config.save; the plugin hot-reloaded it.
        playwright_expect(greeting).to_have_value("Edited from the declarative form", timeout=20000)
        assert (
            v2_env.core.plugin_config("ui-lab")["config"]["greeting"]
            == "Edited from the declarative form"
        )


class TestV1NonRegression:
    def test_a_v1_descriptor_still_renders_without_any_iframe(
        self, v2_env: SliceEnvironment, v2_page: Any
    ) -> None:
        v2_page.goto(f"{v2_env.vite.url}/plugins/hello-world/main")
        main = v2_page.locator("main")
        playwright_expect(main).to_contain_text("Hello from Orbit!", timeout=20000)
        playwright_expect(main).to_contain_text("Activations")
        assert v2_page.locator("[data-plugin-web-iframe]").count() == 0
        assert v2_page.locator(".plugin-web-view-host").count() == 0
