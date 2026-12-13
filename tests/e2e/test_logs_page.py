"""E2E logs page (prompt 04-10) — real Core + Vite + Chromium.

Seeds deterministic JSONL log lines into <home>/logs/orbit.log after boot, then
verifies the /logs page renders, filters, shows detail, masks secrets, and links
to audit.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e


def _seed_logs(home: Path) -> None:
    logs_dir = home / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    # Timestamps are relative to "now" so the default 60-minute period window
    # of the page always includes the seeded lines (no date-dependent flake).
    now = datetime.now(UTC)
    rows = [
        {
            "ts": (now - timedelta(minutes=5)).isoformat(),
            "level": "INFO",
            "logger": "orbit.core.http",
            "message": "Core http ready",
            "request_id": "req_e2e_1",
        },
        {
            "ts": (now - timedelta(minutes=4)).isoformat(),
            "level": "WARNING",
            "logger": "orbit.plugins.demo-plugin.worker",
            "message": "Plugin slow response",
            "plugin_id": "demo-plugin",
            "invocation_id": "inv_e2e_1",
        },
        {
            "ts": (now - timedelta(minutes=3)).isoformat(),
            "level": "ERROR",
            "logger": "orbit.plugins.demo-plugin.worker",
            "message": "Plugin auth failed token=super-secret",
            "token": "super-secret",
            "request_id": "req_e2e_2",
        },
    ]
    with (logs_dir / "orbit.log").open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")


@pytest.fixture(scope="module")
def logs_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    home, plugins_dir = make_slice_home(tmp_path_factory.mktemp("logs-e2e"))
    env = SliceEnvironment(home, plugins_dir)
    env.up(with_descriptor=False)
    _seed_logs(home)
    yield env
    env.down()


@pytest.fixture()
def page(logs_env: SliceEnvironment) -> Any:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


class TestLogsPageE2E:
    def test_logs_page_filters_detail_and_masks_secret(
        self, logs_env: SliceEnvironment, page: Any
    ) -> None:
        page.goto(f"{logs_env.vite.url}/logs")
        page.wait_for_selector('[data-page="logs"]', timeout=30000)
        main = page.locator("main")

        playwright_expect(main).to_contain_text("Logs", timeout=20000)
        playwright_expect(main).to_contain_text("Core http ready")
        playwright_expect(main).to_contain_text("Plugin slow response")
        # secret must be masked in UI
        playwright_expect(main).not_to_contain_text("super-secret")

        # search filters
        search = page.get_by_label("Search logs")
        playwright_expect(search).to_be_visible()
        search.fill("Core http ready")
        playwright_expect(main).to_contain_text("Core http ready")
        playwright_expect(main).not_to_contain_text("Plugin slow response")
        search.fill("")

        # level filter (custom multiselect combobox)
        page.get_by_role("combobox", name="Level — 0 selected").click()
        page.get_by_role("option", name="ERROR — error", exact=False).click()
        playwright_expect(main).to_contain_text("Plugin auth failed")
        playwright_expect(main).not_to_contain_text("Core http ready")

        # reset by selecting level again? easier reload filters via refresh not available;
        # clear by toggling option off
        page.get_by_role("option", name="ERROR — error", exact=False).click()
        page.keyboard.press("Escape")

        # source filter
        page.get_by_role("combobox", name="Source — 0 selected").click()
        page.get_by_role("option", name="demo-plugin", exact=True).click()
        page.keyboard.press("Escape")
        playwright_expect(main).to_contain_text("Plugin slow response")
        playwright_expect(main).not_to_contain_text("Core http ready")

        # detail panel
        main.locator(".ds-log__line", has_text="Plugin slow response").first.click()
        panel = page.locator(".ds-side-panel")
        playwright_expect(panel).to_be_visible(timeout=10000)
        playwright_expect(panel).to_contain_text("inv_e2e_1")
        playwright_expect(panel).to_contain_text("demo-plugin")
        playwright_expect(panel).to_contain_text("Plugin")

        # audit link
        main.get_by_role("button", name="Open audit log").click()
        playwright_expect(page).to_have_url(
            f"{logs_env.vite.url}/permissions?tab=audit", timeout=10000
        )
