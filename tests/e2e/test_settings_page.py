"""E2E settings page (prompt 04-11) — real Core + Vite + Chromium.

The page is exercised against the real admin API: configuration read, inline
validation, a real save (written to ``config/orbit.toml`` by the Core), local
UI preferences surviving a reload, the retry path on a network failure, and a
real process restart (``os.execv``) triggered from the System section.
"""

from __future__ import annotations

import time
from typing import Any

import httpx
import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def settings_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    home, plugins_dir = make_slice_home(tmp_path_factory.mktemp("settings-e2e"))
    env = SliceEnvironment(home, plugins_dir)
    env.up(with_descriptor=False)
    yield env
    env.down()


@pytest.fixture()
def page(settings_env: SliceEnvironment) -> Any:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


def _configuration(env: SliceEnvironment) -> dict[str, Any]:
    with env.core.client() as client:
        response = client.get("/api/core/config")
    assert response.status_code == 200
    return response.json()["config"]


def _restore_configuration(env: SliceEnvironment, config: dict[str, Any]) -> None:
    with env.core.client() as client:
        response = client.put("/api/core/config", json={"config": config})
    assert response.status_code == 200, response.text


def _wait_core_back(env: SliceEnvironment, *, timeout: float = 60.0) -> None:
    """Wait for the re-exec'd Core: allow the shutdown first, then poll health."""
    time.sleep(2.0)
    deadline = time.monotonic() + timeout
    last: str | None = None
    while time.monotonic() < deadline:
        try:
            with env.core.client() as client:
                response = client.get("/api/core/health")
            if response.status_code == 200:
                return
            last = str(response.status_code)
        except httpx.HTTPError as error:  # port closed during the restart
            last = type(error).__name__
        time.sleep(0.2)
    raise AssertionError(f"Core never answered the health check after restart (last: {last})")


class TestSettingsPageE2E:
    def test_page_loads_all_categories_and_navigates_by_url(
        self, settings_env: SliceEnvironment, page: Any
    ) -> None:
        config = _configuration(settings_env)
        page.goto(f"{settings_env.vite.url}/settings")
        page.wait_for_selector('[data-page="settings"]', timeout=30000)
        main = page.locator("main")

        playwright_expect(main).to_contain_text("Settings", timeout=20000)
        playwright_expect(main).to_contain_text("Global Orbit Core configuration")
        # Nine categories grouped under Core / UI / System / About (ui 14 §2).
        playwright_expect(main.locator("[data-category]")).to_have_count(9)
        playwright_expect(main.locator('[data-category="about"]')).to_contain_text("About")

        # General section: schema values, defaults, doc pointer, system-wide badge.
        port = main.locator('[data-setting="server.port"] input')
        playwright_expect(port).to_have_value(str(config["server"]["port"]))
        playwright_expect(main).to_contain_text("Affects the whole system")
        playwright_expect(main).to_contain_text(
            "documentation/architecture/15-configuration-and-storage.md"
        )
        playwright_expect(main).to_contain_text("Default:")

        # Internal navigation writes the category into the URL.
        main.locator('[data-category="logs"]').click()
        page.wait_for_url(f"{settings_env.vite.url}/settings/logs", timeout=10000)
        playwright_expect(main).to_contain_text("Retention (days)")
        playwright_expect(main).to_contain_text("Maximum log size is not exposed")

        # Direct URL to a category renders it too.
        page.goto(f"{settings_env.vite.url}/settings/monitoring")
        page.wait_for_selector('[data-section="monitoring"]', timeout=20000)
        playwright_expect(main).to_contain_text("Not configurable in v1")

        page.goto(f"{settings_env.vite.url}/settings/about")
        page.wait_for_selector('[data-section="about"]', timeout=20000)
        playwright_expect(main).to_contain_text("Generic plugin core")
        playwright_expect(main).to_contain_text("Not specified in this repository.")

    def test_invalid_port_is_blocked_then_a_real_save_requires_a_restart(
        self, settings_env: SliceEnvironment, page: Any
    ) -> None:
        original = _configuration(settings_env)
        original_port = int(original["server"]["port"])
        new_port = original_port + 1 if original_port < 65535 else original_port - 1

        page.goto(f"{settings_env.vite.url}/settings")
        page.wait_for_selector('[data-page="settings"]', timeout=30000)
        main = page.locator("main")
        port = main.locator('[data-setting="server.port"] input')
        save = main.get_by_role("button", name="Save changes")

        # Frontend validation blocks the save (FORM-003).
        port.fill("0")
        playwright_expect(main).to_contain_text("Enter a port between 1 and 65535.")
        playwright_expect(save).to_be_disabled()

        # A valid change goes through the admin API and is written by the Core.
        port.fill(str(new_port))
        playwright_expect(save).to_be_enabled()
        save.click()
        playwright_expect(page.locator("body")).to_contain_text("Settings saved", timeout=20000)
        playwright_expect(main).to_contain_text("Restart required")
        playwright_expect(main).to_contain_text("server.port")
        assert _configuration(settings_env)["server"]["port"] == new_port

        # Restore the original port for the following restart test (same file,
        # through the same API — the UI never edits the TOML directly).
        _restore_configuration(settings_env, original)
        page.reload()
        page.wait_for_selector('[data-page="settings"]', timeout=30000)
        playwright_expect(main.locator('[data-setting="server.port"] input')).to_have_value(
            str(original_port)
        )

    def test_ui_preferences_are_saved_applied_and_persisted(
        self, settings_env: SliceEnvironment, page: Any
    ) -> None:
        page.goto(f"{settings_env.vite.url}/settings/interface")
        page.wait_for_selector('[data-section="interface"]', timeout=30000)
        main = page.locator("main")

        playwright_expect(main).to_contain_text("No theme control in v1")

        page.get_by_role("combobox", name="Density").click()
        page.get_by_role("option", name="Compact", exact=True).click()
        main.get_by_role("button", name="Save changes").click()

        playwright_expect(page.locator("body")).to_contain_text(
            "Interface preferences saved", timeout=20000
        )
        stored = page.evaluate("() => window.localStorage.getItem('orbit.ui.density')")
        assert stored == '"compact"'
        playwright_expect(page.locator('[data-density="compact"]').first).to_be_visible()

        # The preference survives a full reload (LocalPreferenceStore).
        page.reload()
        page.wait_for_selector('[data-section="interface"]', timeout=30000)
        playwright_expect(page.locator('[data-density="compact"]').first).to_be_visible()
        playwright_expect(page.get_by_role("combobox", name="Density")).to_contain_text("Compact")

    def test_network_failure_shows_the_error_state_and_retry_recovers(
        self, settings_env: SliceEnvironment, page: Any
    ) -> None:
        page.route("**/api/core/config", lambda route: route.abort())
        page.goto(f"{settings_env.vite.url}/settings")
        page.wait_for_selector('[data-page="settings"]', timeout=30000)
        main = page.locator("main")

        playwright_expect(main).to_contain_text(
            "The configuration could not be loaded", timeout=20000
        )

        page.unroute("**/api/core/config")
        main.get_by_role("button", name="Retry").click()
        playwright_expect(main).to_contain_text("Bind address", timeout=20000)

    def test_restart_action_restarts_the_real_core(
        self, settings_env: SliceEnvironment, page: Any
    ) -> None:
        page.goto(f"{settings_env.vite.url}/settings/system")
        page.wait_for_selector('[data-section="system"]', timeout=30000)
        main = page.locator("main")

        playwright_expect(main).to_contain_text("Core version", timeout=20000)
        playwright_expect(main).to_contain_text("Uptime")

        # CONFIRM-001..004: confirmation required, focus on Cancel.
        main.get_by_role("button", name="Restart Orbit", exact=True).click()
        dialog = page.get_by_role("dialog")
        playwright_expect(dialog).to_be_visible(timeout=10000)
        playwright_expect(dialog).to_contain_text("Type RESTART to confirm")
        dialog.get_by_role("button", name="Cancel").click()
        playwright_expect(dialog).to_be_hidden()

        main.get_by_role("button", name="Restart Orbit", exact=True).click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_label("Type RESTART to confirm").fill("RESTART")
        dialog.get_by_role("button", name="Restart Orbit", exact=True).click()

        playwright_expect(main).to_contain_text("Restart in progress", timeout=20000)

        # The Core accepted, stopped gracefully and re-exec'd the process: the
        # health endpoint answers again on the same port and with the same token.
        _wait_core_back(settings_env)
        page.reload()
        page.wait_for_selector('[data-section="system"]', timeout=30000)
        playwright_expect(page.locator("main")).to_contain_text("Core version", timeout=20000)
