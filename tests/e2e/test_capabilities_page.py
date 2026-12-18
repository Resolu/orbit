"""E2E capabilities page (prompt 04-09) — real Core + Vite + Chromium.

Real stack: Core subprocess + Vite UI + Chromium. A fixture plugin
(`tests/fixtures/cap_provider`) is copied into the plugins dir before boot and
exposes a real tool capability via SDK `ctx.capabilities.expose(...)`.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[2]
CAP_PROVIDER = REPO_ROOT / "tests" / "fixtures" / "cap_provider"
CAP_REF = "tool:cap-provider:echo@1"


def _install_cap_provider(plugins_dir: Path) -> None:
    shutil.copytree(
        CAP_PROVIDER,
        plugins_dir / "cap-provider",
        ignore=shutil.ignore_patterns("__pycache__"),
    )


@pytest.fixture(scope="module")
def capabilities_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    home, plugins_dir = make_slice_home(tmp_path_factory.mktemp("capabilities-e2e"))
    _install_cap_provider(plugins_dir)
    env = SliceEnvironment(home, plugins_dir)
    env.up(with_descriptor=False)
    env.core.wait_plugin_state("cap-provider", ("active",), timeout=60.0)
    yield env
    env.down()


@pytest.fixture()
def page(capabilities_env: SliceEnvironment) -> Any:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


class TestCapabilitiesPageE2E:
    def test_capabilities_page_lists_real_capability_and_opens_detail(
        self, capabilities_env: SliceEnvironment, page: Any
    ) -> None:
        page.goto(f"{capabilities_env.vite.url}/capabilities")
        page.wait_for_selector('[data-page="capabilities"]', timeout=30000)
        main = page.locator("main")

        # catalogue lists the real exposed capability (CUI-701/705)
        playwright_expect(main).to_contain_text("Capabilities", timeout=20000)
        playwright_expect(main).to_contain_text(CAP_REF, timeout=20000)
        playwright_expect(main).to_contain_text("cap-provider")
        playwright_expect(main).to_contain_text("tool")
        playwright_expect(main).to_contain_text("Available")

        # search + filter surface exists (CUI-702)
        search = page.get_by_label("Search capabilities")
        playwright_expect(search).to_be_visible()
        search.fill("echo")
        playwright_expect(main).to_contain_text(CAP_REF)

        # at least one filter is usable (DsSelect is a custom combobox)
        page.get_by_label("Type").click()
        page.get_by_role("option", name="tool", exact=True).click()
        playwright_expect(main).to_contain_text(CAP_REF)
        page.get_by_label("Type").click()
        page.get_by_role("option", name="mcp", exact=True).click()
        playwright_expect(main).to_contain_text("No capabilities match the current filters")
        page.get_by_role("button", name="Reset filters").click()
        playwright_expect(main).to_contain_text(CAP_REF)

        # discovery != authorization remains visible
        playwright_expect(main).to_contain_text("Discovery does not grant access")

        # open detail panel (CUI-703/704)
        main.get_by_role("button", name="Details").first.click()
        panel = page.locator(".ds-side-panel")
        playwright_expect(panel).to_be_visible(timeout=10000)
        playwright_expect(panel).to_contain_text(CAP_REF)
        playwright_expect(panel).to_contain_text("cap-provider")
        playwright_expect(panel).to_contain_text("Available")
        playwright_expect(panel).to_contain_text("Contract")
        playwright_expect(panel).to_contain_text("Input schema")
        playwright_expect(panel).to_contain_text("View audit")
        playwright_expect(panel).to_contain_text("View provider")

        # cross-link to provider
        panel.get_by_role("button", name="View provider").click()
        playwright_expect(page).to_have_url(
            f"{capabilities_env.vite.url}/plugins/cap-provider", timeout=10000
        )
